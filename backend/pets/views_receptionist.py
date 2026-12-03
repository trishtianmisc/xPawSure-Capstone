from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from appointments.serializers import AppointmentHistorySerializer
from appointments.services import ReceptionistPetService, get_clinic_timezone
from clinics.models import Clinic
from core.email_service import send_templated_email
from core.permissions import IsReceptionist
from notifications.models import Notification, NotificationType
from notifications.services import NotificationService
from pets.serializers import PetResponseSerializer
from pets.serializers_receptionist import (
    ReceptionistPetCreateSerializer,
    ReceptionistPetDetailSerializer,
    ReceptionistPetListSerializer,
    ReceptionistPetUpdateSerializer,
)
from users.models import User
from vaccinations.models import VaccinationRecord
from vaccinations.serializers import VaccinationResponseSerializer
from vaccinations.services import (
    CLINIC_REMINDER_TITLE,
    VaccinationService,
    clinic_reminder_message,
    clinic_reminder_stage,
    vaccination_due_status,
)


def _get_clinic_id(request):
    from users.models import StaffProfile
    try:
        return StaffProfile.objects.get(usr_id=request.user).cln_id_id
    except StaffProfile.DoesNotExist:
        return None


def _send_clinic_reminder_email(clinic_name, to_email, pet_name, vaccine, due_date, text_body):
    result = send_templated_email(
        subject=f'{clinic_name} vaccination reminder for {pet_name}',
        to_email=to_email,
        template_name='emails/clinic_vaccination_reminder.html',
        context={
            'clinic': clinic_name,
            'pet': pet_name,
            'vaccine': vaccine,
            'due_date': due_date,
        },
        text_body=text_body,
    )
    return result.success


class ReceptionistPetListCreateView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request):
        clinic_id = _get_clinic_id(request)
        if clinic_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            page = max(int(request.query_params.get('page', 1) or 1), 1)
        except (ValueError, TypeError):
            page = 1
        try:
            page_size = min(max(int(request.query_params.get('page_size', 20) or 20), 1), 100)
        except (ValueError, TypeError):
            page_size = 20

        result = ReceptionistPetService.list_pets(
            clinic_id=clinic_id,
            search=request.query_params.get('search'),
            owner_id=request.query_params.get('owner_id'),
            page=page,
            page_size=page_size,
            scope=request.query_params.get('scope'),
        )

        serializer = ReceptionistPetListSerializer(
            result['results'],
            many=True,
            context={'timezone': get_clinic_timezone(clinic_id)},
        )

        return Response({
            'total': result['total'],
            'page': result['page'],
            'page_size': result['page_size'],
            'total_pages': result['total_pages'],
            'results': serializer.data,
        })

    def post(self, request):
        serializer = ReceptionistPetCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from owners.models import OwnerProfile
        owner = OwnerProfile.objects.get(
            own_id=serializer.validated_data['owner_id'],
        )

        pet = ReceptionistPetService.create_pet(
            validated_data={
                'own_id': owner,
                'pet_name': serializer.validated_data['pet_name'],
                'pet_sex': serializer.validated_data['pet_sex'],
                'brd_id_id': serializer.validated_data.get('brd_id'),
                'pet_birth_date': serializer.validated_data.get('pet_birth_date'),
                'pet_weight': serializer.validated_data.get('pet_weight'),
                'pet_color': serializer.validated_data.get('pet_color'),
                'pet_microchip_no': serializer.validated_data.get('pet_microchip_no'),
            },
            user_id=request.user.usr_id,
        )

        result = PetResponseSerializer(pet).data
        return Response(result, status=status.HTTP_201_CREATED)


class ReceptionistPetDetailView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request, pet_id):
        clinic_id = _get_clinic_id(request)
        if clinic_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pet = ReceptionistPetService.get_pet_detail(pet_id, clinic_id)
        if pet is None:
            return Response(
                {'detail': 'Pet not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = ReceptionistPetDetailSerializer(pet)
        return Response(serializer.data)

    def patch(self, request, pet_id):
        clinic_id = _get_clinic_id(request)
        if clinic_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ReceptionistPetUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pet = ReceptionistPetService.update_pet(
            pet_id=pet_id,
            validated_data=serializer.validated_data,
            user_id=request.user.usr_id,
            clinic_id=clinic_id,
        )

        if pet is None:
            return Response(
                {'detail': 'Pet not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        result = PetResponseSerializer(pet).data
        return Response(result)


class ReceptionistPetHistoryView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request, pet_id):
        clinic_id = _get_clinic_id(request)
        if clinic_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        history = ReceptionistPetService.get_pet_history(pet_id, clinic_id)
        if history is None:
            return Response(
                {'detail': 'Pet not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        vaccinations = list(history['vaccinations'])
        VaccinationService.latest_by_series(vaccinations)

        rows = list(VaccinationResponseSerializer(
            vaccinations, many=True,
        ).data)

        pet = vaccinations[0].pet_id if vaccinations else None
        owner_user_id = pet.own_id.usr_id_id if pet is not None else None
        clinic_notices = {}
        if owner_user_id is not None and vaccinations:
            clinic_rows = Notification.objects.filter(
                usr_id_id=owner_user_id,
                ntf_type=NotificationType.VACCINATION_REMINDER,
                ntf_reference_table='VACCINATION',
                ntf_title=CLINIC_REMINDER_TITLE,
                ntf_reference_id__in=[record.vac_id for record in vaccinations],
            ).values_list('ntf_reference_id', 'ntf_created_at')
            for ref_id, created_at in clinic_rows:
                clinic_notices.setdefault(ref_id, []).append(created_at)

        for row, record in zip(rows, vaccinations):
            stage = (
                vaccination_due_status(record.vac_next_due)
                if record.is_latest_in_series
                else None
            )
            row['due_status'] = stage
            if stage is None:
                row['owner_reminded'] = False
            else:
                row['owner_reminded'] = any(
                    clinic_reminder_stage(created_at, record.vac_next_due) == stage
                    for created_at in clinic_notices.get(record.vac_id, ())
                )

        return Response({
            'vaccinations': rows,
            'appointments': AppointmentHistorySerializer(
                list(history['appointments']), many=True,
            ).data,
        })


class ReceptionistVaccinationRemindView(APIView):
    permission_classes = [IsReceptionist]

    def post(self, request, vac_id):
        clinic_id = _get_clinic_id(request)
        if clinic_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        vaccination = VaccinationRecord.objects.filter(
            vac_id=vac_id,
        ).first()
        if vaccination is None:
            return Response(
                {'detail': 'Vaccination not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        pet = ReceptionistPetService.get_pet_detail(vaccination.pet_id_id, clinic_id)
        if pet is None:
            return Response(
                {'detail': 'Vaccination not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        records = list(VaccinationRecord.objects.filter(
            pet_id_id=vaccination.pet_id_id,
            vac_series_id=vaccination.vac_series_id,
        ))
        latest = VaccinationService.latest_by_series(records)
        is_latest = vaccination.vac_id in {record.vac_id for record in latest}
        stage = vaccination_due_status(vaccination.vac_next_due) if is_latest else None
        if stage is None:
            return Response(
                {'detail': 'This vaccination is not due for a reminder.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        clinic_name = Clinic.objects.filter(
            cln_id=clinic_id,
        ).values_list('cln_name', flat=True).first()
        message = clinic_reminder_message(
            clinic_name, pet.pet_name, vaccination.vac_name, vaccination.vac_next_due,
        )
        owner_user_id = pet.own_id.usr_id_id
        payload = {'already_sent': False, 'email_sent': False}

        with transaction.atomic():
            owner_user = User.objects.select_for_update().get(usr_id=owner_user_id)
            clinic_notices = Notification.objects.filter(
                usr_id_id=owner_user_id,
                ntf_type=NotificationType.VACCINATION_REMINDER,
                ntf_reference_table='VACCINATION',
                ntf_reference_id=vaccination.vac_id,
                ntf_title=CLINIC_REMINDER_TITLE,
            ).values_list('ntf_created_at', flat=True)
            for created_at in clinic_notices:
                if clinic_reminder_stage(created_at, vaccination.vac_next_due) == stage:
                    return Response({'already_sent': True})
            NotificationService.create_notification(
                user_id=owner_user_id,
                title=CLINIC_REMINDER_TITLE,
                message=message,
                ntf_type=NotificationType.VACCINATION_REMINDER,
                ref_table='VACCINATION',
                ref_id=vaccination.vac_id,
            )
            transaction.on_commit(
                lambda: payload.update(
                    email_sent=_send_clinic_reminder_email(
                        clinic_name,
                        owner_user.usr_email,
                        pet.pet_name,
                        vaccination.vac_name,
                        vaccination.vac_next_due,
                        message,
                    ),
                ),
            )

        return Response(payload)

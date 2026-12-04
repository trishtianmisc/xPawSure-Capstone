from datetime import datetime, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_screenings.models import AiScreening
from appointments.models import Appointment, AppointmentStatus, SlotStatus, VetSlot
from appointments.serializers import (
    AppointmentListSerializer,
    CreateAppointmentSerializer,
    OwnerAppointmentDetailSerializer,
    OwnerClinicSerializer,
    VetSlotSerializer,
)
from appointments.services import (
    BOOKABLE_VET_FILTERS,
    OWNER_BOOKING_LEAD_MINUTES,
    AppointmentService,
    InvalidRequestError,
    InvalidTransitionError,
    SlotUnavailableError,
    VetSlotService,
    get_clinic_timezone,
)
from clinics.models import Clinic, ClinicSettings
from core.permissions import IsOwner
from owners.models import OwnerProfile
from payments.serializers import PaymentSerializer
from payments.services import PaymentError, PaymentService
from pets.models import Pet
from users.models import StaffPosition, StaffProfile


def _parse_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _parse_uuid(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


def _get_owner_profile(user):
    try:
        return OwnerProfile.objects.get(usr_id=user)
    except OwnerProfile.DoesNotExist:
        return None


class OwnerClinicListView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        clinics = Clinic.objects.filter(
            cln_status='ACTIVE',
            cln_deleted_at__isnull=True,
        ).filter(
            ~Q(settings__cls_allow_owner_booking=False)
        ).order_by('cln_name')

        serializer = OwnerClinicSerializer(clinics, many=True)
        return Response(serializer.data)


class OwnerVetListView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        clinic_id = _parse_uuid(request.query_params.get('clinic_id'))
        date_str = request.query_params.get('date')

        if not clinic_id:
            return Response(
                {'detail': 'clinic_id is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # The date is optional: the owner booking wizard picks the
        # veterinarian before the schedule, so the undated list returns
        # every bookable vet and availability is resolved per date later.
        date = None
        if date_str:
            date = _parse_date(date_str)
            if not date:
                return Response(
                    {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        clinic = Clinic.objects.filter(
            cln_id=clinic_id,
            cln_status='ACTIVE',
            cln_deleted_at__isnull=True,
        ).first()
        if not clinic:
            return Response(
                {'detail': 'Clinic not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        settings = ClinicSettings.objects.filter(cln_id=clinic).first()
        if settings and not settings.cls_allow_owner_booking:
            return Response(
                {'detail': 'This clinic does not accept online bookings.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if date is None:
            return Response([
                {
                    'stf_id': str(vet.stf_id),
                    'full_name': f'{vet.usr_id.usr_first_name} {vet.usr_id.usr_last_name}',
                    'email': vet.usr_id.usr_email,
                    'profile_picture': vet.stf_profile_image or None,
                    'available_count': None,
                }
                for vet in VetSlotService.get_clinic_vets(clinic_id=clinic_id)
            ])

        vets = VetSlotService.get_vets_for_date(
            clinic_id=clinic_id, date=date,
        ).filter(**BOOKABLE_VET_FILTERS)

        data = []
        for vet in vets:
            available = VetSlotService.get_existing_available_slots(
                clinic_id=clinic_id, vet_id=vet.stf_id, date=date,
            )
            count = available.count()
            if count == 0:
                continue
            data.append({
                'stf_id': str(vet.stf_id),
                'full_name': f'{vet.usr_id.usr_first_name} {vet.usr_id.usr_last_name}',
                'email': vet.usr_id.usr_email,
                'profile_picture': vet.stf_profile_image or None,
                'available_count': count,
            })

        return Response(data)


class OwnerAvailableSlotsView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        vet_id = _parse_uuid(request.query_params.get('vet_id'))
        date_str = request.query_params.get('date')

        if not vet_id or not date_str:
            return Response(
                {'detail': 'vet_id and date are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        date = _parse_date(date_str)
        if not date:
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        vet = StaffProfile.objects.filter(
            stf_id=vet_id,
            stf_position=StaffPosition.VETERINARIAN,
            **BOOKABLE_VET_FILTERS,
        ).select_related('cln_id').first()
        if not vet:
            return Response(
                {'detail': 'This veterinarian is not available for booking yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Only slots the clinic already generated are offered; opening this
        # endpoint never creates a schedule for the vet.
        slots = VetSlotService.get_existing_available_slots(
            clinic_id=vet.cln_id_id, vet_id=vet.stf_id, date=date,
        )
        serializer = VetSlotSerializer(slots, many=True)
        return Response(serializer.data)


class OwnerAppointmentListCreateView(APIView):
    permission_classes = [IsOwner]

    def get(self, request):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        apt_status = request.query_params.get('status')
        page = int(request.query_params.get('page', 1))
        page_size = int(request.query_params.get('page_size', 20))

        qs = Appointment.objects.filter(
            pet_id__own_id=owner_profile,
            apt_deleted_at__isnull=True,
        ).exclude(
            apt_status=AppointmentStatus.REVIEW,
        ).select_related(
            'pet_id', 'pet_id__brd_id', 'stf_id__usr_id', 'cln_id',
        )

        if apt_status:
            qs = qs.filter(apt_status=apt_status)

        total = qs.count()
        start = (page - 1) * page_size
        results = qs[start:start + page_size]

        serializer = AppointmentListSerializer(results, many=True)
        return Response({
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size,
            'results': serializer.data,
        })

    def post(self, request):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CreateAppointmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        pet = Pet.objects.filter(
            pet_id=validated['pet_id'],
            own_id=owner_profile,
            pet_is_active=True,
            pet_deleted_at__isnull=True,
        ).first()
        if not pet:
            return Response(
                {'detail': 'Pet not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        screening_id = validated.get('screening_id')
        if not screening_id:
            return Response(
                {'detail': 'A skin scan result is required for this pet before booking.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        screening = AiScreening.objects.filter(
            ais_id=screening_id,
            pet_id=pet,
        ).first()
        if not screening:
            return Response(
                {'detail': 'A skin scan result is required for this pet before booking.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        slot = VetSlot.objects.filter(
            vsl_id=validated['slot_id'],
            vsl_status=SlotStatus.AVAILABLE,
        ).select_related('cln_id').first()
        if not slot:
            return Response(
                {'detail': 'This slot is no longer available.'},
                status=status.HTTP_409_CONFLICT,
            )

        clinic_tz = get_clinic_timezone(slot.cln_id_id)
        slot_start = datetime.combine(slot.vsl_date, slot.vsl_start_time, tzinfo=clinic_tz)
        if slot_start <= datetime.now(clinic_tz) + timedelta(
            minutes=OWNER_BOOKING_LEAD_MINUTES,
        ):
            return Response(
                {
                    'detail': (
                        'This time slot is no longer bookable. '
                        'Please pick a later slot.'
                    ),
                    'code': 'SLOT_TOO_SOON',
                },
                status=status.HTTP_409_CONFLICT,
            )

        clinic_settings = ClinicSettings.objects.filter(cln_id=slot.cln_id).first()
        if clinic_settings and not clinic_settings.cls_allow_owner_booking:
            return Response(
                {'detail': 'This clinic does not accept online bookings.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Expiry is committed before the gate opens: the gate lives in a
        # transaction that rolls back whenever payment is refused.
        PaymentService.expire_due_checkout(validated.get('pay_id'))

        try:
            # Same gate as the receptionist flow: the payment is locked and
            # attached inside the transaction that creates the appointment.
            with transaction.atomic():
                payment = PaymentService.lock_for_booking(
                    clinic_id=slot.cln_id_id,
                    pet_id=pet.pet_id,
                    pay_id=validated.get('pay_id'),
                )
                appointment = AppointmentService.create_appointment(
                    clinic_id=slot.cln_id_id,
                    pet_id=pet.pet_id,
                    slot_id=slot.vsl_id,
                    apt_type=validated['apt_type'],
                    reason=validated.get('reason', ''),
                    created_by=request.user.usr_id,
                    screening=screening,
                )
                if payment is not None:
                    PaymentService.attach(
                        payment=payment,
                        appointment=appointment,
                        actor_user_id=request.user.usr_id,
                        ip_address=request.META.get('REMOTE_ADDR'),
                    )
        except PaymentError as e:
            return Response(
                e.as_dict(),
                status=e.status_code,
            )
        except SlotUnavailableError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = OwnerAppointmentDetailSerializer(appointment)
        return Response(result.data, status=status.HTTP_201_CREATED)


class OwnerAppointmentDetailView(APIView):
    permission_classes = [IsOwner]

    def get(self, request, apt_id):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        appointment = AppointmentService.get_appointment_detail(apt_id)
        if (
            not appointment
            or appointment.apt_deleted_at is not None
            or appointment.pet_id.own_id_id != owner_profile.own_id
            or appointment.apt_status == AppointmentStatus.REVIEW
        ):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = OwnerAppointmentDetailSerializer(appointment)
        return Response(serializer.data)


class OwnerFollowUpCheckoutView(APIView):
    """Create the owner's checkout for an already-scheduled follow-up."""

    permission_classes = [IsOwner]

    def post(self, request, apt_id):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        appointment = AppointmentService.get_appointment_detail(apt_id)
        if (
            not appointment
            or appointment.apt_deleted_at is not None
            or appointment.pet_id.own_id_id != owner_profile.own_id
        ):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        method = request.data.get('method')
        if method not in PaymentService.OWNER_METHODS:
            return Response(
                {
                    'detail': 'method must be GCASH or CARD.',
                    'code': 'VALIDATION_ERROR',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment = PaymentService.create_follow_up_checkout(
                appointment=appointment,
                owner=owner_profile,
                method=method,
                actor_user_id=request.user.usr_id,
                ip_address=request.META.get('REMOTE_ADDR'),
            )
        except PaymentError as exc:
            return Response(exc.as_dict(), status=exc.status_code)

        return Response(
            PaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED,
        )


class OwnerBalanceCheckoutView(APIView):
    """Create or resume online checkout for a confirmed appointment balance."""

    permission_classes = [IsOwner]

    def post(self, request, apt_id):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        appointment = AppointmentService.get_appointment_detail(apt_id)
        if (
            not appointment
            or appointment.apt_deleted_at is not None
            or appointment.pet_id.own_id_id != owner_profile.own_id
        ):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        method = request.data.get('method')
        if method not in PaymentService.OWNER_METHODS:
            return Response(
                {'detail': 'method must be GCASH or CARD.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payment = PaymentService.create_balance_checkout(
                appointment=appointment,
                owner=owner_profile,
                method=method,
                actor_user_id=request.user.usr_id,
                ip_address=request.META.get('REMOTE_ADDR'),
            )
        except PaymentError as exc:
            return Response(exc.as_dict(), status=exc.status_code)

        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class OwnerAppointmentCancelView(APIView):
    permission_classes = [IsOwner]

    def post(self, request, apt_id):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        appointment = AppointmentService.get_appointment_detail(apt_id)
        if (
            not appointment
            or appointment.apt_deleted_at is not None
            or appointment.pet_id.own_id_id != owner_profile.own_id
        ):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if appointment.apt_status not in (
            AppointmentStatus.PENDING,
            AppointmentStatus.CONFIRMED,
        ):
            return Response(
                {'detail': 'This appointment can no longer be cancelled.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reason = (
            request.data.get('reason')
            or request.data.get('apt_cancellation_reason')
            or ''
        )

        try:
            appointment = AppointmentService.update_status(
                apt_id=apt_id,
                new_status=AppointmentStatus.CANCELLED,
                user_id=request.user.usr_id,
                cancellation_reason=reason,
                refund_on_cancellation=True,
                ip_address=request.META.get('REMOTE_ADDR'),
            )
        except InvalidTransitionError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValueError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = OwnerAppointmentDetailSerializer(appointment)
        return Response(serializer.data)


class OwnerAppointmentRescheduleApproveView(APIView):
    """Owner acknowledges the appointment time set by the clinic."""

    permission_classes = [IsOwner]

    def post(self, request, apt_id):
        owner_profile = _get_owner_profile(request.user)
        if not owner_profile:
            return Response(
                {'detail': 'Owner profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            appointment = AppointmentService.approve_reschedule(
                apt_id=apt_id,
                owner_profile=owner_profile,
                user_id=request.user.usr_id,
            )
        except InvalidRequestError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValueError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = OwnerAppointmentDetailSerializer(appointment)
        return Response(serializer.data)

from datetime import datetime, timedelta

from django.db import models, transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from appointments.models import (
    AppointmentRequestStatus,
    AppointmentStatus,
    SlotStatus,
    VetSlot,
)
from appointments.serializers import (
    AppointmentDetailSerializer,
    AppointmentListSerializer,
    ClinicAdminAppointmentDetailSerializer,
    ConfirmFollowUpSerializer,
    CreateAppointmentSerializer,
    GenerateSlotsSerializer,
    ReceptionistAppointmentDetailSerializer,
    ReceptionistAppointmentListSerializer,
    VetSlotSerializer,
)
from appointments.services import (
    AppointmentService,
    InvalidRequestError,
    InvalidTransitionError,
    SlotUnavailableError,
    VetSlotService,
)
from core.permissions import HasRole, IsClinicAdmin, IsReceptionist
from payments.services import PaymentError, PaymentService
from users.models import UserRole


def _parse_date_param(query_params, name):
    raw = query_params.get(name)
    if not raw:
        return None, None
    try:
        return datetime.strptime(raw, '%Y-%m-%d').date(), None
    except ValueError:
        return None, f"Invalid '{name}'; expected YYYY-MM-DD."


class AvailableSlotsView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request):
        from users.models import StaffProfile

        vet_id = request.query_params.get('vet_id')
        date_str = request.query_params.get('date')

        if not vet_id or not date_str:
            return Response(
                {'detail': 'vet_id and date are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        slots = VetSlotService.get_available_slots(
            clinic_id=staff.cln_id_id,
            vet_id=vet_id,
            date=date,
        )

        serializer = VetSlotSerializer(slots, many=True)
        return Response(serializer.data)


class VetListView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request):
        from datetime import datetime

        from users.models import StaffPosition, StaffProfile

        date_str = request.query_params.get('date')
        if not date_str:
            return Response(
                {'detail': 'date is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        vets = VetSlotService.get_vets_for_date(
            clinic_id=staff.cln_id_id,
            date=date,
        )

        data = [
            {
                'stf_id': str(v.stf_id),
                'full_name': f'{v.usr_id.usr_first_name} {v.usr_id.usr_last_name}',
                'email': v.usr_id.usr_email,
            }
            for v in vets
        ]

        return Response(data)


class AppointmentListCreateView(APIView):

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsReceptionist()]
        return [HasRole(UserRole.RECEPTIONIST, UserRole.CLINIC_ADMIN)()]

    def get(self, request):
        from users.models import StaffProfile

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        date, date_error = _parse_date_param(request.query_params, 'date')
        if date_error:
            return Response(
                {'detail': date_error},
                status=status.HTTP_400_BAD_REQUEST,
            )
        overdue = request.query_params.get('overdue') in ('1', 'true', 'True')
        has_request = request.query_params.get('has_request') in ('1', 'true', 'True')
        apt_status = request.query_params.get('status')
        vet_id = request.query_params.get('vet_id')
        pet_id = request.query_params.get('pet_id')
        search = request.query_params.get('search')
        page = int(request.query_params.get('page', 1))
        page_size = int(request.query_params.get('page_size', 20))
        sort = request.query_params.get('sort', '').strip()

        date_from, date_from_error = _parse_date_param(
            request.query_params, 'date_from',
        )
        if date_from_error:
            return Response(
                {'detail': date_from_error},
                status=status.HTTP_400_BAD_REQUEST,
            )
        date_to, date_to_error = _parse_date_param(
            request.query_params, 'date_to',
        )
        if date_to_error:
            return Response(
                {'detail': date_to_error},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if date_from and date_to and date_from > date_to:
            return Response(
                {'detail': "'date_from' cannot be after 'date_to'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = AppointmentService.list_appointments(
            clinic_id=staff.cln_id_id,
            date=date,
            status=apt_status,
            vet_id=vet_id,
            pet_id=pet_id,
            search=search,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            overdue=overdue,
            sort=sort,
            has_request=has_request,
        )

        # The vet request block (including the reason) is receptionist-only;
        # clinic admins share the base list, which never carries it.
        if request.user.usr_role == UserRole.CLINIC_ADMIN:
            serializer = AppointmentListSerializer(data['results'], many=True)
        else:
            serializer = ReceptionistAppointmentListSerializer(
                data['results'], many=True,
            )
        return Response({
            'total': data['total'],
            'page': data['page'],
            'page_size': data['page_size'],
            'total_pages': data['total_pages'],
            'results': serializer.data,
        })

    def post(self, request):
        from users.models import StaffProfile

        serializer = CreateAppointmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Expiry is committed before the gate opens: the gate lives in a
        # transaction that rolls back whenever payment is refused.
        PaymentService.expire_due_checkout(serializer.validated_data.get('pay_id'))

        try:
            # The payment row is locked here and released only when the
            # appointment commits, so one payment can never book twice.
            with transaction.atomic():
                payment = PaymentService.lock_for_booking(
                    clinic_id=staff.cln_id_id,
                    pet_id=serializer.validated_data['pet_id'],
                    pay_id=serializer.validated_data.get('pay_id'),
                )
                appointment = AppointmentService.create_appointment(
                    clinic_id=staff.cln_id_id,
                    pet_id=serializer.validated_data['pet_id'],
                    slot_id=serializer.validated_data['slot_id'],
                    apt_type=serializer.validated_data['apt_type'],
                    reason=serializer.validated_data.get('reason', ''),
                    created_by=request.user.usr_id,
                    initial_status=AppointmentStatus.CONFIRMED,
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

        result = ReceptionistAppointmentDetailSerializer(appointment)
        return Response(result.data, status=status.HTTP_201_CREATED)


class AppointmentVolumeView(APIView):
    permission_classes = [IsClinicAdmin]

    def get(self, request):
        from users.models import StaffProfile

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        date_from, date_from_error = _parse_date_param(
            request.query_params, 'date_from',
        )
        if date_from_error:
            return Response(
                {'detail': date_from_error},
                status=status.HTTP_400_BAD_REQUEST,
            )
        date_to, date_to_error = _parse_date_param(
            request.query_params, 'date_to',
        )
        if date_to_error:
            return Response(
                {'detail': date_to_error},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if date_from and date_to and date_from > date_to:
            return Response(
                {'detail': "'date_from' cannot be after 'date_to'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        results = AppointmentService.get_volume(
            clinic_id=staff.cln_id_id,
            date_from=date_from,
            date_to=date_to,
            vet_id=request.query_params.get('vet_id'),
            status=request.query_params.get('status'),
        )
        return Response({'results': results})


class AppointmentDetailView(APIView):
    permission_classes = [HasRole(UserRole.RECEPTIONIST, UserRole.VETERINARIAN)]

    def get_permissions(self):
        """Clinic Admin gets read-only access; writes stay receptionist-level."""
        if self.request.method == 'GET':
            return [HasRole(
                UserRole.RECEPTIONIST,
                UserRole.VETERINARIAN,
                UserRole.CLINIC_ADMIN,
            )()]
        return [permission() for permission in self.permission_classes]

    def get_serializer_class(self, request):
        role = getattr(request.user, 'usr_role', None)
        if role == UserRole.CLINIC_ADMIN:
            return ClinicAdminAppointmentDetailSerializer
        if role == UserRole.VETERINARIAN:
            return AppointmentDetailSerializer
        return ReceptionistAppointmentDetailSerializer

    @staticmethod
    def _vet_guard(request, appointment):
        if getattr(request.user, 'usr_role', None) != UserRole.VETERINARIAN:
            return None

        from users.models import StaffProfile

        staff = StaffProfile.objects.filter(usr_id=request.user).first()
        if staff is None or appointment.stf_id_id != staff.stf_id:
            return Response(
                {'detail': 'You do not have permission to access this appointment.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    @staticmethod
    def _get_clinic_id(request):
        from users.models import StaffProfile

        staff = StaffProfile.objects.filter(usr_id=request.user).first()
        return staff.cln_id_id if staff else None

    def _in_clinic(self, request, appointment):
        clinic_id = self._get_clinic_id(request)
        if not appointment or clinic_id is None:
            return False
        return appointment.cln_id_id == clinic_id

    def get(self, request, apt_id):
        appointment = AppointmentService.get_appointment_detail(apt_id)
        if not self._in_clinic(request, appointment):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        guard = self._vet_guard(request, appointment)
        if guard is not None:
            return guard

        serializer = self.get_serializer_class(request)(appointment)
        return Response(serializer.data)

    def patch(self, request, apt_id):
        appointment = AppointmentService.get_appointment_detail(apt_id)
        if not self._in_clinic(request, appointment):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        new_status = request.data.get('apt_status')
        cancellation_reason = (
            request.data.get('apt_cancellation_reason')
            or request.data.get('cancellation_reason')
            or ''
        )

        if not new_status:
            return Response(
                {'detail': 'apt_status is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        valid_statuses = [s[0] for s in AppointmentStatus.choices]
        if new_status not in valid_statuses:
            return Response(
                {'detail': f'Invalid status. Must be one of: {", ".join(valid_statuses)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        appointment = AppointmentService.get_appointment_detail(apt_id)
        if not appointment:
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        guard = self._vet_guard(request, appointment)
        if guard is not None:
            return guard

        if (
            getattr(request.user, 'usr_role', None) == UserRole.VETERINARIAN
        ):
            return Response(
                {
                    'detail': 'Veterinarians must submit a reschedule or '
                    'cancellation request instead of changing the status '
                    'directly.',
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        is_cancelling = new_status == AppointmentStatus.CANCELLED
        # A receptionist cancelling while a vet request is open is acting on
        # that request: give the cancellation a neutral, owner-safe reason
        # (the stored text may be shown to the owner) when none was supplied.
        if (
            is_cancelling
            and not cancellation_reason
            and appointment.apt_request_status == AppointmentRequestStatus.OPEN
        ):
            cancellation_reason = 'Cancelled by clinic'

        try:
            appointment = AppointmentService.update_status(
                apt_id=apt_id,
                new_status=new_status,
                user_id=request.user.usr_id,
                cancellation_reason=cancellation_reason,
                refund_on_cancellation=is_cancelling,
                refund_requires_reschedule=False,
                refund_reason='Receptionist cancelled the appointment.',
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

        serializer = ReceptionistAppointmentDetailSerializer(appointment)
        return Response(serializer.data)


class RecordAppointmentBalanceCashView(APIView):
    """Record cash for an appointment balance without checking the patient in."""

    permission_classes = [IsReceptionist]

    def post(self, request, apt_id):
        appointment = AppointmentService.get_appointment_detail(apt_id)
        clinic_id = AppointmentDetailView._get_clinic_id(request)
        if (
            appointment is None
            or clinic_id is None
            or appointment.cln_id_id != clinic_id
        ):
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            payment = PaymentService.record_balance(
                appointment=appointment,
                method='CASH',
                actor_user_id=request.user.usr_id,
                ip_address=request.META.get('REMOTE_ADDR'),
            )
        except PaymentError as exc:
            return Response(exc.as_dict(), status=exc.status_code)
        except ValueError:
            return Response(
                {'detail': 'Appointment not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        if payment is None:
            return Response(
                {'detail': 'There is no remaining balance to record.'},
                status=status.HTTP_409_CONFLICT,
            )
        from payments.serializers import PaymentSerializer
        return Response(PaymentSerializer(payment).data, status=status.HTTP_200_OK)


class AppointmentRequestDeclineView(APIView):
    """Receptionist declines a vet's open request without touching the appointment."""

    permission_classes = [IsReceptionist]

    def post(self, request, apt_id):
        from users.models import StaffProfile

        staff = StaffProfile.objects.filter(usr_id=request.user).first()
        if staff is None or staff.cln_id_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            appointment = AppointmentService.decline_request(
                apt_id=apt_id,
                clinic_id=staff.cln_id_id,
                user_id=request.user.usr_id,
                note=request.data.get('note', ''),
            )
        except InvalidRequestError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_404_NOT_FOUND)

        serializer = ReceptionistAppointmentDetailSerializer(appointment)
        return Response(serializer.data)


class AppointmentRescheduleView(APIView):
    """Receptionist moves an appointment to another slot of the same vet."""

    permission_classes = [IsReceptionist]

    def post(self, request, apt_id):
        from users.models import StaffProfile

        slot_id = request.data.get('slot_id')
        if not slot_id:
            return Response(
                {'detail': 'slot_id is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        staff = StaffProfile.objects.filter(usr_id=request.user).first()
        if staff is None or staff.cln_id_id is None:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            appointment = AppointmentService.reschedule_appointment(
                apt_id=apt_id,
                clinic_id=staff.cln_id_id,
                slot_id=slot_id,
                user_id=request.user.usr_id,
            )
        # A stale or foreign slot is reported as a plain 400 (not 409) so
        # the receptionist sees a clear "pick another slot" message.
        except SlotUnavailableError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except InvalidRequestError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except InvalidTransitionError as e:
            return Response({'detail': str(e)}, status=status.HTTP_409_CONFLICT)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_404_NOT_FOUND)

        serializer = ReceptionistAppointmentDetailSerializer(appointment)
        return Response(serializer.data)


class ConfirmFollowUpView(APIView):
    permission_classes = [IsReceptionist]

    def post(self, request, apt_id):
        from users.models import StaffProfile

        serializer = ConfirmFollowUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            appointment = AppointmentService.confirm_follow_up(
                apt_id=apt_id,
                clinic_id=staff.cln_id_id,
                slot_id=serializer.validated_data['slot_id'],
                user_id=request.user.usr_id,
            )
        except PermissionError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_403_FORBIDDEN,
            )
        except ValueError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_404_NOT_FOUND,
            )
        except InvalidTransitionError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except SlotUnavailableError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_409_CONFLICT,
            )

        return Response(ReceptionistAppointmentDetailSerializer(appointment).data)


class ScheduleView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request):
        start_str = request.query_params.get('start_date')
        end_str = request.query_params.get('end_date')
        vet_id = request.query_params.get('vet_id')

        if not start_str or not end_str:
            return Response(
                {'detail': 'start_date and end_date are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            start_date = datetime.strptime(start_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (end_date - start_date).days > 7:
            return Response(
                {'detail': 'Date range cannot exceed 7 days.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from users.models import StaffProfile
        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = VetSlotService.get_all_slots_for_date_range(
            clinic_id=staff.cln_id_id,
            start_date=start_date,
            end_date=end_date,
            vet_id=vet_id,
        )

        return Response(data)


class VetScheduleListView(APIView):
    permission_classes = [IsReceptionist]

    def get(self, request):
        from users.models import StaffProfile

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        date_str = request.query_params.get('date')
        date = None
        if date_str:
            try:
                date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                return Response(
                    {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        data = VetSlotService.get_vet_list_summary(
            clinic_id=staff.cln_id_id,
            date=date,
        )

        return Response(data)


class GenerateSlotsView(APIView):
    permission_classes = [IsReceptionist]

    def post(self, request):
        serializer = GenerateSlotsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        start_str = serializer.validated_data['start_date']
        end_str = serializer.validated_data['end_date']
        vet_id = serializer.validated_data.get('vet_id')

        try:
            start_date = datetime.strptime(start_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (end_date - start_date).days > 30:
            return Response(
                {'detail': 'Date range cannot exceed 30 days.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from users.models import StaffPosition, StaffProfile
        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if vet_id:
            vets = StaffProfile.objects.filter(
                stf_id=vet_id,
                cln_id_id=staff.cln_id_id,
                stf_position=StaffPosition.VETERINARIAN,
                usr_id__usr_is_active=True,
            )
        else:
            vets = StaffProfile.objects.filter(
                cln_id_id=staff.cln_id_id,
                stf_position=StaffPosition.VETERINARIAN,
                usr_id__usr_is_active=True,
            )

        total_created = 0
        already_existed = 0
        skipped_dates = []
        skipped_seen = set()
        num_days = (end_date - start_date).days + 1

        for vet in vets:
            for i in range(num_days):
                date = start_date + timedelta(days=i)
                # get_or_generate_slots returns the existing set untouched, so
                # count before and after to report only what this call created.
                before = VetSlot.objects.filter(
                    cln_id_id=staff.cln_id_id,
                    stf_id=vet.stf_id,
                    vsl_date=date,
                ).count()
                slots = VetSlotService.get_or_generate_slots(
                    clinic_id=staff.cln_id_id,
                    vet_id=vet.stf_id,
                    date=date,
                )
                after = slots.count()
                if after == 0:
                    # No operating hours / closed that day (clinic-wide, so a
                    # date is reported once even when generating for all vets).
                    date_key = date.isoformat()
                    if date_key not in skipped_seen:
                        skipped_seen.add(date_key)
                        skipped_dates.append({
                            'date': date_key,
                            'reason': 'clinic_closed',
                        })
                    continue
                total_created += after - before
                already_existed += before

        return Response({
            'generated': True,
            'slots_created': total_created,
            'already_existed': already_existed,
            'skipped_dates': skipped_dates,
        })


class SlotStatusView(APIView):
    permission_classes = [IsReceptionist]

    def patch(self, request, slot_id):
        from users.models import StaffProfile

        new_status = request.data.get('status')
        if not new_status:
            return Response(
                {'detail': 'status is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_status not in (SlotStatus.AVAILABLE, SlotStatus.BLOCKED):
            return Response(
                {'detail': 'status must be AVAILABLE or BLOCKED.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            slot = VetSlotService.toggle_slot_status(
                slot_id=slot_id,
                clinic_id=staff.cln_id_id,
                new_status=new_status,
            )
        except ValueError as e:
            return Response(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            'vsl_id': str(slot.vsl_id),
            'status': slot.vsl_status,
        })


class BulkBlockSlotsView(APIView):
    permission_classes = [IsReceptionist]

    def post(self, request, vet_id):
        from users.models import StaffProfile

        date_str = request.query_params.get('date')
        if not date_str:
            return Response(
                {'detail': 'date query parameter is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            staff = StaffProfile.objects.get(usr_id=request.user)
        except StaffProfile.DoesNotExist:
            return Response(
                {'detail': 'Staff profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = VetSlotService.block_remaining_for_vet(
            clinic_id=staff.cln_id_id,
            vet_id=vet_id,
            date=date,
        )

        return Response(result)

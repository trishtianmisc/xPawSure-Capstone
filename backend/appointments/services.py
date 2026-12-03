import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.functions import TruncDay
from django.utils import timezone

from appointments.models import (
    Appointment,
    AppointmentRequestStatus,
    AppointmentRequestType,
    AppointmentStatus,
    AppointmentType,
    SlotStatus,
    VetSlot,
)
from audit_log.models import AuditAction
from audit_log.services import AuditService
from clinics.models import ClinicOperatingHours, ClinicSettings
from users.models import StaffPosition, StaffProfile, User, UserRole

logger = logging.getLogger(__name__)

# Clinic operations run in Philippine time; day boundaries for appointment
# date ranges and volume buckets are pinned here (not via global TIME_ZONE)
# so no other module's day semantics are affected.
CLINIC_TIMEZONE = ZoneInfo('Asia/Manila')

# How long past the scheduled time a CONFIRMED appointment may still be
# checked in before the auto-close logic marks it as NO_SHOW. The frontend
# mirrors this value when hiding the Check In action.
NO_SHOW_GRACE_MINUTES = 60

# Whitelisted `sort` values for GET /api/appointments/. The `-` prefix means
# descending (newest first), which is the default and matches the model's
# Meta ordering. apt_id breaks ties so pagination stays stable.
_APPOINTMENT_SORT_FIELDS = {
    'apt_scheduled_at': ('apt_scheduled_at', 'apt_id'),
    '-apt_scheduled_at': ('-apt_scheduled_at', 'apt_id'),
}


def get_clinic_timezone(clinic_id):
    try:
        timezone_name = ClinicSettings.objects.values_list(
            'cls_timezone', flat=True,
        ).get(cln_id_id=clinic_id)
    except ClinicSettings.DoesNotExist:
        return CLINIC_TIMEZONE

    try:
        return ZoneInfo(timezone_name)
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        logger.warning(
            'Invalid timezone %r for clinic %s; using %s.',
            timezone_name, clinic_id, CLINIC_TIMEZONE,
        )
        return CLINIC_TIMEZONE


def _clinic_day_bounds(day, tz=CLINIC_TIMEZONE):
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    return start, start + timedelta(days=1)


# A pet becomes a clinic patient once it has a non-deleted appointment at the
# clinic that was not cancelled or marked as a no-show. This is the canonical
# definition for the clinic admin KPI, the receptionist Patients directory,
# the clinic admin Patients page, and the clinic's AI screening stats/reports.
NON_PATIENT_APPOINTMENT_STATUSES = (
    AppointmentStatus.CANCELLED,
    AppointmentStatus.NO_SHOW,
)

UPCOMING_APPOINTMENT_STATUSES = (
    AppointmentStatus.PENDING,
    AppointmentStatus.CONFIRMED,
)


def clinic_patient_appointment_exists(clinic_id):
    """Canonical patient semi-join for row-scoped models (e.g. screenings).

    Returns Exists() over OuterRef('pet_id'): the pet has at least one
    non-deleted appointment at this clinic that was neither cancelled nor a
    no-show. A semi-join never fans out, so counts and aggregates built on
    it report every row exactly once.
    """
    return models.Exists(
        Appointment.objects.filter(
            pet_id=models.OuterRef('pet_id'),
            cln_id_id=clinic_id,
            apt_deleted_at__isnull=True,
        ).exclude(apt_status__in=NON_PATIENT_APPOINTMENT_STATUSES)
    )


def filter_clinic_patients(qs, clinic_id):
    return qs.filter(clinic_patient_appointment_exists(clinic_id)).distinct()


def last_visit_annotation(clinic_id, now):
    latest = Appointment.objects.filter(
        pet_id=models.OuterRef('pk'),
        cln_id_id=clinic_id,
        apt_deleted_at__isnull=True,
        apt_scheduled_at__lt=now,
    ).exclude(
        apt_status__in=NON_PATIENT_APPOINTMENT_STATUSES,
    ).values('pet_id').annotate(
        value=models.Max('apt_scheduled_at'),
    ).values('value')[:1]

    return models.Subquery(latest, output_field=models.DateTimeField())


def upcoming_appointment_annotation(clinic_id, now):
    upcoming = Appointment.objects.filter(
        pet_id=models.OuterRef('pk'),
        cln_id_id=clinic_id,
        apt_deleted_at__isnull=True,
        apt_status__in=UPCOMING_APPOINTMENT_STATUSES,
        apt_scheduled_at__gte=now,
    ).values('pet_id').annotate(
        value=models.Min('apt_scheduled_at'),
    ).values('value')[:1]

    return models.Subquery(upcoming, output_field=models.DateTimeField())


class SlotUnavailableError(Exception):
    pass


class InvalidTransitionError(Exception):
    pass


class InvalidRequestError(Exception):
    pass
def _reconcile_past_due(clinic_id):
    """Refresh overdue appointment statuses during reads.

    There is no scheduler: past-due PENDING/CONFIRMED appointments are closed
    when the dashboard or the appointment list is read. The work is scoped to
    one clinic and never breaks the read that triggered it.
    """
    try:
        AppointmentService.close_past_due(clinic_id=clinic_id)
    except Exception:
        logger.exception('Past-due reconcile failed for clinic %s', clinic_id)


def _audit(**kwargs):
    try:
        AuditService.log(**kwargs)
    except Exception as e:
        logger.warning('Audit log failed: %s', e)


def _notify(user_id, title, message, ntf_type, ref_id=None):
    if not user_id:
        return
    try:
        from notifications.services import NotificationService

        NotificationService.create_notification(
            user_id=user_id,
            title=title,
            message=message,
            ntf_type=ntf_type,
            ref_table='APPOINTMENT',
            ref_id=str(ref_id) if ref_id else None,
        )
    except Exception as e:
        logger.warning('Notification failed: %s', e)


def _assert_no_open_request(appointment):
    if appointment.apt_request_status == AppointmentRequestStatus.OPEN:
        raise InvalidRequestError(
            'This appointment already has an open request. '
            'Wait for the clinic to handle it before submitting another.',
        )


def _notify_request_submitted(appointment, verb):
    """Neutral notice to every receptionist of the appointment's clinic.

    Only receptionists handle vet requests (reschedule/decline are
    receptionist-only endpoints), so clinic admins are not addressed.

    The message never contains the vet's reason text; it only says which
    action was requested and when the appointment is scheduled.
    """
    from notifications.models import NotificationType

    staff_ids = User.objects.filter(
        usr_role=UserRole.RECEPTIONIST,
        staffprofile__cln_id=appointment.cln_id_id,
    ).values_list('usr_id', flat=True)
    for uid in staff_ids:
        _notify(
            user_id=uid,
            title=f'{verb} Requested',
            message=(
                f'{verb} requested for {appointment.pet_id.pet_name} on '
                f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}.'
            ),
            ntf_type=NotificationType.SYSTEM,
            ref_id=appointment.apt_id,
        )


def _notify_assigned_vet(appointment, *, title, message, ntf_type):
    staff = getattr(appointment, 'stf_id', None)
    if not staff:
        return
    _notify(
        user_id=staff.usr_id_id,
        title=title,
        message=message,
        ntf_type=ntf_type,
        ref_id=appointment.apt_id,
    )


# A veterinarian is only bookable once their account is set up. Staff creation
# leaves usr_must_change_password=True until the vet logs in for the first time,
# so an "active" account that still holds the temporary password cannot serve
# appointments yet.
BOOKABLE_VET_FILTERS = {
    'usr_id__usr_is_active': True,
    'usr_id__usr_must_change_password': False,
}

# Owner bookings must start this many minutes from now (clinic timezone);
# slots that already started or start sooner are neither listed nor accepted.
OWNER_BOOKING_LEAD_MINUTES = 30


DAY_MAP = {
    0: 'MON',
    1: 'TUE',
    2: 'WED',
    3: 'THU',
    4: 'FRI',
    5: 'SAT',
    6: 'SUN',
}


class VetSlotService:

    @staticmethod
    @transaction.atomic
    def get_or_generate_slots(clinic_id, vet_id, date):
        day_of_week = DAY_MAP[date.weekday()]

        try:
            operating_hours = ClinicOperatingHours.objects.select_for_update().get(
                cln_id_id=clinic_id, day_of_week=day_of_week,
            )
        except ClinicOperatingHours.DoesNotExist:
            return VetSlot.objects.none()

        if (
            operating_hours.is_closed
            or not operating_hours.opening_time
            or not operating_hours.closing_time
        ):
            return VetSlot.objects.none()

        existing = VetSlot.objects.filter(
            cln_id=clinic_id, stf_id=vet_id, vsl_date=date,
        ).order_by('vsl_start_time')

        if existing.exists():
            return existing

        try:
            clinic_settings = ClinicSettings.objects.get(cln_id_id=clinic_id)
            duration = clinic_settings.cls_appointment_duration
        except ClinicSettings.DoesNotExist:
            duration = 30

        opening = operating_hours.opening_time
        closing = operating_hours.closing_time

        slots = []
        current_dt = datetime.combine(date, opening)
        closing_dt = datetime.combine(date, closing)

        while current_dt + timedelta(minutes=duration) <= closing_dt:
            end_dt = current_dt + timedelta(minutes=duration)
            slots.append(VetSlot(
                cln_id_id=clinic_id,
                stf_id_id=vet_id,
                vsl_date=date,
                vsl_start_time=current_dt.time(),
                vsl_end_time=end_dt.time(),
                vsl_status=SlotStatus.AVAILABLE,
            ))
            current_dt = end_dt

        VetSlot.objects.bulk_create(slots, ignore_conflicts=True)

        return VetSlot.objects.filter(
            cln_id_id=clinic_id, stf_id_id=vet_id, vsl_date=date,
        ).order_by('vsl_start_time')

    @staticmethod
    def get_available_slots(clinic_id, vet_id, date):
        return VetSlotService.get_or_generate_slots(
            clinic_id, vet_id, date,
        ).filter(vsl_status=SlotStatus.AVAILABLE)

    @staticmethod
    def get_existing_available_slots(clinic_id, vet_id, date):
        """Available slots the clinic has already generated for this vet/date.

        Owner-facing reads never create slots, so a vet without a published
        schedule shows no times instead of silently being handed a full day.
        Slots that already started or start within the owner booking lead
        time are never offered.
        """
        slots = VetSlot.objects.filter(
            cln_id_id=clinic_id,
            stf_id_id=vet_id,
            vsl_date=date,
            vsl_status=SlotStatus.AVAILABLE,
        ).order_by('vsl_start_time')

        cutoff = datetime.now(get_clinic_timezone(clinic_id)) + timedelta(
            minutes=OWNER_BOOKING_LEAD_MINUTES,
        )
        if date < cutoff.date():
            return slots.none()
        if date == cutoff.date():
            return slots.filter(vsl_start_time__gt=cutoff.time())
        return slots

    @staticmethod
    def get_vets_for_date(clinic_id, date):
        day_of_week = DAY_MAP[date.weekday()]
        return StaffProfile.objects.filter(
            cln_id_id=clinic_id,
            stf_position=StaffPosition.VETERINARIAN,
            usr_id__usr_is_active=True,
            cln_id__operating_hours__day_of_week=day_of_week,
            cln_id__operating_hours__is_closed=False,
        ).select_related('usr_id').distinct()

    @staticmethod
    def get_clinic_vets(clinic_id):
        """Every bookable veterinarian at the clinic, undated.

        Used by the owner booking wizard when the veterinarian is chosen
        before the schedule: without a date there is no operating-hours
        filter and no per-day slot count, so availability is decided per
        date on the schedule step instead. Vets whose account setup is not
        finished are excluded so an owner can never book them.
        """
        return StaffProfile.objects.filter(
            cln_id_id=clinic_id,
            stf_position=StaffPosition.VETERINARIAN,
            **BOOKABLE_VET_FILTERS,
        ).select_related('usr_id')

    @staticmethod
    def get_all_slots_for_date_range(clinic_id, start_date, end_date, vet_id=None):
        from datetime import timedelta

        vets_qs = StaffProfile.objects.filter(
            cln_id_id=clinic_id,
            stf_position=StaffPosition.VETERINARIAN,
            usr_id__usr_is_active=True,
        ).select_related('usr_id')

        if vet_id:
            vets_qs = vets_qs.filter(stf_id=vet_id)

        operating_hours = {
            oh.day_of_week: oh
            for oh in ClinicOperatingHours.objects.filter(cln_id_id=clinic_id)
        }

        num_days = (end_date - start_date).days + 1
        date_range = [start_date + timedelta(days=i) for i in range(num_days)]

        # One clinic-clock "now" for every is_past flag in this response, so
        # the schedule grid, its block-confirmation counts, and the
        # block-remaining service all agree on which slots have passed.
        now = datetime.now(get_clinic_timezone(clinic_id))

        all_slots = VetSlot.objects.filter(
            cln_id_id=clinic_id,
            vsl_date__gte=start_date,
            vsl_date__lte=end_date,
        ).select_related('vsl_appointment', 'vsl_appointment__pet_id')

        if vet_id:
            all_slots = all_slots.filter(stf_id=vet_id)

        slots_by_vet_date = {}
        for slot in all_slots:
            key = (str(slot.stf_id_id), str(slot.vsl_date))
            if key not in slots_by_vet_date:
                slots_by_vet_date[key] = []
            slots_by_vet_date[key].append(slot)

        result_vets = []
        for vet in vets_qs:
            vet_days = []
            for date in date_range:
                day_of_week = DAY_MAP[date.weekday()]
                oh = operating_hours.get(day_of_week)

                if oh is None or oh.is_closed:
                    vet_days.append({
                        'date': str(date),
                        'is_working': False,
                        'slots': [],
                    })
                    continue

                key = (str(vet.stf_id), str(date))
                existing_slots = slots_by_vet_date.get(key, [])

                if not existing_slots:
                    vet_days.append({
                        'date': str(date),
                        'is_working': True,
                        'slots': [],
                    })
                    continue

                slot_data = []
                for s in existing_slots:
                    apt_info = None
                    if s.vsl_appointment:
                        apt = s.vsl_appointment
                        pet_name = apt.pet_id.pet_name if apt.pet_id else 'Unknown'
                        owner_name = 'Unknown'
                        if apt.pet_id and apt.pet_id.own_id and apt.pet_id.own_id.usr_id:
                            u = apt.pet_id.own_id.usr_id
                            owner_name = f'{u.usr_first_name} {u.usr_last_name}'
                        apt_info = {
                            'apt_id': str(apt.apt_id),
                            'pet_name': pet_name,
                            'owner_name': owner_name,
                            'apt_type': apt.apt_type,
                            'apt_status': apt.apt_status,
                        }

                    slot_data.append({
                        'vsl_id': str(s.vsl_id),
                        'vsl_start_time': s.vsl_start_time.strftime('%H:%M'),
                        'vsl_end_time': s.vsl_end_time.strftime('%H:%M'),
                        'status': s.vsl_status,
                        'is_past': (
                            s.vsl_date < now.date()
                            or (s.vsl_date == now.date() and s.vsl_start_time < now.time())
                        ),
                        'appointment': apt_info,
                    })

                vet_days.append({
                    'date': str(date),
                    'is_working': True,
                    'slots': slot_data,
                })

            result_vets.append({
                'stf_id': str(vet.stf_id),
                'full_name': f'{vet.usr_id.usr_first_name} {vet.usr_id.usr_last_name}',
                'days': vet_days,
            })

        return {
            'start_date': str(start_date),
            'end_date': str(end_date),
            'vets': result_vets,
        }

    @staticmethod
    def get_vet_list_summary(clinic_id, date=None):
        today = date or datetime.now(get_clinic_timezone(clinic_id)).date()
        day_of_week = DAY_MAP[today.weekday()]

        vets = StaffProfile.objects.filter(
            cln_id_id=clinic_id,
            stf_position=StaffPosition.VETERINARIAN,
            usr_id__usr_is_active=True,
        ).select_related('usr_id')

        operating_hours = {
            oh.day_of_week: oh
            for oh in ClinicOperatingHours.objects.filter(cln_id_id=clinic_id)
        }

        today_slots = VetSlot.objects.filter(
            cln_id_id=clinic_id,
            vsl_date=today,
        )

        slots_by_vet = {}
        for slot in today_slots:
            vet_key = str(slot.stf_id_id)
            if vet_key not in slots_by_vet:
                slots_by_vet[vet_key] = {'total': 0, 'booked': 0, 'available': 0, 'blocked': 0}
            slots_by_vet[vet_key]['total'] += 1
            if slot.vsl_status == SlotStatus.BOOKED:
                slots_by_vet[vet_key]['booked'] += 1
            elif slot.vsl_status == SlotStatus.BLOCKED:
                slots_by_vet[vet_key]['blocked'] += 1
            else:
                slots_by_vet[vet_key]['available'] += 1

        oh_today = operating_hours.get(day_of_week)
        is_working_today = oh_today is not None and not oh_today.is_closed

        result = []
        for vet in vets:
            vet_id_str = str(vet.stf_id)
            counts = slots_by_vet.get(vet_id_str, {'total': 0, 'booked': 0, 'available': 0, 'blocked': 0})
            result.append({
                'stf_id': vet_id_str,
                'full_name': f'{vet.usr_id.usr_first_name} {vet.usr_id.usr_last_name}',
                'today_summary': {
                    'total_slots': counts['total'],
                    'booked': counts['booked'],
                    'available': counts['available'],
                    'blocked': counts['blocked'],
                    'is_working': is_working_today,
                    'has_slots': counts['total'] > 0,
                },
            })

        return {'vets': result}

    @staticmethod
    def get_vet_schedule_for_date_range(clinic_id, vet_id, start_date, end_date):
        return VetSlotService.get_all_slots_for_date_range(
            clinic_id, start_date, end_date, vet_id=vet_id,
        )

    @staticmethod
    @transaction.atomic
    def toggle_slot_status(slot_id, clinic_id, new_status):
        if new_status not in (SlotStatus.AVAILABLE, SlotStatus.BLOCKED):
            raise ValueError(f'Invalid status: {new_status}. Must be AVAILABLE or BLOCKED.')

        slot = VetSlot.objects.select_for_update().get(
            vsl_id=slot_id,
            cln_id_id=clinic_id,
        )

        if new_status == SlotStatus.BLOCKED and slot.vsl_appointment:
            raise ValueError('Cannot block a slot that has an appointment. Cancel the appointment first.')

        if slot.vsl_status == new_status:
            return slot

        slot.vsl_status = new_status
        slot.save(update_fields=['vsl_status', 'vsl_updated_at'])
        return slot

    @staticmethod
    @transaction.atomic
    def block_remaining_for_vet(clinic_id, vet_id, date):
        slots = VetSlot.objects.select_for_update().filter(
            stf_id=vet_id,
            vsl_date=date,
            cln_id_id=clinic_id,
        )

        # Same clinic clock as the schedule response's is_past flags: "rest of
        # today" never touches slots that have already started.
        now = datetime.now(get_clinic_timezone(clinic_id))

        blocked_count = 0
        skipped_booked = 0
        skipped_passed = 0
        for slot in slots:
            if slot.vsl_status == SlotStatus.BOOKED:
                skipped_booked += 1
            elif slot.vsl_status == SlotStatus.AVAILABLE:
                if (
                    slot.vsl_date < now.date()
                    or (slot.vsl_date == now.date() and slot.vsl_start_time < now.time())
                ):
                    skipped_passed += 1
                    continue
                slot.vsl_status = SlotStatus.BLOCKED
                slot.save(update_fields=['vsl_status', 'vsl_updated_at'])
                blocked_count += 1

        return {
            'blocked': blocked_count,
            'skipped_booked': skipped_booked,
            'skipped_passed': skipped_passed,
        }


class AppointmentService:

    VALID_TRANSITIONS = {
        AppointmentStatus.REVIEW: [
            AppointmentStatus.CANCELLED,
        ],
        AppointmentStatus.CONFIRMATION: [
            AppointmentStatus.CANCELLED,
        ],
        AppointmentStatus.PENDING: [
            AppointmentStatus.CONFIRMED,
            AppointmentStatus.CANCELLED,
        ],
        AppointmentStatus.CONFIRMED: [
            AppointmentStatus.CHECKED_IN,
            AppointmentStatus.CANCELLED,
            AppointmentStatus.NO_SHOW,
        ],
        AppointmentStatus.CHECKED_IN: [
            AppointmentStatus.IN_PROGRESS,
            AppointmentStatus.COMPLETED,
            AppointmentStatus.CANCELLED,
            AppointmentStatus.NO_SHOW,
        ],
        AppointmentStatus.IN_PROGRESS: [
            AppointmentStatus.COMPLETED,
            AppointmentStatus.CANCELLED,
        ],
        AppointmentStatus.COMPLETED: [],
        AppointmentStatus.CANCELLED: [],
        AppointmentStatus.NO_SHOW: [],
    }

    @staticmethod
    @transaction.atomic
    def create_appointment(
        clinic_id, pet_id, slot_id, apt_type, reason, created_by,
        screening=None, initial_status=AppointmentStatus.PENDING,
    ):
        try:
            slot = VetSlot.objects.select_for_update().get(
                vsl_id=slot_id,
                vsl_status=SlotStatus.AVAILABLE,
                cln_id_id=clinic_id,
            )
        except VetSlot.DoesNotExist:
            raise SlotUnavailableError('This slot is no longer available.')

        vet = StaffProfile.objects.select_related('usr_id').filter(
            stf_id=slot.stf_id_id,
        ).first()
        if (
            vet is None
            or not vet.usr_id.usr_is_active
            or vet.usr_id.usr_must_change_password
        ):
            raise SlotUnavailableError(
                'This veterinarian is not available for bookings yet.'
            )

        day_of_week = DAY_MAP[slot.vsl_date.weekday()]
        try:
            operating_hours = ClinicOperatingHours.objects.select_for_update().get(
                cln_id_id=clinic_id, day_of_week=day_of_week,
            )
        except ClinicOperatingHours.DoesNotExist:
            raise ValueError('The clinic is closed on this day.')

        if operating_hours.is_closed:
            raise ValueError('The clinic is closed on this day.')
        if (
            not operating_hours.opening_time
            or not operating_hours.closing_time
            or slot.vsl_start_time < operating_hours.opening_time
            or slot.vsl_end_time > operating_hours.closing_time
        ):
            raise ValueError('This slot is outside the clinic operating hours.')

        from pets.models import Pet
        try:
            pet = Pet.objects.get(pet_id=pet_id, pet_is_active=True)
        except Pet.DoesNotExist:
            raise ValueError('Pet not found or inactive.')

        scheduled_at = timezone.make_aware(
            datetime.combine(slot.vsl_date, slot.vsl_start_time),
            get_clinic_timezone(clinic_id),
        )

        appointment = Appointment.objects.create(
            pet_id_id=pet_id,
            cln_id_id=clinic_id,
            stf_id=slot.stf_id,
            apt_type=apt_type,
            apt_status=initial_status,
            apt_scheduled_at=scheduled_at,
            apt_reason=reason,
            apt_created_by_id=created_by,
            apt_screening=screening,
        )

        slot.vsl_appointment = appointment
        slot.vsl_status = SlotStatus.BOOKED
        slot.save(update_fields=['vsl_appointment', 'vsl_status', 'vsl_updated_at'])

        _audit(
            user_id=str(created_by),
            action=AuditAction.BOOK_APPOINTMENT,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description=f'Appointment booked for pet {pet.pet_name}',
            new_values={
                'pet_id': str(pet_id),
                'vet_id': str(slot.stf_id_id),
                'slot_date': str(slot.vsl_date),
                'apt_type': apt_type,
                'apt_status': str(initial_status),
            },
        )

        from notifications.models import NotificationType

        if initial_status == AppointmentStatus.CONFIRMED:
            _notify(
                user_id=pet.own_id.usr_id_id,
                title='Appointment Confirmed',
                message=(
                    f'Your appointment for {pet.pet_name} on '
                    f'{slot.vsl_date} at {slot.vsl_start_time.strftime("%H:%M")} '
                    f'has been confirmed.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
                ref_id=appointment.apt_id,
            )
            _notify_assigned_vet(
                appointment,
                title='New Appointment Confirmed',
                message=(
                    f'{pet.pet_name} has a confirmed appointment on '
                    f'{slot.vsl_date} at '
                    f'{slot.vsl_start_time.strftime("%H:%M")}.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
            )
        else:
            _notify(
                user_id=pet.own_id.usr_id_id,
                title='Appointment Request Sent',
                message=(
                    f'Your appointment request for {pet.pet_name} on '
                    f'{slot.vsl_date} at {slot.vsl_start_time.strftime("%H:%M")} '
                    f'is awaiting clinic confirmation.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CREATED,
                ref_id=appointment.apt_id,
            )

        return appointment

    @staticmethod
    @transaction.atomic
    def confirm_follow_up(apt_id, clinic_id, slot_id, user_id):
        try:
            appointment = Appointment.objects.select_for_update().select_related(
                'pet_id__own_id',
            ).get(
                apt_id=apt_id,
                apt_deleted_at__isnull=True,
            )
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        if appointment.cln_id_id != clinic_id:
            raise PermissionError('This appointment belongs to another clinic.')

        if appointment.apt_type != AppointmentType.FOLLOW_UP:
            raise InvalidTransitionError(
                'Only follow-up appointments can be confirmed this way.',
            )

        if appointment.apt_status != AppointmentStatus.REVIEW:
            raise InvalidTransitionError(
                f'Cannot confirm a follow-up appointment from status '
                f'{appointment.apt_status}.',
            )

        if appointment.stf_id_id is None:
            raise InvalidTransitionError(
                'This follow-up appointment has no assigned veterinarian.',
            )

        try:
            slot = VetSlot.objects.select_for_update().get(vsl_id=slot_id)
        except VetSlot.DoesNotExist:
            raise SlotUnavailableError('This slot is no longer available.')

        if (
            slot.cln_id_id != clinic_id
            or slot.stf_id_id != appointment.stf_id_id
            or slot.vsl_status != SlotStatus.AVAILABLE
            or slot.vsl_appointment_id is not None
        ):
            raise SlotUnavailableError(
                'This slot is not available for the assigned veterinarian.',
            )

        scheduled_at = timezone.make_aware(
            datetime.combine(slot.vsl_date, slot.vsl_start_time),
            CLINIC_TIMEZONE,
        )
        if scheduled_at < datetime.now(CLINIC_TIMEZONE):
            raise SlotUnavailableError('This slot is in the past.')

        # A free follow-up has nothing to wait for; confirming it immediately
        # avoids a CONFIRMATION status that the owner cannot pay out of.
        from payments.services import PaymentService

        fee = PaymentService.get_fee(clinic_id)
        new_status = (
            AppointmentStatus.CONFIRMED
            if fee <= 0
            else AppointmentStatus.CONFIRMATION
        )

        appointment.apt_scheduled_at = scheduled_at
        appointment.apt_status = new_status
        appointment.save(update_fields=[
            'apt_scheduled_at', 'apt_status', 'apt_updated_at',
        ])

        slot.vsl_appointment = appointment
        slot.vsl_status = SlotStatus.BOOKED
        slot.save(update_fields=[
            'vsl_appointment', 'vsl_status', 'vsl_updated_at',
        ])

        _audit(
            user_id=str(user_id),
            action=AuditAction.BOOK_APPOINTMENT,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description=(
                'Follow-up appointment scheduled and confirmed; the clinic '
                'charges no consultation fee.'
                if fee <= 0
                else 'Follow-up appointment scheduled and set to confirmation; '
                     'awaiting owner payment.'
            ),
            old_values={'apt_status': AppointmentStatus.REVIEW},
            new_values={
                'apt_status': new_status,
                'apt_scheduled_at': scheduled_at.isoformat(),
                'slot_id': str(slot.vsl_id),
            },
        )

        from notifications.models import NotificationType

        owner_user_id = (
            appointment.pet_id.own_id.usr_id_id
            if appointment.pet_id and appointment.pet_id.own_id
            else None
        )
        if fee <= 0:
            _notify(
                user_id=owner_user_id,
                title='Follow-Up Confirmed',
                message=(
                    f'Your follow-up appointment for '
                    f'{appointment.pet_id.pet_name} on '
                    f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M} '
                    f'is confirmed.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
                ref_id=appointment.apt_id,
            )
            _notify_assigned_vet(
                appointment,
                title='New Appointment Confirmed',
                message=(
                    f'{appointment.pet_id.pet_name} has a confirmed '
                    f'follow-up appointment on '
                    f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
            )
        else:
            _notify(
                user_id=owner_user_id,
                title='Follow-Up Scheduled',
                message=(
                    f'Your follow-up appointment for '
                    f'{appointment.pet_id.pet_name} on '
                    f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M} '
                    f'is reserved. Pay the consultation fee in the app to '
                    f'confirm it.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CREATED,
                ref_id=appointment.apt_id,
            )

        return appointment

    @staticmethod
    @transaction.atomic
    def confirm_follow_up_payment(*, appointment, payment, user_id):
        """Confirm a scheduled follow-up after its payment succeeds.

        This transition is deliberately not part of ``VALID_TRANSITIONS``:
        only the payment success path may move CONFIRMATION to CONFIRMED, so a
        receptionist cannot bypass payment through the generic status endpoint.
        """
        try:
            appointment = Appointment.objects.select_for_update().select_related(
                'pet_id__own_id', 'cln_id',
            ).get(
                apt_id=appointment.apt_id,
                apt_deleted_at__isnull=True,
            )
        except Appointment.DoesNotExist:
            raise InvalidTransitionError('Appointment not found.')

        from notifications.models import NotificationType
        from payments.models import Payment, PaymentKind, PaymentStatus
        from payments.services import PaymentService

        try:
            payment = Payment.objects.select_for_update().get(pk=payment.pk)
        except Payment.DoesNotExist:
            raise InvalidTransitionError('Payment not found.')

        if appointment.apt_type != AppointmentType.FOLLOW_UP:
            raise InvalidTransitionError(
                'Only follow-up appointments can be confirmed this way.',
            )
        if appointment.apt_status == AppointmentStatus.CONFIRMED:
            return appointment
        if appointment.apt_status != AppointmentStatus.CONFIRMATION:
            raise InvalidTransitionError(
                f'Cannot confirm a follow-up appointment from status '
                f'{appointment.apt_status}.',
            )
        if appointment.apt_scheduled_at < datetime.now(
            get_clinic_timezone(appointment.cln_id_id),
        ):
            raise InvalidTransitionError(
                'Cannot confirm an appointment that has already passed.',
            )
        if payment.pay_status != PaymentStatus.PAID:
            raise InvalidTransitionError(
                'This appointment requires a completed payment.',
            )
        if payment.cln_id_id != appointment.cln_id_id:
            raise InvalidTransitionError(
                'This payment does not belong to the appointment clinic.',
            )
        if payment.own_id_id != appointment.pet_id.own_id_id:
            raise InvalidTransitionError(
                'This payment does not belong to the appointment owner.',
            )
        if payment.apt_id_id is not None and payment.apt_id_id != appointment.apt_id:
            raise InvalidTransitionError(
                'This payment has already been used for another appointment.',
            )
        required_amount = (
            PaymentService.down_payment_amount(
                PaymentService.get_fee(appointment.cln_id_id),
            )
            if payment.pay_kind == PaymentKind.DOWN_PAYMENT
            else PaymentService.get_fee(appointment.cln_id_id)
        )
        if payment.pay_amount < required_amount:
            raise InvalidTransitionError(
                'The payment does not cover the consultation fee.',
            )

        old_status = appointment.apt_status
        appointment.apt_status = AppointmentStatus.CONFIRMED
        appointment.save(update_fields=['apt_status', 'apt_updated_at'])

        if payment.apt_id_id is None:
            PaymentService.attach(
                payment=payment,
                appointment=appointment,
                actor_user_id=user_id,
            )

        if user_id:
            _audit(
                user_id=str(user_id),
                action=AuditAction.UPDATE,
                module='appointments',
                table_name='APPOINTMENT',
                record_id=str(appointment.apt_id),
                description=(
                    'Follow-up payment received; status changed from '
                    f'{old_status} to {AppointmentStatus.CONFIRMED}'
                ),
                old_values={'apt_status': old_status},
                new_values={'apt_status': AppointmentStatus.CONFIRMED},
            )

        _notify(
            user_id=appointment.pet_id.own_id.usr_id_id,
            title='Follow-Up Confirmed',
            message=(
                f'Your follow-up appointment for {appointment.pet_id.pet_name} on '
                f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M} '
                f'is confirmed.'
            ),
            ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
            ref_id=appointment.apt_id,
        )
        _notify_assigned_vet(
            appointment,
            title='New Appointment Confirmed',
            message=(
                f'{appointment.pet_id.pet_name} has a confirmed follow-up '
                f'appointment on '
                f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}.'
            ),
            ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
        )

        return appointment

    @staticmethod
    @transaction.atomic
    def update_status(
        apt_id, new_status, user_id, cancellation_reason=None,
        refund_on_cancellation=False, refund_requires_reschedule=True,
        refund_reason=None, ip_address=None, balance_confirmed=False,
        balance_method=None,
    ):
        try:
            appointment = Appointment.objects.select_for_update().get(apt_id=apt_id)
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        current = appointment.apt_status
        was_rescheduled = appointment.apt_rescheduled_at is not None
        allowed = AppointmentService.VALID_TRANSITIONS.get(current, [])

        if new_status not in allowed:
            raise InvalidTransitionError(
                f'Cannot transition from {current} to {new_status}.',
            )

        tz = get_clinic_timezone(appointment.cln_id_id)
        now = datetime.now(tz)
        is_past_due = appointment.apt_scheduled_at < now

        if new_status == AppointmentStatus.CONFIRMED and is_past_due:
            raise InvalidTransitionError(
                'Cannot confirm an appointment that has already passed.',
            )
        if new_status == AppointmentStatus.CHECKED_IN:
            apt_day = appointment.apt_scheduled_at.astimezone(tz).date()
            if now.date() < apt_day:
                raise InvalidTransitionError(
                    'Cannot check in before the appointment date.',
                )

            # Owners pay 50% online; the remaining balance is collected at the
            # counter. A check-in is only valid once the receptionist confirms
            # that money and records how it was paid.
            from payments.services import PaymentError, PaymentService

            summary = PaymentService.balance_summary(appointment)
            if summary['balance_due'] > 0:
                if not balance_confirmed:
                    raise InvalidTransitionError(
                        'Confirm the remaining balance was paid before '
                        'checking in.',
                    )
                if not balance_method:
                    raise InvalidTransitionError(
                        'Choose how the remaining balance was paid.',
                    )
                try:
                    PaymentService.record_balance(
                        appointment=appointment,
                        method=balance_method,
                        actor_user_id=user_id,
                        ip_address=ip_address,
                    )
                except PaymentError as exc:
                    raise InvalidTransitionError(exc.detail) from exc
        if new_status == AppointmentStatus.NO_SHOW and not is_past_due:
            raise InvalidTransitionError(
                'Cannot mark an appointment as no-show before its '
                'scheduled time.',
            )

        old_status = current
        appointment.apt_status = new_status

        if new_status == AppointmentStatus.CHECKED_IN:
            appointment.apt_checked_in_at = now
        elif new_status == AppointmentStatus.COMPLETED:
            appointment.apt_completed_at = now
        elif new_status == AppointmentStatus.CANCELLED:
            appointment.apt_cancelled_at = now
            appointment.apt_cancellation_reason = cancellation_reason
            # Acting on a vet's open request (cancel or reschedule) by
            # cancelling the appointment resolves the request in the same
            # atomic block as the status change.
            if appointment.apt_request_status == AppointmentRequestStatus.OPEN:
                appointment.apt_request_status = AppointmentRequestStatus.RESOLVED
                appointment.apt_resolved_by_id = user_id
                appointment.apt_resolved_at = now

        if new_status in (AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW):
            slot = getattr(appointment, 'vet_slot', None)
            if slot is not None:
                slot.vsl_appointment = None
                slot.vsl_status = SlotStatus.AVAILABLE
                slot.save(update_fields=['vsl_appointment', 'vsl_status', 'vsl_updated_at'])

        appointment.save()

        if (
            new_status == AppointmentStatus.CANCELLED
            and refund_on_cancellation
            and (was_rescheduled or not refund_requires_reschedule)
        ):
            # Owner cancellation keeps its reschedule gate; receptionist
            # cancellation refunds any linked paid fee.
            from payments.services import PaymentService

            PaymentService.refund_for_cancelled_appointment(
                appointment=appointment,
                actor_user_id=user_id,
                reason=refund_reason,
                ip_address=ip_address,
            )

        # System-triggered changes (the past-due reconcile on read) pass
        # user_id=None; there is no system user to attribute and a failed
        # audit insert would poison the enclosing atomic block, so skip
        # auditing when there is no actor.
        if user_id:
            _audit(
                user_id=str(user_id),
                action=AuditAction.UPDATE,
                module='appointments',
                table_name='APPOINTMENT',
                record_id=str(appointment.apt_id),
                description=f'Status changed from {old_status} to {new_status}',
                old_values={'apt_status': old_status},
                new_values={'apt_status': new_status},
            )

        if new_status == AppointmentStatus.COMPLETED and user_id:
            from consultations.services import ConsultationService

            ConsultationService.sync_follow_up_for_completed_appointment(
                appointment=appointment,
                user_id=user_id,
            )

        from notifications.models import NotificationType

        owner_user_id = None
        if appointment.pet_id and appointment.pet_id.own_id:
            owner_user_id = appointment.pet_id.own_id.usr_id_id

        if new_status == AppointmentStatus.CONFIRMED:
            _notify(
                user_id=owner_user_id,
                title='Appointment Confirmed',
                message=(
                    f'Your appointment for {appointment.pet_id.pet_name} on '
                    f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M} '
                    f'has been confirmed.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
                ref_id=appointment.apt_id,
            )
            _notify_assigned_vet(
                appointment,
                title='New Appointment Confirmed',
                message=(
                    f'{appointment.pet_id.pet_name} has a confirmed appointment '
                    f'on {appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}.'
                ),
                ntf_type=NotificationType.APPOINTMENT_CONFIRMED,
            )
        elif new_status == AppointmentStatus.CHECKED_IN:
            _notify_assigned_vet(
                appointment,
                title='Patient Checked In',
                message=(
                    f'{appointment.pet_id.pet_name} has checked in and is '
                    f'ready for consultation.'
                ),
                ntf_type=NotificationType.CONSULTATION_AVAILABLE,
            )
        elif new_status == AppointmentStatus.CANCELLED:
            if old_status != AppointmentStatus.REVIEW:
                reason_text = (
                    f' Reason: {cancellation_reason}' if cancellation_reason else ''
                )
                _notify(
                    user_id=owner_user_id,
                    title='Appointment Cancelled',
                    message=(
                        f'Your appointment for {appointment.pet_id.pet_name} on '
                        f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M} '
                        f'has been cancelled.{reason_text}'
                    ),
                    ntf_type=NotificationType.APPOINTMENT_CANCELLED,
                    ref_id=appointment.apt_id,
                )

        return appointment

    @staticmethod
    def close_past_due(clinic_id=None):
        """Close appointments whose scheduled time has passed.

        CONFIRMATION past its scheduled time becomes CANCELLED ("Payment not
        completed before appointment time") and releases its slot; PENDING past
        its scheduled time becomes CANCELLED ("Not confirmed in time");
        CONFIRMED more than NO_SHOW_GRACE_MINUTES past becomes NO_SHOW.
        Replaces the removed hourly Celery beat job; reads trigger it
        instead.

        Idempotent and concurrency-safe: candidate rows are scoped to a
        single clinic, and every transition re-checks the row under
        ``select_for_update()`` inside ``update_status()``, so two readers
        racing on the same appointment cannot both apply a transition.

        Returns a summary dict: ``{'cancelled': n, 'no_show': n}``.
        """
        if clinic_id is not None:
            clinic_ids = [clinic_id]
        else:
            clinic_ids = list(
                Appointment.objects.filter(
                    apt_status__in=[
                        AppointmentStatus.PENDING,
                        AppointmentStatus.CONFIRMED,
                    ],
                    apt_deleted_at__isnull=True,
                ).values_list('cln_id_id', flat=True).distinct()
            )

        summary = {'cancelled': 0, 'no_show': 0}

        for current_clinic_id in clinic_ids:
            tz = get_clinic_timezone(current_clinic_id)
            now = datetime.now(tz)
            grace_cutoff = now - timedelta(minutes=NO_SHOW_GRACE_MINUTES)

            pending_ids = Appointment.objects.filter(
                cln_id_id=current_clinic_id,
                apt_status=AppointmentStatus.PENDING,
                apt_scheduled_at__lt=now,
                apt_deleted_at__isnull=True,
            ).values_list('apt_id', flat=True)

            confirmation_ids = Appointment.objects.filter(
                cln_id_id=current_clinic_id,
                apt_status=AppointmentStatus.CONFIRMATION,
                apt_scheduled_at__lt=now,
                apt_deleted_at__isnull=True,
            ).values_list('apt_id', flat=True)

            for apt_id in confirmation_ids:
                try:
                    AppointmentService.update_status(
                        apt_id=apt_id,
                        new_status=AppointmentStatus.CANCELLED,
                        user_id=None,
                        cancellation_reason='Payment not completed before appointment time',
                    )
                    summary['cancelled'] += 1
                except (InvalidTransitionError, ValueError):
                    # Another reader already moved this row, or it is no longer
                    # eligible — skip it and keep processing the rest.
                    continue

            for apt_id in pending_ids:
                try:
                    AppointmentService.update_status(
                        apt_id=apt_id,
                        new_status=AppointmentStatus.CANCELLED,
                        user_id=None,
                        cancellation_reason='Not confirmed in time',
                    )
                    summary['cancelled'] += 1
                except (InvalidTransitionError, ValueError):
                    # Another reader already moved this row, or it is no longer
                    # eligible — skip it and keep processing the rest.
                    continue

            confirmed_ids = Appointment.objects.filter(
                cln_id_id=current_clinic_id,
                apt_status=AppointmentStatus.CONFIRMED,
                apt_scheduled_at__lt=grace_cutoff,
                apt_deleted_at__isnull=True,
            ).values_list('apt_id', flat=True)

            for apt_id in confirmed_ids:
                try:
                    AppointmentService.update_status(
                        apt_id=apt_id,
                        new_status=AppointmentStatus.NO_SHOW,
                        user_id=None,
                    )
                    summary['no_show'] += 1
                except (InvalidTransitionError, ValueError):
                    continue

        if summary['cancelled'] or summary['no_show']:
            logger.info(
                'Past-due close for %s: %d cancelled, %d no-show.',
                clinic_id or 'all clinics',
                summary['cancelled'],
                summary['no_show'],
            )
        return summary

    @staticmethod
    @transaction.atomic
    def decline_request(apt_id, clinic_id, user_id, note):
        """Receptionist declines a vet's open request; the appointment is untouched."""
        from notifications.models import NotificationType

        note = (note or '').strip()
        if not note:
            raise InvalidRequestError('A decline note is required.')
        if len(note) > 200:
            raise InvalidRequestError(
                'The decline note must be 200 characters or fewer.',
            )

        try:
            appointment = (
                Appointment.objects.select_for_update(of=('self',)).select_related(
                    'apt_requested_by',
                ).get(
                    apt_id=apt_id,
                    cln_id_id=clinic_id,
                    apt_deleted_at__isnull=True,
                )
            )
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        if appointment.apt_request_status != AppointmentRequestStatus.OPEN:
            raise InvalidRequestError('This appointment has no open request.')

        appointment.apt_request_status = AppointmentRequestStatus.DECLINED
        appointment.apt_decline_note = note
        appointment.apt_resolved_by_id = user_id
        appointment.apt_resolved_at = timezone.now()
        appointment.save(
            update_fields=[
                'apt_request_status',
                'apt_decline_note',
                'apt_resolved_by',
                'apt_resolved_at',
                'apt_updated_at',
            ],
        )

        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description=f'Request declined: {note}',
            old_values={'apt_request_status': AppointmentRequestStatus.OPEN},
            new_values={
                'apt_request_status': AppointmentRequestStatus.DECLINED,
                'apt_decline_note': note,
                'apt_resolved_by': str(user_id),
            },
        )

        # The requesting vet is the only other party who may see the note.
        if appointment.apt_requested_by and appointment.apt_requested_by.usr_id:
            _notify(
                user_id=appointment.apt_requested_by.usr_id.usr_id,
                title='Request Declined',
                message=(
                    f'The clinic declined your request for '
                    f'{appointment.pet_id.pet_name} on '
                    f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}. '
                    f'Note: {note}'
                ),
                ntf_type=NotificationType.SYSTEM,
                ref_id=appointment.apt_id,
            )

        return appointment

    @staticmethod
    @transaction.atomic
    def reschedule_appointment(apt_id, clinic_id, slot_id, user_id):
        """Receptionist moves an appointment to another slot of the same vet.

        The appointment row and the target slot are both locked so two
        receptionists can never take the same slot or resolve the same
        request concurrently.
        """
        from notifications.models import NotificationType

        try:
            appointment = Appointment.objects.select_for_update().get(
                apt_id=apt_id,
                cln_id_id=clinic_id,
                apt_deleted_at__isnull=True,
            )
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        if appointment.apt_status not in (
            AppointmentStatus.PENDING,
            AppointmentStatus.CONFIRMED,
        ):
            raise InvalidTransitionError(
                'Only pending or confirmed appointments can be rescheduled.',
            )

        try:
            slot = VetSlot.objects.select_for_update().get(vsl_id=slot_id)
        except (VetSlot.DoesNotExist, ValidationError, ValueError):
            raise SlotUnavailableError('That slot is no longer available.')

        if (
            slot.stf_id_id != appointment.stf_id_id
            or slot.cln_id_id != appointment.cln_id_id
        ):
            raise InvalidRequestError(
                "That slot does not belong to this appointment's veterinarian.",
            )

        if slot.vsl_status != SlotStatus.AVAILABLE or slot.vsl_appointment_id:
            raise SlotUnavailableError('That slot is no longer available.')

        tz = get_clinic_timezone(appointment.cln_id_id)
        slot_start = timezone.make_aware(
            datetime.combine(slot.vsl_date, slot.vsl_start_time), tz,
        )
        if slot_start < datetime.now(tz):
            raise SlotUnavailableError('This slot is in the past.')

        old_slot = getattr(appointment, 'vet_slot', None)
        if old_slot is not None and old_slot.vsl_id != slot.vsl_id:
            old_slot.vsl_appointment = None
            old_slot.vsl_status = SlotStatus.AVAILABLE
            old_slot.save(
                update_fields=['vsl_appointment', 'vsl_status', 'vsl_updated_at'],
            )

        slot.vsl_appointment = appointment
        slot.vsl_status = SlotStatus.BOOKED
        slot.save(update_fields=['vsl_appointment', 'vsl_status', 'vsl_updated_at'])

        old_scheduled_at = appointment.apt_scheduled_at
        appointment.apt_scheduled_at = slot_start
        # Every move needs the owner's acknowledgement. A second reschedule
        # clears any earlier approval so the owner is asked again.
        appointment.apt_rescheduled_at = timezone.now()
        appointment.apt_reschedule_acknowledged_at = None

        # Only a reschedule request is acted on by rescheduling; a cancel
        # request stays open until it is cancelled or declined.
        resolving = (
            appointment.apt_request_status == AppointmentRequestStatus.OPEN
            and appointment.apt_request_type == AppointmentRequestType.RESCHEDULE
        )
        if resolving:
            appointment.apt_request_status = AppointmentRequestStatus.RESOLVED
            appointment.apt_resolved_by_id = user_id
            appointment.apt_resolved_at = timezone.now()

        appointment.save()

        new_values = {
            'apt_scheduled_at': str(slot_start),
            'apt_rescheduled_at': str(appointment.apt_rescheduled_at),
            'apt_reschedule_acknowledged_at': None,
            'old_slot': str(old_slot.vsl_id) if old_slot else None,
            'new_slot': str(slot.vsl_id),
        }
        if resolving:
            new_values['apt_request_status'] = AppointmentRequestStatus.RESOLVED
        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description='Appointment rescheduled',
            old_values={'apt_scheduled_at': str(old_scheduled_at)},
            new_values=new_values,
        )

        owner_user_id = None
        if appointment.pet_id and appointment.pet_id.own_id:
            owner_user_id = appointment.pet_id.own_id.usr_id_id

        if resolving:
            # The vet's reason is never shown to the owner; this neutral
            # explanation is only used when the reschedule resolves the
            # vet's own request.
            message = (
                f'Your veterinarian is unavailable. Your appointment for '
                f'{appointment.pet_id.pet_name} is now '
                f'{appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}.'
            )
        else:
            message = (
                f'Your appointment for {appointment.pet_id.pet_name} has been '
                f'rescheduled to {appointment.apt_scheduled_at:%Y-%m-%d at %H:%M}.'
            )
        _notify(
            user_id=owner_user_id,
            title='Appointment Rescheduled',
            message=message,
            ntf_type=NotificationType.APPOINTMENT_RESCHEDULED,
            ref_id=appointment.apt_id,
        )

        return appointment

    @staticmethod
    @transaction.atomic
    def approve_reschedule(apt_id, owner_profile, user_id):
        """Record the owner's acknowledgement of a rescheduled appointment.

        Approval only acknowledges the new time; the appointment status is
        left unchanged and the owner can still cancel it. The row is locked
        so a concurrent second reschedule cannot be approved by mistake.
        """
        try:
            appointment = (
                Appointment.objects.select_for_update()
                .select_related('pet_id__own_id')
                .get(
                    apt_id=apt_id,
                    pet_id__own_id=owner_profile,
                    apt_deleted_at__isnull=True,
                )
            )
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        if appointment.apt_status not in (
            AppointmentStatus.PENDING,
            AppointmentStatus.CONFIRMED,
        ):
            raise InvalidRequestError(
                'This appointment can no longer be approved.',
            )

        if appointment.apt_rescheduled_at is None:
            raise InvalidRequestError(
                'This appointment has not been rescheduled.',
            )

        if appointment.apt_reschedule_acknowledged_at is not None:
            # Double taps and retries are harmless: return the same state.
            return appointment

        tz = get_clinic_timezone(appointment.cln_id_id)
        if appointment.apt_scheduled_at <= datetime.now(tz):
            raise InvalidRequestError(
                'This appointment can no longer be approved.',
            )

        acknowledged_at = timezone.now()
        appointment.apt_reschedule_acknowledged_at = acknowledged_at
        appointment.save(
            update_fields=[
                'apt_reschedule_acknowledged_at',
                'apt_updated_at',
            ],
        )

        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description='Owner approved rescheduled appointment',
            old_values={'apt_reschedule_acknowledged_at': None},
            new_values={
                'apt_reschedule_acknowledged_at': str(acknowledged_at),
            },
        )

        return appointment

    @staticmethod
    def list_appointments(clinic_id, date=None, status=None, vet_id=None,
                          pet_id=None, search=None, date_from=None,
                          date_to=None, page=1, page_size=20, overdue=False,
                          sort='', has_request=False):
        # Statuses shown in this list (and the overdue filter) must be
        # current, so refresh past-due appointments for this clinic first.
        _reconcile_past_due(clinic_id)
        tz = get_clinic_timezone(clinic_id)
        qs = Appointment.objects.filter(
            cln_id_id=clinic_id, apt_deleted_at__isnull=True,
        ).select_related(
            'pet_id', 'stf_id__usr_id', 'apt_created_by',
            'apt_requested_by__usr_id',
        )

        if date:
            day_start, day_end = _clinic_day_bounds(date, tz)
            qs = qs.filter(
                apt_scheduled_at__gte=day_start,
                apt_scheduled_at__lt=day_end,
            )
        if date_from:
            qs = qs.filter(
                apt_scheduled_at__gte=timezone.make_aware(
                    datetime.combine(date_from, time.min), tz,
                ),
            )
        if date_to:
            qs = qs.filter(
                apt_scheduled_at__lt=timezone.make_aware(
                    datetime.combine(date_to + timedelta(days=1), time.min),
                    tz,
                ),
            )
        if overdue:
            qs = qs.filter(
                apt_status__in=[
                    AppointmentStatus.PENDING,
                    AppointmentStatus.CONFIRMED,
                ],
                apt_scheduled_at__lt=datetime.now(tz),
            )
        if status:
            qs = qs.filter(apt_status=status)
        if has_request:
            qs = qs.filter(
                apt_request_status=AppointmentRequestStatus.OPEN,
            )
        if vet_id:
            qs = qs.filter(stf_id_id=vet_id)
        if pet_id:
            qs = qs.filter(pet_id_id=pet_id)
        if search:
            qs = qs.filter(
                models.Q(pet_id__pet_name__icontains=search)
                | models.Q(apt_created_by__usr_first_name__icontains=search)
                | models.Q(apt_created_by__usr_last_name__icontains=search)
            )

        qs = qs.order_by(
            *_APPOINTMENT_SORT_FIELDS.get(
                sort, _APPOINTMENT_SORT_FIELDS['-apt_scheduled_at'],
            )
        )

        total = qs.count()
        start = (page - 1) * page_size
        results = qs[start:start + page_size]

        return {
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size,
            'results': results,
        }

    @staticmethod
    def get_volume(clinic_id, date_from=None, date_to=None, vet_id=None,
                   status=None):
        tz = get_clinic_timezone(clinic_id)
        if date_to is None:
            date_to = datetime.now(tz).date()
        if date_from is None:
            date_from = date_to - timedelta(days=29)

        start = timezone.make_aware(
            datetime.combine(date_from, time.min), tz,
        )
        end_exclusive = timezone.make_aware(
            datetime.combine(date_to + timedelta(days=1), time.min),
            tz,
        )
        qs = Appointment.objects.filter(
            cln_id_id=clinic_id,
            apt_deleted_at__isnull=True,
            apt_scheduled_at__gte=start,
            apt_scheduled_at__lt=end_exclusive,
        )
        if vet_id:
            qs = qs.filter(stf_id_id=vet_id)
        if status:
            qs = qs.filter(apt_status=status)

        rows = (
            qs.annotate(day=TruncDay('apt_scheduled_at', tzinfo=tz))
            .values('day')
            .annotate(count=models.Count('apt_id'))
            .order_by('day')
        )
        counts = {
            row['day'].date().isoformat(): row['count']
            for row in rows
        }

        results = []
        day = date_from
        while day <= date_to:
            key = day.isoformat()
            results.append({'date': key, 'count': counts.get(key, 0)})
            day += timedelta(days=1)
        return results

    @staticmethod
    def get_appointment_detail(apt_id):
        try:
            return Appointment.objects.select_related(
                'pet_id', 'pet_id__own_id', 'pet_id__brd_id',
                'stf_id__usr_id', 'cln_id', 'apt_created_by',
                'apt_screening', 'apt_screening__dis_id',
                'apt_requested_by__usr_id', 'apt_resolved_by',
            ).get(apt_id=apt_id)
        except Appointment.DoesNotExist:
            return None

    @staticmethod
    def get_status_change(appointment):
        """Who set the appointment's current status, and when.

        Staff transitions write an AuditLog entry; the past-due auto-close
        runs with ``user_id=None`` and intentionally skips auditing, so those
        are attributed by fallback: a cancelled PENDING appointment with the
        auto-close reason, or a NO_SHOW with no audit at all, is the system.
        """
        from audit_log.models import AuditLog

        logs = AuditLog.objects.filter(
            adl_record_id=appointment.apt_id,
            adl_table_name='APPOINTMENT',
            adl_module='appointments',
            adl_action=AuditAction.UPDATE,
        ).order_by('-adl_created_at')[:20]

        for log in logs:
            if (log.adl_new_values or {}).get('apt_status') == appointment.apt_status:
                user = User.objects.filter(usr_id=log.usr_id).values(
                    'usr_first_name', 'usr_last_name', 'usr_role',
                ).first()
                name = None
                role = None
                if user:
                    name = (
                        f"{user['usr_first_name']} {user['usr_last_name']}".strip()
                        or None
                    )
                    role = user['usr_role']
                return {
                    'changed_at': log.adl_created_at,
                    'changed_by': name or 'Unknown',
                    'changed_by_role': role,
                    'source': 'STAFF',
                }

        auto_closable = (
            appointment.apt_cancellation_reason == 'Not confirmed in time'
        )
        if appointment.apt_status == AppointmentStatus.CANCELLED:
            return {
                'changed_at': appointment.apt_cancelled_at or appointment.apt_updated_at,
                'changed_by': 'System (auto-close)' if auto_closable else 'Unknown',
                'changed_by_role': None,
                'source': 'SYSTEM' if auto_closable else 'UNKNOWN',
            }
        if appointment.apt_status == AppointmentStatus.NO_SHOW:
            return {
                'changed_at': appointment.apt_updated_at,
                'changed_by': 'System (auto-close)',
                'changed_by_role': None,
                'source': 'SYSTEM',
            }
        return {
            'changed_at': None,
            'changed_by': None,
            'changed_by_role': None,
            'source': None,
        }

    @staticmethod
    def get_today_appointments(clinic_id):
        tz = get_clinic_timezone(clinic_id)
        day_start, day_end = _clinic_day_bounds(datetime.now(tz).date(), tz)
        return Appointment.objects.filter(
            cln_id_id=clinic_id,
            apt_scheduled_at__gte=day_start,
            apt_scheduled_at__lt=day_end,
            apt_deleted_at__isnull=True,
        ).select_related(
            'pet_id', 'stf_id__usr_id',
        ).order_by('apt_scheduled_at')


class DashboardService:

    @staticmethod
    def get_stats(clinic_id):
        # Dashboard status counts (cancelled / no-show) come from apt_status,
        # so overdue statuses are refreshed on read before counting.
        _reconcile_past_due(clinic_id)
        tz = get_clinic_timezone(clinic_id)
        now = datetime.now(tz)
        day_start, day_end = _clinic_day_bounds(now.date(), tz)

        appointments_today = Appointment.objects.filter(
            cln_id_id=clinic_id,
            apt_scheduled_at__gte=day_start,
            apt_scheduled_at__lt=day_end,
            apt_deleted_at__isnull=True,
        )

        pending_count = appointments_today.filter(
            apt_status=AppointmentStatus.PENDING,
            apt_scheduled_at__gte=now,
        ).count()
        confirmed_count = appointments_today.filter(
            apt_status=AppointmentStatus.CONFIRMED,
        ).count()
        checked_in_count = appointments_today.filter(
            apt_status=AppointmentStatus.CHECKED_IN,
        ).count()
        completed_count = appointments_today.filter(
            apt_status=AppointmentStatus.COMPLETED,
        ).count()
        cancelled_count = appointments_today.filter(
            apt_status=AppointmentStatus.CANCELLED,
        ).count()
        no_show_count = appointments_today.filter(
            apt_status=AppointmentStatus.NO_SHOW,
        ).count()

        needs_attention = Appointment.objects.filter(
            cln_id_id=clinic_id,
            apt_status__in=[
                AppointmentStatus.PENDING,
                AppointmentStatus.CONFIRMED,
            ],
            apt_scheduled_at__lt=now,
            apt_deleted_at__isnull=True,
        ).count()

        review_pending = Appointment.objects.filter(
            cln_id_id=clinic_id,
            apt_status=AppointmentStatus.REVIEW,
            apt_deleted_at__isnull=True,
        ).count()

        # Vet requests awaiting receptionist action: open requests on
        # appointments that still exist (a cancelled/completed/no-show row
        # can no longer be acted on). Soonest first so the panel's top rows
        # are the ones to handle next. The reason text is receptionist-only;
        # views_dashboard must not forward this key to clinic admins.
        vet_requests = []
        vet_request_rows = (
            Appointment.objects.filter(
                cln_id_id=clinic_id,
                apt_request_status=AppointmentRequestStatus.OPEN,
                apt_deleted_at__isnull=True,
            )
            .exclude(
                apt_status__in=[
                    AppointmentStatus.CANCELLED,
                    AppointmentStatus.COMPLETED,
                    AppointmentStatus.NO_SHOW,
                ],
            )
            .select_related('pet_id__own_id__usr_id', 'apt_requested_by__usr_id')
            .order_by('apt_scheduled_at')
        )
        for apt in vet_request_rows:
            reason = apt.apt_cancellation_request_reason
            if apt.apt_request_type == AppointmentRequestType.RESCHEDULE:
                reason = apt.apt_reschedule_request_reason
            owner_name = None
            if apt.pet_id and apt.pet_id.own_id and apt.pet_id.own_id.usr_id:
                u = apt.pet_id.own_id.usr_id
                owner_name = f'{u.usr_first_name} {u.usr_last_name}'
            vet_requests.append({
                'apt_id': str(apt.apt_id),
                'pet_name': apt.pet_id.pet_name,
                'owner_name': owner_name,
                'apt_scheduled_at': apt.apt_scheduled_at,
                'request_type': apt.apt_request_type,
                'reason': (reason or '')[:120],
                'requested_at': apt.apt_requested_at,
            })

        # The dashboard's "To confirm" card spans every future appointment,
        # not just today's, so it agrees with the appointments list the
        # receptionist compares it against. Past-due rows were just closed
        # above and surface through needs_attention instead.
        upcoming = {
            'pending': Appointment.objects.filter(
                cln_id_id=clinic_id,
                apt_status=AppointmentStatus.PENDING,
                apt_scheduled_at__gte=now,
                apt_deleted_at__isnull=True,
            ).count(),
            'confirmed': Appointment.objects.filter(
                cln_id_id=clinic_id,
                apt_status=AppointmentStatus.CONFIRMED,
                apt_scheduled_at__gte=now,
                apt_deleted_at__isnull=True,
            ).count(),
        }

        # Consultations completed in the last 7 days with no PAID receipt
        # linked. A clinic that charges no fee would flag every row, so the
        # panel stays empty until a fee is configured.
        from payments.models import Payment, PaymentStatus
        from payments.services import PaymentService

        unpaid_completions = []
        if PaymentService.get_fee(clinic_id) > 0:
            paid_appointment_ids = Payment.objects.filter(
                pay_status=PaymentStatus.PAID,
                apt_id__isnull=False,
            ).values_list('apt_id_id', flat=True)
            unpaid_completions = list(
                Appointment.objects.filter(
                    cln_id_id=clinic_id,
                    apt_status=AppointmentStatus.COMPLETED,
                    apt_deleted_at__isnull=True,
                    apt_scheduled_at__gte=now - timedelta(days=7),
                )
                .exclude(apt_id__in=paid_appointment_ids)
                .select_related(
                    'pet_id__own_id__usr_id', 'stf_id__usr_id', 'apt_created_by',
                )
                .order_by('-apt_scheduled_at')[:10]
            )

        from owners.models import OwnerProfile
        from pets.models import Pet

        patient_pets = filter_clinic_patients(
            Pet.objects.filter(
                pet_is_active=True, pet_deleted_at__isnull=True,
            ),
            clinic_id,
        )
        total_pets = patient_pets.count()
        total_owners = OwnerProfile.objects.filter(
            pets__in=patient_pets,
        ).distinct().count()

        recent_appointments = Appointment.objects.filter(
            cln_id_id=clinic_id,
            apt_deleted_at__isnull=True,
        ).select_related(
            'pet_id', 'stf_id__usr_id', 'apt_created_by',
        ).order_by('-apt_created_at')[:10]

        return {
            'today': {
                'pending': pending_count,
                'confirmed': confirmed_count,
                'checked_in': checked_in_count,
                'completed': completed_count,
                'cancelled': cancelled_count,
                'no_show': no_show_count,
                'total': appointments_today.count(),
            },
            'total_owners': total_owners,
            'total_pets': total_pets,
            'recent_appointments': recent_appointments,
            'needs_attention': needs_attention,
            'review_pending': review_pending,
            'upcoming': upcoming,
            'unpaid_completions': unpaid_completions,
            'vet_requests': vet_requests,
        }


class VetDashboardService:

    UPCOMING_STATUSES = (
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.CHECKED_IN,
        AppointmentStatus.IN_PROGRESS,
    )
    MONTH_TOTAL_STATUSES = (
        *UPCOMING_STATUSES,
        AppointmentStatus.COMPLETED,
    )
    UPCOMING_LIST_LIMIT = 10

    @staticmethod
    def _vet_appointments(stf_id):
        return Appointment.objects.filter(
            stf_id_id=stf_id,
            apt_deleted_at__isnull=True,
        )

    @staticmethod
    def get_stats(stf_id, ref_date):
        import calendar

        month_start = ref_date.replace(day=1)
        last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
        month_end = ref_date.replace(day=last_day)

        qs = VetDashboardService._vet_appointments(stf_id)

        today_qs = qs.filter(apt_scheduled_at__date=ref_date)
        today_confirmed = today_qs.filter(
            apt_status=AppointmentStatus.CONFIRMED,
        ).count()
        today_ongoing = today_qs.filter(
            apt_status__in=[
                AppointmentStatus.CHECKED_IN,
                AppointmentStatus.IN_PROGRESS,
            ],
        ).count()
        today_completed = today_qs.filter(
            apt_status=AppointmentStatus.COMPLETED,
        ).count()

        return {
            'consultations_this_month': qs.filter(
                apt_status__in=VetDashboardService.MONTH_TOTAL_STATUSES,
                apt_scheduled_at__date__gte=month_start,
                apt_scheduled_at__date__lte=month_end,
            ).count(),
            'pending': qs.filter(
                apt_status__in=VetDashboardService.UPCOMING_STATUSES,
                apt_scheduled_at__date__gte=month_start,
                apt_scheduled_at__date__lte=month_end,
            ).count(),
            'completed': qs.filter(
                apt_status=AppointmentStatus.COMPLETED,
                apt_scheduled_at__date__gte=month_start,
                apt_scheduled_at__date__lte=month_end,
            ).count(),
            'today_stats': {
                'total': today_confirmed + today_ongoing + today_completed,
                'confirmed': today_confirmed,
                'ongoing': today_ongoing,
                'completed': today_completed,
            },
        }

    @staticmethod
    def get_today_appointments(stf_id, ref_date):
        return list(
            VetDashboardService._vet_appointments(stf_id)
            .filter(
                apt_scheduled_at__date=ref_date,
                apt_status__in=VetDashboardService.MONTH_TOTAL_STATUSES,
            )
            .select_related(
                'pet_id', 'pet_id__brd_id', 'pet_id__own_id__usr_id',
                'stf_id__usr_id', 'apt_screening__dis_id',
            )
            .order_by('apt_scheduled_at')
        )

    @staticmethod
    def get_upcoming_appointments(stf_id, ref_date):
        return list(
            VetDashboardService._vet_appointments(stf_id)
            .filter(
                apt_scheduled_at__date__gte=ref_date,
                apt_status__in=VetDashboardService.UPCOMING_STATUSES,
            )
            .select_related(
                'pet_id', 'pet_id__brd_id', 'pet_id__own_id__usr_id',
                'stf_id__usr_id', 'apt_screening__dis_id',
            )
            .order_by('apt_scheduled_at')[:VetDashboardService.UPCOMING_LIST_LIMIT]
        )

    @staticmethod
    def list_appointments(stf_id, start_date=None, end_date=None):
        qs = VetDashboardService._vet_appointments(stf_id).exclude(
            apt_status__in=[
                AppointmentStatus.REVIEW,
                AppointmentStatus.CONFIRMATION,
            ],
        ).select_related(
            'pet_id', 'pet_id__brd_id', 'pet_id__own_id__usr_id',
            'stf_id__usr_id', 'apt_screening__dis_id',
        )
        if start_date is not None:
            qs = qs.filter(apt_scheduled_at__date__gte=start_date)
        if end_date is not None:
            qs = qs.filter(apt_scheduled_at__date__lte=end_date)
        return list(qs.order_by('-apt_scheduled_at'))

    @staticmethod
    def get_pet_consultation_history(pet_id, clinic_id):
        from consultations.models import Consultation
        from pets.models import Pet

        try:
            pet = Pet.objects.select_related('brd_id').get(
                pet_id=pet_id,
                pet_is_active=True,
                pet_deleted_at__isnull=True,
            )
        except Pet.DoesNotExist:
            return None

        if not pet.appointments.filter(
            cln_id_id=clinic_id,
            apt_deleted_at__isnull=True,
        ).exists():
            return None

        consultations = Consultation.objects.filter(
            apt_id__pet_id=pet,
            apt_id__cln_id_id=clinic_id,
            apt_id__apt_status=AppointmentStatus.COMPLETED,
            apt_id__apt_deleted_at__isnull=True,
        ).select_related(
            'stf_id__usr_id', 'apt_id__pet_id',
        ).order_by('-con_created_at')

        return {'pet': pet, 'consultations': list(consultations)}

    @staticmethod
    @transaction.atomic
    def start_consultation(apt_id, stf_id, user_id):
        try:
            appointment = Appointment.objects.select_for_update().get(
                apt_id=apt_id,
                apt_deleted_at__isnull=True,
            )
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        if appointment.stf_id_id != stf_id:
            raise PermissionError(
                'This appointment is not assigned to you.',
            )

        if appointment.apt_status == AppointmentStatus.IN_PROGRESS:
            return appointment

        if appointment.apt_status != AppointmentStatus.CHECKED_IN:
            raise InvalidTransitionError(
                f'Cannot start consultation from status {appointment.apt_status}.',
            )

        old_status = appointment.apt_status
        appointment.apt_status = AppointmentStatus.IN_PROGRESS
        appointment.save(update_fields=['apt_status', 'apt_updated_at'])

        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description='Consultation started',
            old_values={'apt_status': old_status},
            new_values={'apt_status': AppointmentStatus.IN_PROGRESS},
        )

        return appointment

    # Reschedule/cancel are requests a veterinarian submits; the clinic decides
    # whether to act on them. Only confirmed appointments may be requested.
    REQUESTABLE_STATUSES = (AppointmentStatus.CONFIRMED,)

    @staticmethod
    def _get_requestable_appointment(apt_id, stf_id, action):
        try:
            appointment = Appointment.objects.get(
                apt_id=apt_id,
                apt_deleted_at__isnull=True,
            )
        except Appointment.DoesNotExist:
            raise ValueError('Appointment not found.')

        if appointment.stf_id_id != stf_id:
            raise PermissionError(
                'This appointment is not assigned to you.',
            )

        if appointment.apt_status not in VetDashboardService.REQUESTABLE_STATUSES:
            raise InvalidTransitionError(
                f'A {action} can only be requested for a confirmed appointment.',
            )

        return appointment

    @staticmethod
    @transaction.atomic
    def request_reschedule(apt_id, stf_id, user_id, reason):
        reason = (reason or '').strip()
        if not reason:
            raise InvalidRequestError('A reason is required.')

        appointment = VetDashboardService._get_requestable_appointment(
            apt_id, stf_id, 'reschedule',
        )
        _assert_no_open_request(appointment)

        appointment.apt_reschedule_request_reason = reason
        appointment.apt_request_type = AppointmentRequestType.RESCHEDULE
        appointment.apt_request_status = AppointmentRequestStatus.OPEN
        appointment.apt_requested_by_id = stf_id
        appointment.apt_requested_at = timezone.now()
        appointment.apt_resolved_by = None
        appointment.apt_resolved_at = None
        appointment.apt_decline_note = None
        appointment.save(
            update_fields=[
                'apt_reschedule_request_reason',
                'apt_request_type',
                'apt_request_status',
                'apt_requested_by',
                'apt_requested_at',
                'apt_resolved_by',
                'apt_resolved_at',
                'apt_decline_note',
                'apt_updated_at',
            ],
        )

        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description='Reschedule requested',
            new_values={
                'apt_reschedule_request_reason': reason,
                'apt_request_type': AppointmentRequestType.RESCHEDULE,
                'apt_request_status': AppointmentRequestStatus.OPEN,
            },
        )

        _notify_request_submitted(appointment, verb='Reschedule')

        return appointment

    @staticmethod
    @transaction.atomic
    def request_cancellation(apt_id, stf_id, user_id, reason):
        reason = (reason or '').strip()
        if not reason:
            raise InvalidRequestError('A reason is required.')

        appointment = VetDashboardService._get_requestable_appointment(
            apt_id, stf_id, 'cancellation',
        )
        _assert_no_open_request(appointment)

        appointment.apt_cancellation_request_reason = reason
        appointment.apt_request_type = AppointmentRequestType.CANCEL
        appointment.apt_request_status = AppointmentRequestStatus.OPEN
        appointment.apt_requested_by_id = stf_id
        appointment.apt_requested_at = timezone.now()
        appointment.apt_resolved_by = None
        appointment.apt_resolved_at = None
        appointment.apt_decline_note = None
        appointment.save(
            update_fields=[
                'apt_cancellation_request_reason',
                'apt_request_type',
                'apt_request_status',
                'apt_requested_by',
                'apt_requested_at',
                'apt_resolved_by',
                'apt_resolved_at',
                'apt_decline_note',
                'apt_updated_at',
            ],
        )

        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='appointments',
            table_name='APPOINTMENT',
            record_id=str(appointment.apt_id),
            description='Cancellation requested',
            new_values={
                'apt_cancellation_request_reason': reason,
                'apt_request_type': AppointmentRequestType.CANCEL,
                'apt_request_status': AppointmentRequestStatus.OPEN,
            },
        )

        _notify_request_submitted(appointment, verb='Cancellation')

        return appointment


class OwnerService:

    @staticmethod
    def list_owners(clinic_id=None, search=None, page=1, page_size=20):
        from owners.models import OwnerProfile
        from pets.models import Pet

        if clinic_id is not None:
            # Clinic-scoped directory: only owners whose pets are clinic
            # patients (same rule as the Patients tab).
            qs = OwnerProfile.objects.filter(
                pets__in=filter_clinic_patients(Pet.objects.all(), clinic_id),
            ).distinct().select_related('usr_id')
        else:
            qs = OwnerProfile.objects.filter(
                pets__isnull=False,
            ).distinct().select_related('usr_id')

        if search:
            from django.db import models as db_models
            qs = qs.filter(
                db_models.Q(usr_id__usr_first_name__icontains=search)
                | db_models.Q(usr_id__usr_last_name__icontains=search)
                | db_models.Q(usr_id__usr_email__icontains=search)
                | db_models.Q(usr_id__usr_phone__icontains=search)
            )

        total = qs.count()
        start = (page - 1) * page_size
        results = qs[start:start + page_size]

        return {
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size,
            'results': results,
        }

    @staticmethod
    def get_owner_detail(owner_id):
        from owners.models import OwnerProfile
        try:
            return OwnerProfile.objects.select_related('usr_id').get(own_id=owner_id)
        except OwnerProfile.DoesNotExist:
            return None


class ReceptionistPetService:

    @staticmethod
    def _pets_in_clinic(qs, clinic_id):
        return filter_clinic_patients(qs, clinic_id)

    @staticmethod
    def _pet_in_clinic(pet, clinic_id):
        return pet.appointments.filter(
            cln_id_id=clinic_id,
            apt_deleted_at__isnull=True,
        ).exists()

    @staticmethod
    def list_pets(clinic_id, search=None, owner_id=None, page=1, page_size=20, scope=None):
        from pets.models import Pet

        qs = Pet.objects.filter(
            pet_is_active=True, pet_deleted_at__isnull=True,
        ).select_related('own_id__usr_id', 'brd_id')

        if scope == 'owner' and owner_id:
            qs = qs.filter(own_id_id=owner_id)
        else:
            qs = ReceptionistPetService._pets_in_clinic(qs, clinic_id)
            if owner_id:
                qs = qs.filter(own_id_id=owner_id)
        if search:
            from django.db import models as db_models
            qs = qs.filter(
                db_models.Q(pet_name__icontains=search)
                | db_models.Q(own_id__usr_id__usr_first_name__icontains=search)
                | db_models.Q(own_id__usr_id__usr_last_name__icontains=search)
            )

        now = timezone.now()
        qs = qs.annotate(
            last_visit_at=last_visit_annotation(clinic_id, now),
            next_appointment_at=upcoming_appointment_annotation(clinic_id, now),
        )

        total = qs.count()
        start = (page - 1) * page_size
        results = qs[start:start + page_size]

        return {
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size,
            'results': results,
        }

    @staticmethod
    def get_pet_detail(pet_id, clinic_id):
        from pets.models import Pet
        try:
            pet = Pet.objects.select_related(
                'own_id__usr_id', 'brd_id',
            ).get(pet_id=pet_id)
        except Pet.DoesNotExist:
            return None
        if not ReceptionistPetService._pet_in_clinic(pet, clinic_id):
            return None
        return pet

    @staticmethod
    def get_pet_history(pet_id, clinic_id):
        from pets.models import Pet
        from vaccinations.models import VaccinationRecord
        from appointments.models import Appointment

        try:
            pet = Pet.objects.get(pet_id=pet_id)
        except Pet.DoesNotExist:
            return None
        if not ReceptionistPetService._pet_in_clinic(pet, clinic_id):
            return None

        vaccinations = VaccinationRecord.objects.filter(
            pet_id=pet,
        ).select_related(
            'stf_id__usr_id', 'con_id', 'pet_id__own_id',
        ).order_by('-vac_date_given', '-vac_created_at')

        appointments = Appointment.objects.filter(
            pet_id=pet,
            cln_id_id=clinic_id,
            apt_deleted_at__isnull=True,
        ).select_related(
            'stf_id__usr_id', 'pet_id',
        ).order_by('-apt_scheduled_at')

        return {
            'vaccinations': vaccinations,
            'appointments': appointments,
        }

    @staticmethod
    def create_pet(validated_data, user_id):
        from pets.models import Pet
        from audit_log.models import AuditAction

        pet = Pet.objects.create(**validated_data)

        _audit(
            user_id=str(user_id),
            action=AuditAction.CREATE,
            module='pets',
            table_name='PET',
            record_id=str(pet.pet_id),
            description=f'Pet {pet.pet_name} registered',
            new_values={'pet_name': pet.pet_name, 'own_id': str(pet.own_id_id)},
        )

        return pet

    @staticmethod
    def update_pet(pet_id, validated_data, user_id, clinic_id):
        from pets.models import Pet

        try:
            pet = Pet.objects.get(pet_id=pet_id)
        except Pet.DoesNotExist:
            return None

        if not ReceptionistPetService._pet_in_clinic(pet, clinic_id):
            return None

        old_values = {}
        for field in validated_data:
            old_values[field] = str(getattr(pet, field))

        for field, value in validated_data.items():
            setattr(pet, field, value)
        pet.save()

        _audit(
            user_id=str(user_id),
            action=AuditAction.UPDATE,
            module='pets',
            table_name='PET',
            record_id=str(pet.pet_id),
            description=f'Pet {pet.pet_name} updated',
            old_values=old_values,
            new_values={k: str(v) for k, v in validated_data.items()},
        )

        return pet

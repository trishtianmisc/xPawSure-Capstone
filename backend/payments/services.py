import logging
import secrets
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist
from django.db import transaction
from django.db.models import DecimalField, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from appointments.models import SlotStatus
from appointments.services import get_clinic_timezone
from audit_log.models import AuditAction
from audit_log.services import AuditService
from clinics.models import ClinicSettings
from payments.models import (
    Payment,
    PaymentEvent,
    PaymentEventType,
    PaymentKind,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
)
from payments.providers import (
    PaymentProviderError,
    PaymentProviderMisconfigured,
    get_provider,
)
from payments.providers.mock import MockProvider

logger = logging.getLogger(__name__)


class PaymentError(Exception):
    """Business rule violation carrying the public error contract.

    Views translate it to ``{"detail", "code", "amount"?, "currency"?}`` so web
    and mobile clients can branch on ``code`` instead of matching prose.
    """

    def __init__(self, detail, *, code='PAYMENT_ERROR', status_code=400, amount=None):
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.status_code = status_code
        self.amount = amount
        self.currency = settings.PAYMENT_CURRENCY

    def as_dict(self) -> dict:
        payload = {'detail': self.detail, 'code': self.code}
        if self.amount is not None:
            payload['amount'] = float(self.amount)
            payload['currency'] = self.currency
        return payload


class PaymentService:

    # Owners pay a 50% down payment online; the balance is collected at the
    # clinic when the receptionist checks the patient in.
    DOWN_PAYMENT_RATE = Decimal('0.50')

    # Cash is only recorded by clinic staff at the counter; owners pay online.
    STAFF_METHODS = (PaymentMethod.GCASH, PaymentMethod.CARD, PaymentMethod.CASH)
    OWNER_METHODS = (PaymentMethod.GCASH, PaymentMethod.CARD)

    # Gateway webhook event types we act on, mapped to the state they cause.
    # PayMongo uses checkout_session.*; Xendit uses payment_session.*.
    PROVIDER_EVENTS = {
        'checkout_session.payment.paid': PaymentStatus.PAID,
        'checkout_session.payment.failed': PaymentStatus.FAILED,
        'checkout_session.expired': PaymentStatus.EXPIRED,
        'payment_session.completed': PaymentStatus.PAID,
        'payment_session.expired': PaymentStatus.EXPIRED,
    }

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    @staticmethod
    def get_fee(clinic_id) -> Decimal:
        """Consultation fee for a clinic; 0 means no payment is required."""
        settings_obj = ClinicSettings.objects.filter(cln_id=clinic_id).first()
        if settings_obj is None:
            return Decimal('0.00')
        return settings_obj.cls_consultation_fee or Decimal('0.00')

    @classmethod
    def down_payment_amount(cls, fee) -> Decimal:
        """50% of the fee, rounded to centavos (₱500 → ₱250)."""
        return (
            (Decimal(fee or 0) * cls.DOWN_PAYMENT_RATE)
            .quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        )

    @classmethod
    def split_fee(cls, fee):
        """Return ``(fee_total, down_payment, balance_due)`` for a fee."""
        total = Decimal(fee or 0).quantize(Decimal('0.01'))
        down = cls.down_payment_amount(total)
        return total, down, total - down

    @classmethod
    def balance_summary(cls, appointment) -> dict:
        """Payment position for an appointment, shared by check-in and reads.

        The linked payment is either a FULL counter payment or the owner's
        DOWN_PAYMENT. The remaining balance is recorded separately as a
        BALANCE payment (kept in metadata because APT_ID is one-to-one).
        """
        fee = cls.get_fee(appointment.cln_id_id)
        try:
            base = appointment.payment
        except ObjectDoesNotExist:
            base = None
        balance_payment = (
            Payment.objects
            .filter(
                pay_kind=PaymentKind.BALANCE,
                pay_metadata__appointment_id=str(appointment.apt_id),
            )
            .order_by('-pay_created_at')
            .first()
        )
        balance_paid = (
            balance_payment is not None
            and balance_payment.pay_status == PaymentStatus.PAID
        )

        base_paid = base is not None and base.pay_status == PaymentStatus.PAID
        if not base_paid:
            down = Decimal('0.00')
            balance = fee
        elif base.pay_kind == PaymentKind.FULL:
            down = base.pay_amount
            balance = Decimal('0.00')
        else:
            down = base.pay_amount
            balance = max(fee - down, Decimal('0.00'))

        return {
            'fee_total': fee,
            'down_payment': down,
            'balance_due': Decimal('0.00') if balance_paid else balance,
            'balance_paid': balance_paid,
        }

    @staticmethod
    def list_payments(
        *,
        clinic_id=None,
        owner_id=None,
        pay_status=None,
        method=None,
        reference=None,
        appointment_id=None,
        date_from=None,
        date_to=None,
        paid_from=None,
        paid_to=None,
        exact_reference_escape=False,
        page=1,
        page_size=20,
    ) -> dict:
        """One list shape for both scopes: a clinic's payments (staff) or a
        single owner's own receipts (owner app).

        ``paid_from``/``paid_to`` bound PAY_PAID_AT to clinic-local calendar
        days - the exact window the revenue report uses - so a list filtered
        to a range reconciles with the revenue KPI for that same range.
        ``date_from``/``date_to`` remain the original creation-date filter.

        ``exact_reference_escape`` (receptionist requests only) lets an exact
        receipt number pull its payment in from outside the forced window -
        one row, for an owner asking about an older visit. The escape only
        ever widens the LIST; the summary aggregates the windowed queryset,
        so finding an older receipt never moves the totals.
        """
        qs = Payment.objects.all().select_related('own_id__usr_id', 'apt_id')
        if clinic_id:
            qs = qs.filter(cln_id_id=clinic_id)
        if owner_id:
            qs = qs.filter(own_id_id=owner_id)

        if pay_status:
            qs = qs.filter(pay_status=pay_status)
        if method:
            qs = qs.filter(pay_method=method)
        if appointment_id:
            # Follow-up checkouts are intentionally not linked to the
            # appointment until they are paid, so a failed or expired attempt
            # can be retried. The intent is stored in metadata; the final
            # PAID record is linked through APT_ID.
            qs = qs.filter(
                Q(apt_id_id=appointment_id)
                | Q(pay_metadata__appointment_id=str(appointment_id)),
            )
        if date_from:
            qs = qs.filter(pay_created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(pay_created_at__date__lte=date_to)
        if paid_from or paid_to:
            # Clinic-local [start, end_exclusive) bounds, same rule as the
            # revenue report's day_bounds(). Unpaid rows (pay_paid_at NULL)
            # fall outside any paid window on purpose.
            tz = get_clinic_timezone(clinic_id)
            if paid_from:
                paid_start = timezone.make_aware(
                    datetime.combine(paid_from, time.min), tz,
                )
                qs = qs.filter(pay_paid_at__gte=paid_start)
            if paid_to:
                paid_end_exclusive = timezone.make_aware(
                    datetime.combine(paid_to + timedelta(days=1), time.min), tz,
                )
                qs = qs.filter(pay_paid_at__lt=paid_end_exclusive)

        # The summary always describes the fully windowed, status/method
        # filtered queryset. The list narrows further (search, receipt
        # escape) but never feeds the totals, so a lookup can never move
        # them.
        summary_qs = qs
        rows_qs = qs
        if reference:
            # Receipt number, owner name, or pet name - the three things a
            # human has in hand when looking for a payment.
            text_q = (
                Q(pay_reference__icontains=reference)
                | Q(own_id__usr_id__usr_first_name__icontains=reference)
                | Q(own_id__usr_id__usr_last_name__icontains=reference)
                | Q(pay_metadata__pet_name__icontains=reference)
            )
            if exact_reference_escape:
                # Receptionist receipt lookup: the search narrows only the
                # list, and an exact receipt number may pull its payment in
                # from outside the forced today window - an owner asking
                # about an older visit. pay_reference is unique, so that
                # branch adds at most one row; scope, status and method still
                # apply, only the paid window is lifted for it. Owner/pet
                # name searches stay inside the window.
                escape = Payment.objects.all().select_related(
                    'own_id__usr_id', 'apt_id',
                )
                if clinic_id:
                    escape = escape.filter(cln_id_id=clinic_id)
                if owner_id:
                    escape = escape.filter(own_id_id=owner_id)
                if pay_status:
                    escape = escape.filter(pay_status=pay_status)
                if method:
                    escape = escape.filter(pay_method=method)
                rows_qs = (
                    qs.filter(text_q)
                    | escape.filter(pay_reference__iexact=reference)
                )
            else:
                qs = qs.filter(text_q)
                summary_qs = rows_qs = qs

        # One conditional aggregate over the summary queryset, so the totals
        # cover every matching row (not just this page) and obey every filter
        # - including the clinic-local PAY_PAID_AT window that Reports
        # revenue uses, which is what makes the two figures reconcile.
        summary_total = summary_qs.count()
        total = summary_total if rows_qs is summary_qs else rows_qs.count()
        summary = summary_qs.aggregate(
            paid_total=Coalesce(
                Sum('pay_amount', filter=Q(pay_status=PaymentStatus.PAID)),
                Decimal('0'),
                output_field=DecimalField(),
            ),
            pending_total=Coalesce(
                Sum('pay_amount', filter=Q(pay_status=PaymentStatus.PENDING)),
                Decimal('0'),
                output_field=DecimalField(),
            ),
            refunded_total=Coalesce(
                Sum('pay_amount', filter=Q(pay_status=PaymentStatus.REFUNDED)),
                Decimal('0'),
                output_field=DecimalField(),
            ),
        )
        start = (page - 1) * page_size
        results = list(rows_qs[start:start + page_size])

        return {
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size if page_size else 0,
            'results': results,
            # Fixed two-decimal strings: no float ever touches an amount,
            # matching ReportService.get_revenue. payment_count counts the
            # windowed rows (summary_total), so the escaped receipt shows up
            # in the list and its total, never in the summary figures.
            'summary': {
                'paid_total': f"{summary['paid_total']:.2f}",
                'pending_total': f"{summary['pending_total']:.2f}",
                'refunded_total': f"{summary['refunded_total']:.2f}",
                'payment_count': summary_total,
            },
        }

    # ------------------------------------------------------------------
    # Checkout
    # ------------------------------------------------------------------
    @classmethod
    def create_checkout(
        cls,
        *,
        clinic,
        owner,
        pet,
        slot,
        apt_type,
        method,
        is_owner=False,
        reason='',
        screening=None,
        actor_user_id=None,
        ip_address=None,
    ) -> Payment:
        """Create (and charge, for cash) the payment that gates a booking."""
        fee_total, down_payment, balance_due = cls.split_fee(
            cls.get_fee(clinic.cln_id),
        )
        if fee_total <= 0:
            raise PaymentError(
                'This clinic does not require payment before booking.',
                code='PAYMENT_NOT_REQUIRED',
            )

        amount = down_payment if is_owner else fee_total
        kind = PaymentKind.DOWN_PAYMENT if is_owner else PaymentKind.FULL

        allowed = cls.OWNER_METHODS if is_owner else cls.STAFF_METHODS
        if method not in allowed:
            raise PaymentError(
                'This payment method is not available for your account.',
                code='METHOD_NOT_ALLOWED',
            )

        if slot.cln_id_id != clinic.cln_id or slot.vsl_status != SlotStatus.AVAILABLE:
            raise PaymentError(
                'This slot is no longer available.',
                code='SLOT_UNAVAILABLE',
                status_code=409,
            )

        if not pet.pet_is_active:
            raise PaymentError(
                'Pet not found or inactive.',
                code='PET_NOT_FOUND',
                status_code=404,
            )

        if is_owner:
            if pet.own_id_id != owner.own_id:
                raise PaymentError('Pet not found.', code='PET_NOT_FOUND', status_code=404)

            clinic_settings = ClinicSettings.objects.filter(cln_id=clinic).first()
            if clinic_settings and not clinic_settings.cls_allow_owner_booking:
                raise PaymentError(
                    'This clinic does not accept online bookings.',
                    code='BOOKING_NOT_ALLOWED',
                    status_code=403,
                )
            if screening is None:
                # Mirrors the owner booking rule: paying must not be possible
                # for a booking that would then be rejected.
                raise PaymentError(
                    'A skin scan result is required for this pet before booking.',
                    code='SCREENING_REQUIRED',
                    status_code=403,
                )

        is_cash = method == PaymentMethod.CASH
        # Resolve the adapter first so a misconfigured gateway fails before a
        # payment row exists. An unset key is a deployment problem, not a
        # client error, so it carries a 503 instead of surfacing as a 500.
        provider = None
        if not is_cash:
            provider = cls._resolve_provider()

        payment = Payment.objects.create(
            pay_reference=cls._new_reference(),
            cln_id=clinic,
            own_id=owner,
            pay_amount=amount,
            pay_kind=kind,
            pay_currency=settings.PAYMENT_CURRENCY,
            pay_method=method,
            pay_status=PaymentStatus.PAID if is_cash else PaymentStatus.PENDING,
            pay_provider=PaymentProvider.CASH if is_cash else provider.name,
            pay_paid_at=timezone.now() if is_cash else None,
            pay_expires_at=(
                None if is_cash
                else timezone.now() + timedelta(minutes=settings.PAYMENT_CHECKOUT_TTL_MINUTES)
            ),
            pay_metadata={
                'pet_id': str(pet.pet_id),
                'pet_name': pet.pet_name,
                'slot_id': str(slot.vsl_id),
                'slot_date': str(slot.vsl_date),
                'slot_time': slot.vsl_start_time.isoformat(),
                'apt_type': apt_type,
                'reason': reason[:500],
                'booking_channel': 'owner' if is_owner else 'reception',
                'fee_total': str(fee_total),
                'down_payment': str(amount),
                'balance_due': str(balance_due if is_owner else Decimal('0.00')),
            },
        )

        if not is_cash:
            cls._create_provider_session(payment, provider)

        cls._record_event(
            payment, PaymentEventType.CREATED,
            {'method': method, 'amount': str(amount), 'provider': payment.pay_provider},
        )
        if is_cash and cls._record_event(
            payment, PaymentEventType.PAID, {'channel': 'counter'},
        ):
            cls._notify_owner(payment, PaymentEventType.PAID)

        cls._audit(
            action=AuditAction.PAYMENT_CREATED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Payment {payment.pay_reference} created for '
                f'{amount} {settings.PAYMENT_CURRENCY} ({method})'
            ),
            new_values={
                'pay_reference': payment.pay_reference,
                'pay_amount': str(amount),
                'pay_method': method,
                'pay_status': payment.pay_status,
            },
            ip_address=ip_address,
        )
        if is_cash:
            cls._audit(
                action=AuditAction.PAYMENT_COMPLETED,
                payment=payment,
                user_id=actor_user_id,
                description=f'Cash payment {payment.pay_reference} recorded at the counter',
                new_values={'pay_status': payment.pay_status},
                ip_address=ip_address,
            )

        return payment

    @classmethod
    @transaction.atomic
    def create_follow_up_checkout(
        cls,
        *,
        appointment,
        owner,
        method,
        actor_user_id=None,
        ip_address=None,
    ) -> Payment:
        """Create the owner checkout for a scheduled follow-up.

        The payment is not linked to the appointment until it is PAID. The
        appointment id is stored in metadata so a failed or expired attempt can
        be retried without violating the one-to-one APT_ID column.
        """
        from appointments.models import (
            Appointment,
            AppointmentStatus,
            AppointmentType,
        )

        appointment = (
            Appointment.objects
            .select_for_update()
            .select_related('pet_id', 'cln_id')
            .filter(
                apt_id=appointment.apt_id,
                apt_deleted_at__isnull=True,
            )
            .first()
        )
        if appointment is None:
            raise PaymentError(
                'Appointment not found.',
                code='APPOINTMENT_NOT_FOUND',
                status_code=404,
            )

        if appointment.apt_type != AppointmentType.FOLLOW_UP:
            raise PaymentError(
                'Only follow-up appointments can be paid this way.',
                code='NOT_A_FOLLOW_UP',
                status_code=409,
            )
        if appointment.apt_status != AppointmentStatus.CONFIRMATION:
            raise PaymentError(
                'This appointment is not awaiting payment.',
                code='NOT_AWAITING_PAYMENT',
                status_code=409,
            )
        if appointment.apt_scheduled_at <= timezone.now():
            raise PaymentError(
                'This appointment has already passed.',
                code='APPOINTMENT_EXPIRED',
                status_code=409,
            )
        if appointment.pet_id.own_id_id != owner.own_id:
            raise PaymentError(
                'Appointment not found.',
                code='APPOINTMENT_NOT_FOUND',
                status_code=404,
            )
        if not appointment.pet_id.pet_is_active:
            raise PaymentError(
                'Pet not found or inactive.',
                code='PET_NOT_FOUND',
                status_code=404,
            )
        if method not in cls.OWNER_METHODS:
            raise PaymentError(
                'This payment method is not available for your account.',
                code='METHOD_NOT_ALLOWED',
                status_code=403,
            )

        fee_total, down_payment, balance_due = cls.split_fee(
            cls.get_fee(appointment.cln_id_id),
        )
        if fee_total <= 0:
            raise PaymentError(
                'This clinic does not require payment for this follow-up.',
                code='PAYMENT_NOT_REQUIRED',
                status_code=409,
            )

        existing = (
            Payment.objects
            .select_for_update()
            .filter(own_id=owner, cln_id_id=appointment.cln_id_id)
            .filter(
                Q(apt_id_id=appointment.apt_id)
                | Q(pay_metadata__appointment_id=str(appointment.apt_id)),
            )
            .order_by('-pay_created_at')
            .first()
        )
        if existing is not None:
            cls._expire_if_due(existing)
            if existing.pay_status == PaymentStatus.PAID:
                raise PaymentError(
                    'This appointment is already paid.',
                    code='ALREADY_PAID',
                    status_code=409,
                )
            if existing.pay_status == PaymentStatus.PENDING:
                if existing.pay_checkout_url:
                    return existing

                # The row exists but its checkout session does not (for
                # example, a previous provider error): reuse it rather than
                # leaving an unusable pending payment behind.
                provider = cls._resolve_provider()
                existing.pay_method = method
                existing.pay_provider = provider.name
                existing.pay_amount = down_payment
                existing.pay_kind = PaymentKind.DOWN_PAYMENT
                existing.pay_metadata = {
                    **(existing.pay_metadata or {}),
                    'fee_total': str(fee_total),
                    'down_payment': str(down_payment),
                    'balance_due': str(balance_due),
                }
                existing.pay_expires_at = (
                    timezone.now()
                    + timedelta(minutes=settings.PAYMENT_CHECKOUT_TTL_MINUTES)
                )
                existing.save(update_fields=[
                    'pay_method', 'pay_provider', 'pay_amount', 'pay_kind',
                    'pay_metadata', 'pay_expires_at', 'pay_updated_at',
                ])
                cls._create_provider_session(existing, provider)
                return existing

        provider = cls._resolve_provider()
        payment = Payment.objects.create(
            pay_reference=cls._new_reference(),
            cln_id=appointment.cln_id,
            own_id=owner,
            pay_amount=down_payment,
            pay_kind=PaymentKind.DOWN_PAYMENT,
            pay_currency=settings.PAYMENT_CURRENCY,
            pay_method=method,
            pay_status=PaymentStatus.PENDING,
            pay_provider=provider.name,
            pay_expires_at=(
                timezone.now()
                + timedelta(minutes=settings.PAYMENT_CHECKOUT_TTL_MINUTES)
            ),
            pay_metadata={
                'appointment_id': str(appointment.apt_id),
                'pet_id': str(appointment.pet_id_id),
                'pet_name': appointment.pet_id.pet_name,
                'apt_type': appointment.apt_type,
                'scheduled_at': appointment.apt_scheduled_at.isoformat(),
                'booking_channel': 'owner_follow_up',
                'fee_total': str(fee_total),
                'down_payment': str(down_payment),
                'balance_due': str(balance_due),
            },
        )

        cls._create_provider_session(payment, provider)
        cls._record_event(
            payment,
            PaymentEventType.CREATED,
            {
                'method': method,
                'amount': str(down_payment),
                'provider': payment.pay_provider,
                'appointment_id': str(appointment.apt_id),
            },
        )
        cls._audit(
            action=AuditAction.PAYMENT_CREATED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Follow-up payment {payment.pay_reference} created for '
                f'{down_payment} {settings.PAYMENT_CURRENCY} ({method})'
            ),
            new_values={
                'pay_reference': payment.pay_reference,
                'pay_amount': str(down_payment),
                'pay_method': method,
                'pay_status': payment.pay_status,
                'appointment_id': str(appointment.apt_id),
            },
            ip_address=ip_address,
        )
        return payment

    @classmethod
    @transaction.atomic
    def create_balance_checkout(
        cls, *, appointment, owner, method, actor_user_id=None, ip_address=None,
    ) -> Payment:
        """Create or resume an owner's online checkout for the visit balance."""
        from appointments.models import Appointment, AppointmentStatus
        from appointments.services import NO_SHOW_GRACE_MINUTES

        appointment = (
            Appointment.objects
            .select_for_update()
            .select_related('pet_id', 'cln_id')
            .filter(apt_id=appointment.apt_id, apt_deleted_at__isnull=True)
            .first()
        )
        if appointment is None or appointment.pet_id.own_id_id != owner.own_id:
            raise PaymentError(
                'Appointment not found.',
                code='APPOINTMENT_NOT_FOUND',
                status_code=404,
            )
        if appointment.apt_status not in (
            AppointmentStatus.PENDING,
            AppointmentStatus.CONFIRMED,
        ):
            raise PaymentError(
                'The balance can only be paid for a scheduled appointment.',
                code='APPOINTMENT_NOT_PAYABLE',
                status_code=409,
            )
        if timezone.now() > appointment.apt_scheduled_at + timedelta(
            minutes=NO_SHOW_GRACE_MINUTES,
        ):
            raise PaymentError(
                'The appointment balance payment window has passed.',
                code='BALANCE_PAYMENT_WINDOW_CLOSED',
                status_code=409,
            )
        if method not in cls.OWNER_METHODS:
            raise PaymentError(
                'method must be GCASH or CARD.',
                code='METHOD_NOT_ALLOWED',
                status_code=400,
            )

        summary = cls.balance_summary(appointment)
        if summary['fee_total'] <= 0 or summary['balance_due'] <= 0:
            raise PaymentError(
                'There is no remaining balance to pay.',
                code='BALANCE_NOT_DUE',
                status_code=409,
            )
        base_payment = Payment.objects.filter(
            apt_id_id=appointment.apt_id,
            pay_status=PaymentStatus.PAID,
        ).first()
        if base_payment is None or base_payment.pay_kind != PaymentKind.DOWN_PAYMENT:
            raise PaymentError(
                'A paid down payment is required before paying the balance.',
                code='DOWN_PAYMENT_REQUIRED',
                status_code=409,
            )

        existing = (
            Payment.objects.select_for_update()
            .filter(
                own_id=owner,
                cln_id_id=appointment.cln_id_id,
                pay_kind=PaymentKind.BALANCE,
                pay_metadata__appointment_id=str(appointment.apt_id),
            )
            .order_by('-pay_created_at')
            .first()
        )
        if existing is not None:
            cls._expire_if_due(existing)
            if existing.pay_status == PaymentStatus.PAID:
                raise PaymentError(
                    'The remaining balance is already paid.',
                    code='BALANCE_ALREADY_PAID',
                    status_code=409,
                )
            if existing.pay_status == PaymentStatus.PENDING:
                if existing.pay_checkout_url:
                    return existing
                provider = cls._resolve_provider()
                existing.pay_method = method
                existing.pay_provider = provider.name
                existing.pay_amount = summary['balance_due']
                existing.pay_expires_at = (
                    timezone.now()
                    + timedelta(minutes=settings.PAYMENT_CHECKOUT_TTL_MINUTES)
                )
                existing.pay_metadata = {
                    **(existing.pay_metadata or {}),
                    'fee_total': str(summary['fee_total']),
                    'down_payment': str(summary['down_payment']),
                    'balance_due': str(summary['balance_due']),
                }
                existing.save(update_fields=[
                    'pay_method', 'pay_provider', 'pay_amount', 'pay_expires_at',
                    'pay_metadata', 'pay_updated_at',
                ])
                cls._create_provider_session(existing, provider)
                return existing

        provider = cls._resolve_provider()
        payment = Payment.objects.create(
            pay_reference=cls._new_reference(),
            cln_id=appointment.cln_id,
            own_id=owner,
            pay_amount=summary['balance_due'],
            pay_kind=PaymentKind.BALANCE,
            pay_currency=settings.PAYMENT_CURRENCY,
            pay_method=method,
            pay_status=PaymentStatus.PENDING,
            pay_provider=provider.name,
            pay_expires_at=(
                timezone.now()
                + timedelta(minutes=settings.PAYMENT_CHECKOUT_TTL_MINUTES)
            ),
            pay_metadata={
                'appointment_id': str(appointment.apt_id),
                'pet_id': str(appointment.pet_id_id),
                'pet_name': appointment.pet_id.pet_name,
                'apt_type': appointment.apt_type,
                'scheduled_at': appointment.apt_scheduled_at.isoformat(),
                'booking_channel': 'owner_balance',
                'fee_total': str(summary['fee_total']),
                'down_payment': str(summary['down_payment']),
                'balance_due': str(summary['balance_due']),
            },
        )
        cls._create_provider_session(payment, provider)
        cls._record_event(
            payment,
            PaymentEventType.CREATED,
            {
                'method': method,
                'amount': str(payment.pay_amount),
                'provider': payment.pay_provider,
                'appointment_id': str(appointment.apt_id),
                'kind': PaymentKind.BALANCE,
            },
        )
        cls._audit(
            action=AuditAction.PAYMENT_CREATED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Online balance checkout {payment.pay_reference} created for '
                f'{payment.pay_amount} {settings.PAYMENT_CURRENCY} ({method})'
            ),
            new_values={
                'pay_reference': payment.pay_reference,
                'pay_amount': str(payment.pay_amount),
                'pay_method': method,
                'pay_status': payment.pay_status,
                'appointment_id': str(appointment.apt_id),
                'pay_kind': PaymentKind.BALANCE,
            },
            ip_address=ip_address,
        )
        return payment

    # ------------------------------------------------------------------
    # Booking gate
    # ------------------------------------------------------------------
    @classmethod
    def expire_due_checkout(cls, pay_id) -> None:
        """Persist a lapsed checkout window before booking starts.

        The gate runs inside the caller's transaction, which rolls back when
        payment is refused, so the expiry has to be committed beforehand or it
        would silently revert.
        """
        if not pay_id:
            return
        with transaction.atomic():
            payment = (
                Payment.objects
                .select_for_update()
                .filter(pay_id=pay_id)
                .first()
            )
            if payment is not None:
                cls._expire_if_due(payment)

    @classmethod
    @transaction.atomic
    def lock_for_booking(cls, *, clinic_id, pet_id, pay_id):
        """Lock the payment that pays for a booking, inside the caller's transaction.

        Returns ``None`` when the clinic charges no fee (nothing to validate),
        otherwise the row-locked PAID payment the caller must attach to the new
        appointment. Raises :class:`PaymentError` when payment is required but
        missing or unusable.
        """
        fee = cls.get_fee(clinic_id)
        if fee <= 0:
            return None

        from pets.models import Pet
        owner_id = (
            Pet.objects
            .filter(pet_id=pet_id, pet_is_active=True)
            .values_list('own_id_id', flat=True)
            .first()
        )
        if owner_id is None:
            # No such pet: let the booking service report it in its own words.
            return None

        if not pay_id:
            raise PaymentError(
                'This clinic requires payment before an appointment can be booked.',
                code='PAYMENT_REQUIRED',
                amount=fee,
            )

        payment = (
            Payment.objects
            .select_for_update()
            .select_related('cln_id', 'own_id')
            .filter(pay_id=pay_id)
            .first()
        )
        if payment is None:
            raise PaymentError('Payment not found.', code='PAYMENT_INVALID', amount=fee)

        if payment.cln_id_id != clinic_id or payment.own_id_id != owner_id:
            raise PaymentError(
                'This payment does not match the booking.',
                code='PAYMENT_INVALID',
                amount=fee,
            )

        if payment.pay_status != PaymentStatus.PAID:
            raise PaymentError(
                'This appointment requires a completed payment before booking.',
                code='PAYMENT_REQUIRED',
                amount=payment.pay_amount,
            )

        if payment.apt_id_id is not None:
            raise PaymentError(
                'This payment has already been used for another appointment.',
                code='PAYMENT_INVALID',
                amount=payment.pay_amount,
            )

        required_amount = (
            cls.down_payment_amount(fee)
            if payment.pay_kind == PaymentKind.DOWN_PAYMENT
            else fee
        )
        if payment.pay_amount < required_amount:
            raise PaymentError(
                'This payment is below the clinic\u2019s current consultation fee.',
                code='PAYMENT_INVALID',
                amount=required_amount,
            )

        return payment

    @classmethod
    @transaction.atomic
    def attach(cls, *, payment, appointment, actor_user_id=None, ip_address=None):
        """Consume a PAID payment for a newly created appointment."""
        payment = Payment.objects.select_for_update().get(pk=payment.pk)

        if payment.apt_id_id is not None:
            raise PaymentError(
                'This payment has already been used for another appointment.',
                code='PAYMENT_INVALID',
                status_code=409,
            )
        if payment.pay_status != PaymentStatus.PAID:
            raise PaymentError(
                'This appointment requires a completed payment before booking.',
                code='PAYMENT_REQUIRED',
                status_code=409,
                amount=payment.pay_amount,
            )

        payment.apt_id = appointment
        payment.save(update_fields=['apt_id', 'pay_updated_at'])

        cls._record_event(
            payment, PaymentEventType.LINKED, {'apt_id': str(appointment.apt_id)},
        )
        cls._audit(
            action=AuditAction.PAYMENT_LINKED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Payment {payment.pay_reference} linked to appointment '
                f'{appointment.apt_id}'
            ),
            new_values={'apt_id': str(appointment.apt_id)},
            ip_address=ip_address,
        )
        return payment

    # ------------------------------------------------------------------
    # Remaining balance (owner online checkout or reception counter)
    # ------------------------------------------------------------------
    @classmethod
    @transaction.atomic
    def record_balance(
        cls, *, appointment, method, actor_user_id=None, ip_address=None,
    ):
        """Record the 50% balance a receptionist collects at check-in.

        The money is already in hand, so the row is PAID immediately. It stays
        unlinked from ``APT_ID`` (one-to-one) and is associated with the
        appointment through metadata instead. Idempotent: a settled balance is
        returned rather than charged twice.
        """
        from appointments.models import Appointment

        if method not in cls.STAFF_METHODS:
            raise PaymentError(
                'This payment method is not available for the balance.',
                code='METHOD_NOT_ALLOWED',
            )

        appointment = (
            Appointment.objects
            .select_for_update()
            .select_related('pet_id', 'cln_id')
            .get(pk=appointment.pk)
        )

        existing_paid = (
            Payment.objects
            .select_for_update()
            .filter(
                pay_kind=PaymentKind.BALANCE,
                pay_status=PaymentStatus.PAID,
                pay_metadata__appointment_id=str(appointment.apt_id),
            )
            .order_by('-pay_created_at')
            .first()
        )
        if existing_paid is not None:
            return existing_paid

        from appointments.models import AppointmentStatus
        from appointments.services import (
            NO_SHOW_GRACE_MINUTES,
            get_clinic_timezone,
        )
        clinic_now = timezone.now().astimezone(
            get_clinic_timezone(appointment.cln_id_id),
        )
        appointment_day = appointment.apt_scheduled_at.astimezone(
            get_clinic_timezone(appointment.cln_id_id),
        ).date()
        if appointment.apt_status != AppointmentStatus.CONFIRMED:
            raise PaymentError(
                'Cash balance can only be recorded for a confirmed appointment.',
                code='APPOINTMENT_NOT_PAYABLE',
                status_code=409,
            )
        if clinic_now.date() < appointment_day:
            raise PaymentError(
                'Cash balance can only be recorded on or after the appointment date.',
                code='CHECK_IN_NOT_OPEN',
                status_code=409,
            )
        if clinic_now > appointment.apt_scheduled_at.astimezone(
            get_clinic_timezone(appointment.cln_id_id),
        ) + timedelta(minutes=NO_SHOW_GRACE_MINUTES):
            raise PaymentError(
                'The check-in window for this appointment has passed.',
                code='CHECK_IN_WINDOW_CLOSED',
                status_code=409,
            )

        summary = cls.balance_summary(appointment)
        if summary['balance_due'] <= 0:
            return None

        # Cash collected at reception supersedes an unpaid online checkout.
        # Lock and void those attempts so a later webhook cannot record the
        # same balance a second time.
        pending_attempts = Payment.objects.select_for_update().filter(
            pay_kind=PaymentKind.BALANCE,
            pay_status=PaymentStatus.PENDING,
            pay_metadata__appointment_id=str(appointment.apt_id),
        )
        for pending in pending_attempts:
            pending.pay_status = PaymentStatus.VOID
            pending.pay_failure_reason = 'Replaced by cash payment at reception.'
            pending.save(update_fields=[
                'pay_status', 'pay_failure_reason', 'pay_updated_at',
            ])
            if cls._record_event(pending, PaymentEventType.VOID, {'channel': 'counter_balance'}):
                cls._notify_owner(pending, PaymentEventType.VOID)
            cls._audit(
                action=AuditAction.PAYMENT_CANCELLED,
                payment=pending,
                user_id=actor_user_id,
                description=(
                    f'Balance checkout {pending.pay_reference} voided because '
                    'reception recorded cash'
                ),
                new_values={'pay_status': PaymentStatus.VOID},
                ip_address=ip_address,
            )

        # Re-read after acquiring pending-payment locks. A gateway callback may
        # have settled just before reception acquired its lock; in that case
        # return the online receipt instead of also recording cash.
        summary = cls.balance_summary(appointment)
        existing_paid = (
            Payment.objects
            .filter(
                pay_kind=PaymentKind.BALANCE,
                pay_status=PaymentStatus.PAID,
                pay_metadata__appointment_id=str(appointment.apt_id),
            )
            .order_by('-pay_created_at')
            .first()
        )
        if existing_paid is not None:
            return existing_paid
        if summary['balance_due'] <= 0:
            return None

        paid_at = timezone.now()
        payment = Payment.objects.create(
            pay_reference=cls._new_reference(),
            cln_id=appointment.cln_id,
            own_id=appointment.pet_id.own_id,
            pay_amount=summary['balance_due'],
            pay_kind=PaymentKind.BALANCE,
            pay_currency=settings.PAYMENT_CURRENCY,
            pay_method=method,
            pay_status=PaymentStatus.PAID,
            pay_provider=PaymentProvider.CASH,
            pay_paid_at=paid_at,
            pay_metadata={
                'appointment_id': str(appointment.apt_id),
                'pet_id': str(appointment.pet_id_id),
                'pet_name': appointment.pet_id.pet_name,
                'apt_type': appointment.apt_type,
                'scheduled_at': appointment.apt_scheduled_at.isoformat(),
                'booking_channel': 'counter_balance',
                'fee_total': str(summary['fee_total']),
                'down_payment': str(summary['down_payment']),
                'balance_due': str(summary['balance_due']),
            },
        )

        cls._record_event(
            payment,
            PaymentEventType.CREATED,
            {
                'method': method,
                'amount': str(payment.pay_amount),
                'provider': payment.pay_provider,
                'appointment_id': str(appointment.apt_id),
            },
        )
        if cls._record_event(
            payment,
            PaymentEventType.PAID,
            {'channel': 'counter_balance'},
        ):
            cls._notify_owner(payment, PaymentEventType.PAID)
        cls._audit(
            action=AuditAction.PAYMENT_CREATED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Balance payment {payment.pay_reference} recorded for '
                f'{payment.pay_amount} {settings.PAYMENT_CURRENCY} ({method})'
            ),
            new_values={
                'pay_reference': payment.pay_reference,
                'pay_amount': str(payment.pay_amount),
                'pay_method': method,
                'pay_status': payment.pay_status,
                'appointment_id': str(appointment.apt_id),
            },
            ip_address=ip_address,
        )
        cls._audit(
            action=AuditAction.PAYMENT_COMPLETED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Balance payment {payment.pay_reference} collected at reception'
            ),
            new_values={'pay_status': payment.pay_status},
            ip_address=ip_address,
        )
        return payment

    # ------------------------------------------------------------------
    # Mock checkout
    # ------------------------------------------------------------------
    @classmethod
    def get_for_mock_link(cls, reference: str, token: str) -> Payment:
        """Resolve a payment from its signed checkout link (no session needed)."""
        payment = Payment.objects.filter(pay_reference=reference).first()
        if payment is None or payment.pay_provider != PaymentProvider.MOCK:
            raise PaymentError('Payment not found.', code='PAYMENT_NOT_FOUND', status_code=404)

        if not MockProvider.check_token(payment, token, cls._token_max_age()):
            raise PaymentError(
                'This checkout link is invalid or has expired.',
                code='INVALID_TOKEN',
                status_code=403,
            )

        cls._expire_if_due(payment)
        return payment

    @classmethod
    def confirm_mock(cls, *, reference, token, outcome, ip_address=None) -> Payment:
        # Resolved outside the transaction below: a lapsed checkout recorded
        # here has to survive even though the refusal afterwards rolls back.
        payment = cls.get_for_mock_link(reference, token)

        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment.pk)

            cls._expire_if_due(payment)
            if payment.pay_status == PaymentStatus.EXPIRED:
                raise PaymentError(
                    'This checkout session has expired.',
                    code='PAYMENT_EXPIRED',
                )
            if payment.pay_status != PaymentStatus.PENDING:
                raise PaymentError(
                    'This payment has already been processed.',
                    code='PAYMENT_PROCESSED',
                    status_code=409,
                )

            if outcome == 'success':
                payment.pay_status = PaymentStatus.PAID
                payment.pay_paid_at = timezone.now()
                event, action, description = (
                    PaymentEventType.PAID,
                    AuditAction.PAYMENT_COMPLETED,
                    f'Payment {payment.pay_reference} completed via mock checkout',
                )
            elif outcome == 'decline':
                payment.pay_status = PaymentStatus.FAILED
                payment.pay_failure_reason = 'Declined at checkout.'
                event, action, description = (
                    PaymentEventType.FAILED,
                    AuditAction.PAYMENT_FAILED,
                    f'Payment {payment.pay_reference} declined at checkout',
                )
            else:
                payment.pay_status = PaymentStatus.EXPIRED
                payment.pay_failure_reason = 'Checkout session expired.'
                event, action, description = (
                    PaymentEventType.EXPIRED,
                    AuditAction.PAYMENT_FAILED,
                    f'Payment {payment.pay_reference} checkout session expired',
                )

            payment.save(update_fields=[
                'pay_status', 'pay_paid_at', 'pay_failure_reason', 'pay_updated_at',
            ])
            if cls._record_event(payment, event, {'outcome': outcome}):
                cls._notify_owner(payment, event)
                if (
                    event == PaymentEventType.PAID
                    and payment.pay_kind == PaymentKind.DOWN_PAYMENT
                ):
                    cls._on_follow_up_paid(payment)
            cls._audit(
                action=action,
                payment=payment,
                user_id=payment.own_id.usr_id_id,
                description=description,
                new_values={'pay_status': payment.pay_status},
                ip_address=ip_address,
            )
        return payment

    # ------------------------------------------------------------------
    # Refunds, cancellation, and provider callbacks
    # ------------------------------------------------------------------
    @classmethod
    @transaction.atomic
    def refund_for_cancelled_appointment(
        cls, *, appointment, actor_user_id, reason=None, ip_address=None,
    ):
        """Refund every paid fee for a cancelled appointment.

        A visit can hold the owner's linked down/full payment plus an online or
        counter balance. Only PAID rows are touched, so retries and
        double cancellations are harmless.
        """
        payments = list(
            Payment.objects
            .filter(
                Q(apt_id=appointment)
                | Q(pay_metadata__appointment_id=str(appointment.apt_id)),
                pay_status=PaymentStatus.PAID,
            )
            .order_by('pay_created_at')
        )
        refunded = []
        for payment in payments:
            refunded.append(cls.refund(
                payment=payment,
                actor_user_id=actor_user_id,
                reason=reason or 'Owner cancelled a rescheduled appointment.',
                ip_address=ip_address,
            ))
        return refunded

    @classmethod
    @transaction.atomic
    def refund(cls, *, payment, actor_user_id, reason='', ip_address=None) -> Payment:
        """Record a full refund and remove the amount from revenue.

        This is a ledger operation: no provider refund API is called. The
        payment stays linked to the appointment so the owner and clinic can
        see the original receipt and the refund reference.
        """
        payment = (
            Payment.objects
            .select_for_update()
            .select_related('own_id', 'cln_id')
            .get(pk=payment.pk)
        )

        if payment.pay_status == PaymentStatus.REFUNDED:
            return payment
        if payment.pay_status != PaymentStatus.PAID:
            raise PaymentError(
                'Only paid payments can be refunded.',
                code='PAYMENT_NOT_REFUNDABLE',
                status_code=409,
            )

        refunded_at = timezone.now()
        refund_reference = cls._new_refund_reference()
        payment.pay_status = PaymentStatus.REFUNDED
        payment.pay_refunded_at = refunded_at
        payment.pay_refund_reason = (
            reason or 'Owner cancelled a rescheduled appointment.'
        )
        payment.pay_refund_reference = refund_reference
        payment.save(update_fields=[
            'pay_status', 'pay_refunded_at', 'pay_refund_reason',
            'pay_refund_reference', 'pay_updated_at',
        ])

        if cls._record_event(
            payment,
            PaymentEventType.REFUNDED,
            {
                'refund_reference': refund_reference,
                'reason': payment.pay_refund_reason,
            },
        ):
            cls._notify_owner(payment, PaymentEventType.REFUNDED)
        cls._audit(
            action=AuditAction.PAYMENT_REFUNDED,
            payment=payment,
            user_id=actor_user_id,
            description=(
                f'Payment {payment.pay_reference} refunded '
                f'({refund_reference})'
            ),
            old_values={'pay_status': PaymentStatus.PAID},
            new_values={
                'pay_status': PaymentStatus.REFUNDED,
                'pay_refunded_at': str(refunded_at),
                'pay_refund_reference': refund_reference,
            },
            ip_address=ip_address,
        )
        return payment

    @classmethod
    @transaction.atomic
    def cancel(cls, *, payment, actor_user_id, ip_address=None) -> Payment:
        payment = Payment.objects.select_for_update().get(pk=payment.pk)

        if payment.pay_status != PaymentStatus.PENDING:
            # Settled money needs a refund; a void here would silently lose
            # the original receipt.
            raise PaymentError(
                'Only unpaid checkouts can be cancelled.',
                code='PAYMENT_PROCESSED',
                status_code=409,
            )

        payment.pay_status = PaymentStatus.VOID
        payment.save(update_fields=['pay_status', 'pay_updated_at'])

        cls._record_event(payment, PaymentEventType.VOID, {})
        cls._audit(
            action=AuditAction.PAYMENT_CANCELLED,
            payment=payment,
            user_id=actor_user_id,
            description=f'Payment {payment.pay_reference} cancelled',
            old_values={'pay_status': PaymentStatus.PENDING},
            new_values={'pay_status': PaymentStatus.VOID},
            ip_address=ip_address,
        )
        return payment

    @classmethod
    @transaction.atomic
    def apply_provider_event(cls, *, reference, event_type, payload=None):
        """Apply a verified PayMongo webhook to a payment.

        Unknown event types are ignored (the caller still answers 200 so
        PayMongo does not retry), and re-deliveries of an event that already
        landed are no-ops, so the webhook is safe to receive twice.
        """
        target_status = cls.PROVIDER_EVENTS.get(event_type)
        if target_status is None:
            return None

        payment = (
            Payment.objects
            .select_for_update()
            .select_related('own_id')
            .filter(pay_reference=reference)
            .first()
        )
        if payment is None:
            raise PaymentError('Payment not found.', code='PAYMENT_NOT_FOUND', status_code=404)

        if payment.pay_status != PaymentStatus.PENDING:
            return payment  # already settled: replay, do nothing

        payment.pay_status = target_status
        if target_status == PaymentStatus.PAID:
            payment.pay_paid_at = timezone.now()
        elif target_status == PaymentStatus.FAILED:
            payment.pay_failure_reason = 'Payment failed at the gateway.'
        elif target_status == PaymentStatus.EXPIRED:
            payment.pay_failure_reason = 'Checkout session expired.'

        payment.save(update_fields=[
            'pay_status', 'pay_paid_at', 'pay_failure_reason', 'pay_updated_at',
        ])

        event_type_map = {
            PaymentStatus.PAID: PaymentEventType.PAID,
            PaymentStatus.FAILED: PaymentEventType.FAILED,
            PaymentStatus.EXPIRED: PaymentEventType.EXPIRED,
        }
        if cls._record_event(
            payment, event_type_map[target_status],
            {'event': event_type, 'payload': payload or {}},
        ):
            cls._notify_owner(payment, event_type_map[target_status])
            if (
                target_status == PaymentStatus.PAID
                and payment.pay_kind == PaymentKind.DOWN_PAYMENT
            ):
                cls._on_follow_up_paid(payment)
        return payment

    @classmethod
    def _on_follow_up_paid(cls, payment) -> None:
        """Confirm a scheduled follow-up after its checkout settles.

        Best-effort: if the appointment was cancelled or is already past due,
        the payment stays recorded for manual reconciliation. A failure here
        must never roll back the payment itself.
        """
        if payment.pay_kind != PaymentKind.DOWN_PAYMENT:
            return
        appointment_id = (payment.pay_metadata or {}).get('appointment_id')
        if not appointment_id:
            return

        from appointments.models import Appointment, AppointmentStatus
        from appointments.services import AppointmentService

        appointment = Appointment.objects.filter(
            apt_id=appointment_id,
            apt_deleted_at__isnull=True,
        ).first()
        if appointment is None:
            logger.warning(
                'Paid follow-up payment %s references missing appointment %s',
                payment.pay_reference, appointment_id,
            )
            return
        if appointment.apt_status != AppointmentStatus.CONFIRMATION:
            logger.warning(
                'Paid follow-up payment %s arrived for appointment %s in status '
                '%s; not confirming.',
                payment.pay_reference, appointment_id, appointment.apt_status,
            )
            return

        try:
            AppointmentService.confirm_follow_up_payment(
                appointment=appointment,
                payment=payment,
                user_id=payment.own_id.usr_id_id,
            )
        except Exception:
            logger.exception(
                'Could not confirm follow-up appointment %s after payment %s',
                appointment_id, payment.pay_reference,
            )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    @staticmethod
    def _new_reference() -> str:
        stamp = timezone.localdate().strftime('%Y%m%d')
        for _ in range(6):
            candidate = f'XPS-{stamp}-{secrets.token_hex(3).upper()}'
            if not Payment.objects.filter(pay_reference=candidate).exists():
                return candidate
        raise PaymentError(
            'Could not allocate a payment reference. Please try again.',
            code='PAYMENT_ERROR',
            status_code=503,
        )

    @staticmethod
    def _new_refund_reference() -> str:
        stamp = timezone.localdate().strftime('%Y%m%d')
        for _ in range(6):
            candidate = f'RFD-{stamp}-{secrets.token_hex(3).upper()}'
            if not Payment.objects.filter(
                pay_refund_reference=candidate,
            ).exists():
                return candidate
        raise PaymentError(
            'Could not allocate a refund reference. Please try again.',
            code='PAYMENT_ERROR',
            status_code=503,
        )

    @staticmethod
    def _resolve_provider():
        try:
            return get_provider()
        except ImproperlyConfigured:
            logger.warning('Online payment provider is not configured')
            raise PaymentError(
                'Online payments are not configured for this deployment. '
                'Ask the clinic to record cash instead.',
                code='PROVIDER_NOT_CONFIGURED',
                status_code=503,
            )

    @staticmethod
    def _create_provider_session(payment, provider) -> None:
        try:
            session = provider.create_checkout(payment)
        except PaymentProviderMisconfigured as exc:
            # Our own settings, not the gateway: say so instead of a 502.
            payment.delete()
            logger.warning('Payment gateway misconfigured: %s', exc)
            raise PaymentError(
                'Online payments are misconfigured for this deployment. '
                'Ask the clinic to record cash instead.',
                code='PROVIDER_MISCONFIGURED',
                status_code=503,
            )
        except PaymentProviderError:
            payment.delete()
            raise PaymentError(
                'Payment provider is unavailable. Please try again.',
                code='PROVIDER_ERROR',
                status_code=502,
            )
        payment.pay_checkout_url = session.url
        payment.pay_provider_ref = session.provider_ref
        payment.save(
            update_fields=['pay_checkout_url', 'pay_provider_ref', 'pay_updated_at'],
        )

    @staticmethod
    def _token_max_age() -> int:
        return settings.PAYMENT_CHECKOUT_TTL_MINUTES * 60

    @classmethod
    def _expire_if_due(cls, payment) -> Payment:
        """Lazily expire a checkout whose window has closed."""
        if payment.pay_status != PaymentStatus.PENDING:
            return payment
        if payment.pay_expires_at and payment.pay_expires_at <= timezone.now():
            payment.pay_status = PaymentStatus.EXPIRED
            payment.pay_failure_reason = 'Checkout session expired.'
            payment.save(update_fields=['pay_status', 'pay_failure_reason', 'pay_updated_at'])
            if cls._record_event(payment, PaymentEventType.EXPIRED, {'reason': 'ttl'}):
                cls._notify_owner(payment, PaymentEventType.EXPIRED)
        return payment

    @staticmethod
    def _record_event(payment, event_type, payload=None) -> bool:
        """Record a transition; returns True only when it is the first time.

        Callers use the flag so side effects (notifications) happen once even
        if a webhook is delivered twice.
        """
        _, created = PaymentEvent.objects.get_or_create(
            pay_id=payment,
            evt_type=event_type,
            defaults={'evt_payload': payload or {}},
        )
        return created

    @classmethod
    def _notify_owner(cls, payment, event_type) -> None:
        """Tell the owner what happened to their money.

        Best-effort by design: a failed notification must never roll back or
        fail the payment, so problems are logged and swallowed like the audit
        trail.
        """
        notification_types = {
            PaymentEventType.PAID: 'PAYMENT_COMPLETED',
            PaymentEventType.EXPIRED: 'PAYMENT_EXPIRED',
            PaymentEventType.REFUNDED: 'PAYMENT_REFUNDED',
        }
        ntf_type = notification_types.get(event_type)
        if ntf_type is None:
            return

        is_follow_up = (
            (payment.pay_metadata or {}).get('booking_channel') == 'owner_follow_up'
        )
        visit_label = 'follow-up' if is_follow_up else 'consultation'
        if event_type == PaymentEventType.PAID:
            title = 'Payment received'
            message = (
                f'We received {payment.pay_amount} {payment.pay_currency} for your '
                f'{visit_label} at {payment.cln_id.cln_name}. '
                f'Receipt {payment.pay_reference}.'
            )
        elif event_type == PaymentEventType.REFUNDED:
            title = 'Refund recorded'
            refund_ref = payment.pay_refund_reference or '—'
            message = (
                f'A refund of {payment.pay_amount} {payment.pay_currency} was '
                f'recorded for your cancelled {visit_label} at '
                f'{payment.cln_id.cln_name}. Refund {refund_ref}.'
            )
        else:
            title = 'Payment checkout expired'
            action = (
                'Start a new payment to keep your follow-up appointment.'
                if is_follow_up
                else 'Start a new payment to book your appointment.'
            )
            message = (
                f'Checkout {payment.pay_reference} expired before it was paid. '
                f'{action}'
            )

        try:
            from notifications.services import NotificationService

            NotificationService.create_notification(
                payment.own_id.usr_id_id,
                title,
                message,
                ntf_type,
                ref_table='PAYMENT',
                ref_id=str(payment.pay_id),
            )
        except Exception:
            logger.warning(
                'Could not notify owner about payment %s',
                payment.pay_reference,
                exc_info=True,
            )

    @staticmethod
    def _audit(*, action, payment, user_id, description, old_values=None,
               new_values=None, ip_address=None) -> None:
        # The audit log records who did what; a failure there must never roll
        # back the payment itself, so it is logged and swallowed.
        try:
            AuditService.log(
                user_id=str(user_id),
                action=action,
                module='payments',
                table_name='PAYMENT',
                record_id=str(payment.pay_id),
                description=description,
                old_values=old_values,
                new_values=new_values,
                ip_address=ip_address,
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning('Audit log failed: %s', exc)

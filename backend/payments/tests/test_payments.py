import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from django.test import override_settings
from django.utils import timezone
from rest_framework import status

from appointments.models import Appointment, AppointmentStatus
from appointments.tests.test_owner_booking import (
    OTHER_OWNER_EMAIL,
    OWNER_EMAIL,
    RECEPTIONIST_EMAIL,
    VET_EMAIL,
    OwnerBookingBase,
)
from clinics.models import Clinic, ClinicSettings
from notifications.models import Notification, NotificationType
from payments.models import (
    Payment,
    PaymentEvent,
    PaymentEventType,
    PaymentKind,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
)
from payments.services import PaymentError, PaymentService
from reports.services import ReportService
from users.models import StaffPosition, StaffProfile, UserRole

FEE = Decimal('500.00')
WEBHOOK_SECRET = 'whsec_test_secret'
MNL = ZoneInfo('Asia/Manila')


@override_settings(PAYMENT_MODE='mock')
class PaymentTestBase(OwnerBookingBase):
    """Owner booking fixtures plus a clinic that actually charges a fee.

    ``PAYMENT_MODE`` is pinned so a developer's ``.env`` (which may point at a
    real gateway) cannot change what these tests exercise. Gateway-specific
    suites override it again on their own classes.
    """

    def setUp(self):
        super().setUp()
        ClinicSettings.objects.filter(cln_id=self.clinic).update(
            cls_consultation_fee=FEE,
        )
        self.slot_id = self._get_slots(OWNER_EMAIL)[0]['vsl_id']

    def _checkout_payload(self, **overrides):
        payload = {
            'pet_id': str(self.pet.pet_id),
            'slot_id': self.slot_id,
            'apt_type': 'CONSULTATION',
            'method': 'GCASH',
            'reason': 'Itchy skin',
        }
        payload.update(overrides)
        return payload

    def _checkout(self, payload=None, email=RECEPTIONIST_EMAIL):
        return self.client.post(
            '/api/payments/checkout/',
            payload or self._checkout_payload(),
            format='json',
            **self._auth(email),
        )

    def _token_from(self, checkout_url):
        return parse_qs(urlparse(checkout_url).query)['token'][0]

    def _confirm(self, reference, token, outcome='success'):
        return self.client.post(
            f'/api/payments/mock/{reference}/confirm/',
            {'token': token, 'outcome': outcome},
            format='json',
        )

    def _pay(self, email=RECEPTIONIST_EMAIL, pet=None):
        """Checkout and drive the mock provider to PAID; returns the payment."""
        pet = pet or self.pet
        payload = self._checkout_payload(pet_id=str(pet.pet_id))
        if email in (OWNER_EMAIL, OTHER_OWNER_EMAIL):
            screening = self._create_screening(pet=pet, email=email)
            payload['screening_id'] = screening['ais_id']

        response = self._checkout(payload, email=email)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        payment = Payment.objects.get(pay_id=response.data['pay_id'])
        result = self._confirm(
            payment.pay_reference, self._token_from(payment.pay_checkout_url),
        )
        self.assertEqual(result.status_code, status.HTTP_200_OK, result.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)
        return payment

    def _make_payment(self, *, paid_at=None, pay_status=PaymentStatus.PAID,
                      pet_name='Rexy', amount=FEE, method=PaymentMethod.CASH,
                      clinic=None, metadata=None):
        """A raw row with an exact PAY_PAID_AT; the mock checkout flow only
        ever stamps "now", which cannot probe day boundaries."""
        return Payment.objects.create(
            pay_reference=f'XPS-READ-{uuid.uuid4().hex[:16]}',
            cln_id=clinic or self.clinic,
            own_id=self.owner,
            pay_amount=amount,
            pay_method=method,
            pay_status=pay_status,
            pay_provider=PaymentProvider.CASH,
            pay_paid_at=paid_at,
            pay_metadata=(
                {'pet_name': pet_name} if metadata is None else metadata
            ),
        )

    def _clinic_admin_auth(self):
        """A clinic-admin identity for this clinic. Date-driven list tests
        are admin territory now: a receptionist request never sees a date
        parameter, so anything exercising paid_from/paid_to must log in here."""
        if not hasattr(self, '_clinic_admin_created'):
            user = self._create_user(
                'admin@example.com', UserRole.CLINIC_ADMIN, 'Ada', 'Admin',
            )
            StaffProfile.objects.create(
                usr_id=user,
                cln_id=self.clinic,
                stf_position=StaffPosition.CLINIC_ADMIN,
            )
            self._clinic_admin_created = True
        return self._auth('admin@example.com')

    def _book(self, pay_id=None, slot_id=None, email=RECEPTIONIST_EMAIL):
        payload = {
            'pet_id': str(self.pet.pet_id),
            'slot_id': slot_id or self.slot_id,
            'apt_type': 'CONSULTATION',
            'reason': 'Itchy skin',
        }
        if pay_id:
            payload['pay_id'] = str(pay_id)
        return self.client.post(
            '/api/appointments/', payload, format='json', **self._auth(email),
        )

    def _owner_checkout(self):
        """Owner checkout (screening included); returns the PENDING payment."""
        screening = self._create_screening(pet=self.pet, email=OWNER_EMAIL)
        payload = self._checkout_payload(screening_id=screening['ais_id'])
        response = self._checkout(payload, email=OWNER_EMAIL)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return Payment.objects.get(pay_id=response.data['pay_id'])


class CheckoutTests(PaymentTestBase):

    def test_receptionist_checkout_creates_pending_payment(self):
        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.PENDING)
        self.assertEqual(response.data['amount'], 500.0)
        self.assertEqual(response.data['method'], 'GCASH')
        self.assertEqual(response.data['provider'], 'MOCK')
        self.assertTrue(response.data['reference_no'].startswith('XPS-'))
        self.assertIn('/payments/mock/', response.data['checkout_url'])
        self.assertIsNone(response.data['appointment_id'])

        payment = Payment.objects.get(pay_id=response.data['pay_id'])
        self.assertEqual(payment.cln_id_id, self.clinic.cln_id)
        self.assertEqual(payment.own_id_id, self.owner.own_id)
        self.assertEqual(payment.pay_metadata['pet_id'], str(self.pet.pet_id))

    def test_owner_checkout_charges_the_50_percent_down_payment(self):
        screening = self._create_screening()

        response = self._checkout(
            self._checkout_payload(screening_id=screening['ais_id']),
            email=OWNER_EMAIL,
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['amount'], 250.0)
        self.assertEqual(response.data['kind'], PaymentKind.DOWN_PAYMENT)
        self.assertEqual(response.data['fee_total'], 500.0)
        self.assertEqual(response.data['down_payment'], 250.0)
        self.assertEqual(response.data['balance_due'], 250.0)

        payment = Payment.objects.get(pay_id=response.data['pay_id'])
        self.assertEqual(payment.pay_amount, Decimal('250.00'))
        self.assertEqual(payment.pay_kind, PaymentKind.DOWN_PAYMENT)
        self.assertEqual(payment.pay_metadata['fee_total'], '500.00')
        self.assertEqual(payment.pay_metadata['down_payment'], '250.00')
        self.assertEqual(payment.pay_metadata['balance_due'], '250.00')

    @override_settings(PAYMENT_MODE='paymongo', PAYMONGO_SECRET_KEY='')
    def test_unconfigured_gateway_returns_503_without_creating_a_payment(self):
        before = Payment.objects.count()

        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data['code'], 'PROVIDER_NOT_CONFIGURED')
        self.assertEqual(Payment.objects.count(), before)

    @override_settings(PAYMENT_MODE='xendit', XENDIT_SECRET_KEY='')
    def test_unconfigured_xendit_returns_503_without_creating_a_payment(self):
        before = Payment.objects.count()

        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data['code'], 'PROVIDER_NOT_CONFIGURED')
        self.assertEqual(Payment.objects.count(), before)

    def test_owner_clinic_list_exposes_the_fee(self):
        # The booking wizard shows what the owner must pay before checkout.
        response = self.client.get('/api/owner/clinics/', **self._auth(OWNER_EMAIL))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        clinic = next(
            row for row in response.data
            if row['cln_id'] == str(self.clinic.cln_id)
        )
        self.assertEqual(clinic['consultation_fee'], float(FEE))

    def test_checkout_is_skipped_when_no_fee_is_configured(self):
        ClinicSettings.objects.filter(cln_id=self.clinic).update(
            cls_consultation_fee=Decimal('0.00'),
        )

        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_NOT_REQUIRED')

    def test_cash_checkout_is_paid_immediately(self):
        response = self._checkout(self._checkout_payload(method='CASH'))

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.PAID)
        self.assertEqual(response.data['provider'], 'CASH')
        self.assertIsNone(response.data['checkout_url'])
        self.assertIsNotNone(response.data['paid_at'])

    def test_owner_cannot_record_cash(self):
        screening = self._create_screening()
        payload = self._checkout_payload(
            method='CASH', screening_id=screening['ais_id'],
        )

        response = self._checkout(payload, email=OWNER_EMAIL)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'METHOD_NOT_ALLOWED')

    def test_owner_checkout_needs_a_screening(self):
        response = self._checkout(self._checkout_payload(), email=OWNER_EMAIL)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data['code'], 'SCREENING_REQUIRED')

    def test_owner_checkout_for_own_pet_with_screening(self):
        screening = self._create_screening()
        payload = self._checkout_payload(screening_id=screening['ais_id'])

        response = self._checkout(payload, email=OWNER_EMAIL)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.PENDING)
        self.assertEqual(response.data['owner_id'], str(self.owner.own_id))

    def test_owner_cannot_pay_for_another_owners_pet(self):
        screening = self._create_screening(pet=self.other_pet, email=OTHER_OWNER_EMAIL)
        payload = self._checkout_payload(
            pet_id=str(self.other_pet.pet_id),
            screening_id=screening['ais_id'],
        )

        response = self._checkout(payload, email=OWNER_EMAIL)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data['code'], 'PET_NOT_FOUND')

    def test_checkout_rejects_unknown_slot(self):
        payload = self._checkout_payload(slot_id='11111111-1111-1111-1111-111111111111')

        response = self._checkout(payload)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data['code'], 'SLOT_NOT_FOUND')

    def test_checkout_rejects_veterinarian(self):
        response = self._checkout(email=VET_EMAIL)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_checkout_requires_authentication(self):
        response = self.client.post(
            '/api/payments/checkout/', self._checkout_payload(), format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class MockCheckoutTests(PaymentTestBase):

    def _start_checkout(self, email=RECEPTIONIST_EMAIL):
        response = self._checkout(email=email)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        payment = Payment.objects.get(pay_id=response.data['pay_id'])
        token = self._token_from(payment.pay_checkout_url)
        return payment, token

    def test_status_endpoint_reads_signed_link(self):
        payment, token = self._start_checkout()

        response = self.client.get(
            f'/api/payments/mock/{payment.pay_reference}/?token={token}',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.PENDING)

    def test_status_endpoint_rejects_tampered_token(self):
        payment, token = self._start_checkout()

        response = self.client.get(
            f'/api/payments/mock/{payment.pay_reference}/?token={token[:-2]}xx',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data['code'], 'INVALID_TOKEN')

    def test_confirm_success_marks_paid(self):
        payment, token = self._start_checkout()

        response = self._confirm(payment.pay_reference, token, 'success')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.PAID)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.pay_paid_at)
        self.assertTrue(
            payment.events.filter(evt_type='PAID').exists(),
        )
        self.assertTrue(
            PaymentEvent.objects.filter(
                pay_id=payment, evt_type='PAID',
            ).exists(),
        )

    def test_confirm_decline_marks_failed(self):
        payment, token = self._start_checkout()

        response = self._confirm(payment.pay_reference, token, 'decline')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.FAILED)

    def test_confirm_is_single_use(self):
        payment, token = self._start_checkout()
        self._confirm(payment.pay_reference, token, 'success')

        response = self._confirm(payment.pay_reference, token, 'decline')

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data['code'], 'PAYMENT_PROCESSED')

    def test_confirm_rejects_missing_payment(self):
        response = self._confirm('XPS-00000000-DEADBE', 'not-a-token', 'success')

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data['code'], 'PAYMENT_NOT_FOUND')


class BookingGateTests(PaymentTestBase):

    def test_booking_without_payment_is_rejected(self):
        response = self._book()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        self.assertEqual(response.data['amount'], 500.0)
        self.assertEqual(response.data['currency'], 'PHP')
        self.assertFalse(Appointment.objects.exists())

    def test_booking_with_pending_payment_is_rejected(self):
        checkout = self._checkout()
        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED, checkout.data)

        response = self._book(pay_id=checkout.data['pay_id'])

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        self.assertFalse(Appointment.objects.exists())

    def test_booking_with_paid_payment_succeeds_and_consumes_it(self):
        payment = self._pay()

        response = self._book(pay_id=payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.apt_id)
        self.assertEqual(payment.apt_id.apt_status, 'CONFIRMED')
        self.assertTrue(
            PaymentEvent.objects.filter(
                pay_id=payment, evt_type='LINKED',
            ).exists(),
        )

    def test_paid_payment_cannot_be_used_twice(self):
        payment = self._pay()
        first = self._book(pay_id=payment.pay_id)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        other_slot = self._get_slots(OWNER_EMAIL)[1]['vsl_id']

        second = self._book(pay_id=payment.pay_id, slot_id=other_slot)

        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(second.data['code'], 'PAYMENT_INVALID')

    def test_payment_belonging_to_another_owner_is_rejected(self):
        other_payment = self._pay(email=OTHER_OWNER_EMAIL, pet=self.other_pet)

        response = self._book(pay_id=other_payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_INVALID')
        other_payment.refresh_from_db()
        self.assertIsNone(other_payment.apt_id)

    def test_expired_payment_is_rejected_and_marked_expired(self):
        payment = self._pay()
        Payment.objects.filter(pay_id=payment.pay_id).update(
            pay_status=PaymentStatus.PENDING,
            pay_paid_at=None,
            pay_expires_at='2020-01-01T00:00:00Z',
        )

        response = self._book(pay_id=payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.EXPIRED)

    def test_unknown_payment_id_is_rejected(self):
        response = self._book(pay_id='22222222-2222-2222-2222-222222222222')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_INVALID')

    def test_explicit_json_null_pay_id_is_rejected(self):
        # Mobile clients may send pay_id: null rather than omitting the key.
        response = self.client.post(
            '/api/appointments/',
            data=json.dumps({
                'pet_id': str(self.pet.pet_id),
                'slot_id': self.slot_id,
                'apt_type': 'CONSULTATION',
                'reason': 'Itchy skin',
                'pay_id': None,
            }),
            content_type='application/json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')

    def test_zero_fee_keeps_the_old_behaviour(self):
        ClinicSettings.objects.filter(cln_id=self.clinic).update(
            cls_consultation_fee=Decimal('0.00'),
        )

        response = self._book()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(Payment.objects.count(), 0)


class OwnerBookingGateTests(PaymentTestBase):

    def _book_as_owner(self, pay_id=None, screening_id=None):
        screening_id = screening_id or self._create_screening()['ais_id']
        payload = {
            'pet_id': str(self.pet.pet_id),
            'slot_id': self.slot_id,
            'apt_type': 'CONSULTATION',
            'reason': 'Itchy skin',
            'screening_id': screening_id,
        }
        if pay_id:
            payload['pay_id'] = str(pay_id)
        return self.client.post(
            '/api/owner/appointments/',
            payload,
            format='json',
            **self._auth(OWNER_EMAIL),
        )

    def test_owner_booking_without_payment_is_rejected(self):
        response = self._book_as_owner()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        self.assertEqual(response.data['amount'], 500.0)

    def test_owner_booking_with_paid_payment_succeeds(self):
        screening = self._create_screening()
        checkout = self._checkout(
            self._checkout_payload(screening_id=screening['ais_id']),
            email=OWNER_EMAIL,
        )
        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED, checkout.data)
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        self._confirm(
            payment.pay_reference, self._token_from(payment.pay_checkout_url),
        )

        response = self._book_as_owner(
            pay_id=payment.pay_id, screening_id=screening['ais_id'],
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.apt_id)

    def test_owner_booking_with_pending_payment_is_rejected(self):
        # An abandoned checkout must never record an appointment.
        payment = self._owner_checkout()
        before = Appointment.objects.count()

        response = self._book_as_owner(pay_id=payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        self.assertEqual(Appointment.objects.count(), before)
        payment.refresh_from_db()
        self.assertIsNone(payment.apt_id)

    def test_owner_booking_with_failed_payment_is_rejected(self):
        payment = self._owner_checkout()
        self._confirm(
            payment.pay_reference, self._token_from(payment.pay_checkout_url),
            outcome='decline',
        )
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.FAILED)
        before = Appointment.objects.count()

        response = self._book_as_owner(pay_id=payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        self.assertEqual(Appointment.objects.count(), before)
        payment.refresh_from_db()
        self.assertIsNone(payment.apt_id)

    def test_owner_booking_with_void_payment_is_rejected(self):
        payment = self._owner_checkout()
        cancelled = self.client.post(
            f'/api/payments/{payment.pay_id}/cancel/', **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK, cancelled.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.VOID)
        before = Appointment.objects.count()

        response = self._book_as_owner(pay_id=payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        self.assertEqual(Appointment.objects.count(), before)
        payment.refresh_from_db()
        self.assertIsNone(payment.apt_id)


@override_settings(PAYMENT_MODE='mock')
class AppointmentBalancePaymentTests(OwnerBookingBase):

    def setUp(self):
        super().setUp()
        ClinicSettings.objects.filter(cln_id=self.clinic).update(
            cls_consultation_fee=FEE,
        )
        scheduled_at = timezone.now().astimezone(MNL) - timedelta(minutes=10)
        self.appointment = Appointment.objects.create(
            pet_id=self.pet,
            cln_id=self.clinic,
            stf_id=self.vet,
            apt_type='CONSULTATION',
            apt_status=AppointmentStatus.CONFIRMED,
            apt_scheduled_at=scheduled_at,
            apt_created_by=self.owner_user,
        )
        self.down_payment = Payment.objects.create(
            pay_reference=f'XPS-TEST-{uuid.uuid4().hex[:12]}',
            cln_id=self.clinic,
            own_id=self.owner,
            apt_id=self.appointment,
            pay_amount=Decimal('250.00'),
            pay_kind=PaymentKind.DOWN_PAYMENT,
            pay_currency='PHP',
            pay_method=PaymentMethod.GCASH,
            pay_status=PaymentStatus.PAID,
            pay_provider=PaymentProvider.MOCK,
            pay_paid_at=timezone.now(),
            pay_metadata={
                'fee_total': '500.00',
                'down_payment': '250.00',
                'balance_due': '250.00',
            },
        )

    def _balance_checkout(self):
        return self.client.post(
            f'/api/owner/appointments/{self.appointment.apt_id}/balance-checkout/',
            {'method': 'GCASH'},
            format='json',
            **self._auth(OWNER_EMAIL),
        )

    def _confirm_balance(self, payment):
        token = parse_qs(urlparse(payment.pay_checkout_url).query)['token'][0]
        return self.client.post(
            f'/api/payments/mock/{payment.pay_reference}/confirm/',
            {'token': token, 'outcome': 'success'},
            format='json',
        )

    def _check_in(self):
        return self.client.patch(
            f'/api/appointments/{self.appointment.apt_id}/',
            data=json.dumps({'apt_status': 'CHECKED_IN'}),
            content_type='application/json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

    def test_pending_online_balance_does_not_clear_check_in_gate(self):
        checkout = self._balance_checkout()

        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED, checkout.data)
        self.assertEqual(checkout.data['kind'], PaymentKind.BALANCE)
        self.assertEqual(checkout.data['status'], PaymentStatus.PENDING)
        self.assertEqual(checkout.data['amount'], 250.0)
        self.assertEqual(
            PaymentService.balance_summary(self.appointment)['balance_due'],
            Decimal('250.00'),
        )
        self.assertEqual(self._check_in().status_code, status.HTTP_400_BAD_REQUEST)

    def test_settled_online_balance_allows_check_in_and_keeps_separate_receipt(self):
        checkout = self._balance_checkout()
        online_balance = Payment.objects.get(pay_id=checkout.data['pay_id'])

        settled = self._confirm_balance(online_balance)

        self.assertEqual(settled.status_code, status.HTTP_200_OK, settled.data)
        self.assertEqual(settled.data['status'], PaymentStatus.PAID)
        self.assertEqual(settled.data['kind'], PaymentKind.BALANCE)
        self.assertEqual(
            PaymentService.balance_summary(self.appointment)['balance_due'],
            Decimal('0.00'),
        )
        checked_in = self._check_in()
        self.assertEqual(checked_in.status_code, status.HTTP_200_OK, checked_in.data)
        self.assertEqual(checked_in.data['apt_status'], AppointmentStatus.CHECKED_IN)
        self.assertEqual(Payment.objects.filter(apt_id=self.appointment).count(), 1)

    def test_receptionist_cash_records_balance_without_checking_in_and_voids_checkout(self):
        checkout = self._balance_checkout()
        online_balance = Payment.objects.get(pay_id=checkout.data['pay_id'])

        recorded = self.client.post(
            f'/api/appointments/{self.appointment.apt_id}/balance/cash/',
            {},
            format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(recorded.status_code, status.HTTP_200_OK, recorded.data)
        self.assertEqual(recorded.data['kind'], PaymentKind.BALANCE)
        self.assertEqual(recorded.data['status'], PaymentStatus.PAID)
        self.assertEqual(recorded.data['method'], PaymentMethod.CASH)
        repeated = self.client.post(
            f'/api/appointments/{self.appointment.apt_id}/balance/cash/',
            {},
            format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )
        self.assertEqual(repeated.status_code, status.HTTP_200_OK, repeated.data)
        self.assertEqual(repeated.data['pay_id'], recorded.data['pay_id'])
        self.assertEqual(
            Payment.objects.filter(
                pay_kind=PaymentKind.BALANCE,
                pay_status=PaymentStatus.PAID,
                pay_metadata__appointment_id=str(self.appointment.apt_id),
            ).count(),
            1,
        )
        online_balance.refresh_from_db()
        self.assertEqual(online_balance.pay_status, PaymentStatus.VOID)
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.apt_status, AppointmentStatus.CONFIRMED)
        self.assertEqual(self._check_in().status_code, status.HTTP_200_OK)


class DownPaymentCheckInTests(OwnerBookingGateTests):

    def _patch_status(self, apt_id, status, **extra):
        return self.client.patch(
            f'/api/appointments/{apt_id}/',
            data=json.dumps({'apt_status': status, **extra}),
            content_type='application/json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

    def _down_paid_appointment(self):
        screening = self._create_screening()
        checkout = self._checkout(
            self._checkout_payload(screening_id=screening['ais_id']),
            email=OWNER_EMAIL,
        )
        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED, checkout.data)
        down_payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        confirmed = self._confirm(
            down_payment.pay_reference,
            self._token_from(down_payment.pay_checkout_url),
        )
        self.assertEqual(confirmed.status_code, status.HTTP_200_OK, confirmed.data)

        booked = self._book_as_owner(
            pay_id=down_payment.pay_id, screening_id=screening['ais_id'],
        )
        self.assertEqual(booked.status_code, status.HTTP_201_CREATED, booked.data)
        appointment = Appointment.objects.get(apt_id=booked.data['apt_id'])

        self.assertEqual(
            self._patch_status(appointment.apt_id, 'CONFIRMED').status_code, 200,
        )
        appointment = Appointment.objects.get(apt_id=appointment.apt_id)
        appointment.apt_scheduled_at = (
            datetime.now(MNL).replace(hour=23, minute=59, second=0, microsecond=0)
        )
        appointment.save(update_fields=['apt_scheduled_at'])
        return appointment, down_payment

    def test_check_in_requires_balance_to_be_recorded_separately(self):
        appointment, _ = self._down_paid_appointment()

        response = self._patch_status(appointment.apt_id, 'CHECKED_IN')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data['detail'],
            'Record the remaining balance payment before checking in.',
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.apt_status, AppointmentStatus.CONFIRMED)
        self.assertFalse(
            Payment.objects.filter(pay_kind=PaymentKind.BALANCE).exists(),
        )

    def test_receptionist_records_cash_before_check_in(self):
        appointment, down_payment = self._down_paid_appointment()

        response = self.client.post(
            f'/api/appointments/{appointment.apt_id}/balance/cash/',
            {},
            format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        appointment.refresh_from_db()
        self.assertEqual(appointment.apt_status, AppointmentStatus.CONFIRMED)

        balance = Payment.objects.get(
            pay_kind=PaymentKind.BALANCE,
            pay_metadata__appointment_id=str(appointment.apt_id),
        )
        self.assertEqual(balance.pay_amount, Decimal('250.00'))
        self.assertEqual(balance.pay_status, PaymentStatus.PAID)
        self.assertEqual(balance.pay_method, PaymentMethod.CASH)
        self.assertEqual(balance.pay_provider, PaymentProvider.CASH)
        self.assertIsNone(balance.apt_id)

        response = self._patch_status(appointment.apt_id, 'CHECKED_IN')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        appointment.refresh_from_db()
        self.assertEqual(appointment.apt_status, AppointmentStatus.CHECKED_IN)

        payment_block = response.data['payment']
        self.assertEqual(payment_block['kind'], PaymentKind.DOWN_PAYMENT)
        self.assertEqual(payment_block['fee_total'], 500.0)
        self.assertEqual(payment_block['down_payment'], 250.0)
        self.assertEqual(payment_block['balance_due'], 0.0)
        self.assertTrue(payment_block['balance_paid'])
        self.assertEqual(payment_block['reference_no'], down_payment.pay_reference)

    def test_owner_online_balance_checkout_is_pending_until_provider_settles(self):
        appointment, _ = self._down_paid_appointment()

        checkout = self.client.post(
            f'/api/owner/appointments/{appointment.apt_id}/balance-checkout/',
            {'method': 'GCASH'},
            format='json',
            **self._auth(OWNER_EMAIL),
        )

        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED, checkout.data)
        self.assertEqual(checkout.data['kind'], PaymentKind.BALANCE)
        self.assertEqual(checkout.data['status'], PaymentStatus.PENDING)
        self.assertEqual(checkout.data['amount'], 250.0)
        self.assertEqual(PaymentService.balance_summary(appointment)['balance_due'], FEE / 2)

        balance = Payment.objects.get(pay_id=checkout.data['pay_id'])
        settled = self._confirm(
            balance.pay_reference,
            self._token_from(balance.pay_checkout_url),
        )
        self.assertEqual(settled.status_code, status.HTTP_200_OK, settled.data)
        self.assertEqual(settled.data['status'], PaymentStatus.PAID)
        self.assertEqual(
            PaymentService.balance_summary(appointment)['balance_due'], Decimal('0.00'),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.apt_status, AppointmentStatus.CONFIRMED)

    def test_cancellation_refunds_both_the_down_payment_and_balance(self):
        appointment, down_payment = self._down_paid_appointment()
        recorded = self.client.post(
            f'/api/appointments/{appointment.apt_id}/balance/cash/',
            {},
            format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )
        self.assertEqual(recorded.status_code, status.HTTP_200_OK, recorded.data)
        checked_in = self._patch_status(appointment.apt_id, 'CHECKED_IN')
        self.assertEqual(checked_in.status_code, status.HTTP_200_OK, checked_in.data)
        balance = Payment.objects.get(pay_kind=PaymentKind.BALANCE)

        refunded = PaymentService.refund_for_cancelled_appointment(
            appointment=appointment,
            actor_user_id=self.receptionist_user.usr_id,
            reason='Owner cancelled.',
        )

        self.assertEqual(len(refunded), 2)
        down_payment.refresh_from_db()
        balance.refresh_from_db()
        self.assertEqual(down_payment.pay_status, PaymentStatus.REFUNDED)
        self.assertEqual(balance.pay_status, PaymentStatus.REFUNDED)


class PaymentReadTests(PaymentTestBase):

    def test_owner_can_read_own_payment_only(self):
        payment = self._pay()

        own = self.client.get(
            f'/api/payments/{payment.pay_id}/', **self._auth(OWNER_EMAIL),
        )
        other = self.client.get(
            f'/api/payments/{payment.pay_id}/', **self._auth(OTHER_OWNER_EMAIL),
        )

        self.assertEqual(own.status_code, status.HTTP_200_OK, own.data)
        self.assertEqual(own.data['reference_no'], payment.pay_reference)
        self.assertEqual(other.status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_receipt_exposes_refund_details(self):
        payment = self._pay(email=OWNER_EMAIL)
        payment.pay_status = PaymentStatus.REFUNDED
        payment.pay_refunded_at = timezone.now()
        payment.pay_refund_reason = 'Owner cancelled a rescheduled appointment.'
        payment.pay_refund_reference = 'RFD-20260101-ABC123'
        payment.save(update_fields=[
            'pay_status', 'pay_refunded_at', 'pay_refund_reason',
            'pay_refund_reference',
        ])

        response = self.client.get(
            f'/api/payments/{payment.pay_id}/', **self._auth(OWNER_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.REFUNDED)
        self.assertEqual(
            response.data['refund_reference'], 'RFD-20260101-ABC123',
        )
        self.assertEqual(
            response.data['refund_reason'],
            'Owner cancelled a rescheduled appointment.',
        )
        self.assertIsNotNone(response.data['refunded_at'])

    def test_owner_cannot_use_the_clinic_list(self):
        response = self.client.get('/api/payments/', **self._auth(OWNER_EMAIL))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_list_returns_own_receipts_only(self):
        mine = self._pay(email=OWNER_EMAIL)
        theirs = self._pay(email=OTHER_OWNER_EMAIL, pet=self.other_pet)

        response = self.client.get('/api/owner/payments/', **self._auth(OWNER_EMAIL))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['total'], 1)
        result = response.data['results'][0]
        self.assertEqual(result['pay_id'], str(mine.pay_id))
        self.assertNotEqual(result['pay_id'], str(theirs.pay_id))

    def test_owner_list_filters_by_status_and_paginates(self):
        self._pay(email=OWNER_EMAIL)
        self._owner_checkout()

        paid = self.client.get(
            '/api/owner/payments/?status=PAID', **self._auth(OWNER_EMAIL),
        )
        pending = self.client.get(
            '/api/owner/payments/?status=PENDING', **self._auth(OWNER_EMAIL),
        )
        first_page = self.client.get(
            '/api/owner/payments/?page=1&page_size=1', **self._auth(OWNER_EMAIL),
        )

        self.assertEqual(paid.data['total'], 1)
        self.assertEqual(pending.data['total'], 1)
        self.assertEqual(first_page.data['total'], 2)
        self.assertEqual(first_page.data['total_pages'], 2)
        self.assertEqual(len(first_page.data['results']), 1)

    def test_staff_cannot_use_the_owner_list(self):
        response = self.client.get('/api/owner/payments/', **self._auth(RECEPTIONIST_EMAIL))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_list_requires_authentication(self):
        response = self.client.get('/api/owner/payments/')

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_is_scoped_to_the_requesting_clinic(self):
        self._pay()
        other_clinic = Clinic.objects.create(cln_name='Other Clinic')
        other_user = self._create_user(
            'other-desk@example.com', UserRole.RECEPTIONIST, 'Dana', 'Desk',
        )
        StaffProfile.objects.create(
            usr_id=other_user,
            cln_id=other_clinic,
            stf_position=StaffPosition.RECEPTIONIST,
        )

        mine = self.client.get('/api/payments/', **self._auth(RECEPTIONIST_EMAIL))
        theirs = self.client.get('/api/payments/', **self._auth('other-desk@example.com'))

        self.assertEqual(mine.status_code, status.HTTP_200_OK, mine.data)
        self.assertEqual(mine.data['total'], 1)
        self.assertEqual(theirs.data['total'], 0)

    def test_list_filters_by_status(self):
        self._pay()

        paid = self.client.get(
            '/api/payments/?status=PAID', **self._auth(RECEPTIONIST_EMAIL),
        )
        pending = self.client.get(
            '/api/payments/?status=PENDING', **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(paid.data['total'], 1)
        self.assertEqual(pending.data['total'], 0)

    def test_list_filters_by_appointment(self):
        payment = self._pay()
        appointment = self._book(pay_id=payment.pay_id)
        self.assertEqual(appointment.status_code, status.HTTP_201_CREATED, appointment.data)
        payment.refresh_from_db()

        response = self.client.get(
            f"/api/payments/?appointment={payment.apt_id_id}",
            **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(response.data['total'], 1)
        self.assertEqual(response.data['results'][0]['pay_id'], str(payment.pay_id))

    def test_paid_date_range_uses_clinic_local_days(self):
        # 00:30 PHT on Nov 1 is 16:30 UTC on Oct 31: a UTC-day filter would
        # file this payment under October and disagree with the revenue KPI.
        self._make_payment(paid_at=datetime(2026, 11, 1, 0, 30, tzinfo=MNL))

        in_nov = self.client.get(
            '/api/payments/?paid_from=2026-11-01&paid_to=2026-11-01',
            **self._clinic_admin_auth(),
        )
        in_oct = self.client.get(
            '/api/payments/?paid_from=2026-10-31&paid_to=2026-10-31',
            **self._clinic_admin_auth(),
        )

        self.assertEqual(in_nov.status_code, status.HTTP_200_OK, in_nov.data)
        self.assertEqual(in_nov.data['total'], 1, in_nov.data)
        self.assertEqual(in_oct.data['total'], 0, in_oct.data)

    def test_paid_date_range_excludes_unpaid(self):
        self._make_payment(paid_at=None, pay_status=PaymentStatus.PENDING)
        self._make_payment(paid_at=timezone.now())

        # A window comfortably around "now" (inside the 366-day cap).
        today = timezone.localdate()
        wide = self.client.get(
            f'/api/payments/?paid_from={today - timedelta(days=30)}'
            f'&paid_to={today + timedelta(days=30)}',
            **self._clinic_admin_auth(),
        )
        unfiltered = self.client.get(
            '/api/payments/', **self._clinic_admin_auth(),
        )

        # The pending row has no PAY_PAID_AT, so no paid window can hold it.
        self.assertEqual(wide.status_code, status.HTTP_200_OK, wide.data)
        self.assertEqual(wide.data['total'], 1, wide.data)
        self.assertEqual(unfiltered.data['total'], 2, unfiltered.data)

    def test_paid_date_range_rejects_reversed_and_overlong(self):
        reversed_range = self.client.get(
            '/api/payments/?paid_from=2026-11-02&paid_to=2026-11-01',
            **self._clinic_admin_auth(),
        )
        # 2026-01-01 .. 2027-01-02 is 367 inclusive days.
        overlong = self.client.get(
            '/api/payments/?paid_from=2026-01-01&paid_to=2027-01-02',
            **self._clinic_admin_auth(),
        )
        max_span = self.client.get(
            '/api/payments/?paid_from=2026-01-01&paid_to=2027-01-01',
            **self._clinic_admin_auth(),
        )

        self.assertEqual(reversed_range.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('paid_from cannot be after', reversed_range.data['detail'])
        self.assertEqual(overlong.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('366', overlong.data['detail'])
        # Exactly 366 inclusive days stays legal.
        self.assertEqual(max_span.status_code, status.HTTP_200_OK, max_span.data)

    def test_search_matches_reference_owner_and_pet_name(self):
        payment = self._make_payment(paid_at=timezone.now(), pet_name='Rexy')

        by_reference = self.client.get(
            f'/api/payments/?reference={payment.pay_reference}',
            **self._auth(RECEPTIONIST_EMAIL),
        )
        by_owner = self.client.get(
            '/api/payments/?reference=Owner',
            **self._auth(RECEPTIONIST_EMAIL),
        )
        by_pet = self.client.get(
            '/api/payments/?reference=Rexy',
            **self._auth(RECEPTIONIST_EMAIL),
        )

        for response in (by_reference, by_owner, by_pet):
            self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
            self.assertEqual(response.data['total'], 1, response.data)
            self.assertEqual(
                response.data['results'][0]['pay_id'], str(payment.pay_id),
            )


class PaymentRefundServiceTests(PaymentTestBase):

    def test_refund_records_ledger_fields_and_is_idempotent(self):
        payment = self._make_payment()

        first = PaymentService.refund(
            payment=payment,
            actor_user_id=self.owner_user.usr_id,
            reason='Goodwill refund',
        )
        second = PaymentService.refund(
            payment=first,
            actor_user_id=self.owner_user.usr_id,
            reason='Duplicate retry',
        )

        self.assertEqual(first.pay_status, PaymentStatus.REFUNDED)
        self.assertTrue(first.pay_refund_reference.startswith('RFD-'))
        self.assertEqual(first.pay_refund_reason, 'Goodwill refund')
        self.assertEqual(
            second.pay_refund_reference, first.pay_refund_reference,
        )
        self.assertEqual(
            PaymentEvent.objects.filter(
                pay_id=payment,
                evt_type=PaymentEventType.REFUNDED,
            ).count(),
            1,
        )

    def test_unpaid_payment_cannot_be_refunded(self):
        pending = self._owner_checkout()

        with self.assertRaises(PaymentError) as caught:
            PaymentService.refund(
                payment=pending,
                actor_user_id=self.owner_user.usr_id,
            )

        self.assertEqual(caught.exception.code, 'PAYMENT_NOT_REFUNDABLE')
        pending.refresh_from_db()
        self.assertEqual(pending.pay_status, PaymentStatus.PENDING)


class PaymentClinicAdminWriteTests(PaymentTestBase):
    """Clinic admins read payments; recording and refunding stay with the
    counter (receptionist) and the payer (owner)."""

    def _clinic_admin_email(self):
        user = self._create_user(
            'admin@example.com', UserRole.CLINIC_ADMIN, 'Ada', 'Admin',
        )
        StaffProfile.objects.create(
            usr_id=user,
            cln_id=self.clinic,
            stf_position=StaffPosition.CLINIC_ADMIN,
        )
        return 'admin@example.com'

    def test_clinic_admin_can_read_the_clinic_list(self):
        self._pay()  # receptionist-recorded payment in this clinic
        email = self._clinic_admin_email()

        response = self.client.get('/api/payments/', **self._auth(email))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['total'], 1, response.data)

    def test_clinic_admin_cannot_record_payment(self):
        email = self._clinic_admin_email()

        response = self._checkout(self._checkout_payload(), email=email)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_clinic_admin_cannot_patch_checkout(self):
        email = self._clinic_admin_email()

        response = self.client.patch(
            '/api/payments/checkout/', {}, format='json', **self._auth(email),
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_clinic_admin_cannot_cancel_payment(self):
        payment = self._pay()
        email = self._clinic_admin_email()

        response = self.client.post(
            f'/api/payments/{payment.pay_id}/cancel/',
            format='json', **self._auth(email),
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)

    def test_clinic_admin_cannot_patch_cancel(self):
        payment = self._pay()
        email = self._clinic_admin_email()

        response = self.client.patch(
            f'/api/payments/{payment.pay_id}/cancel/',
            {}, format='json', **self._auth(email),
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)


class PaymentListSummaryTests(PaymentTestBase):
    """The strip totals cover every matching row, not just the visible page,
    and follow the same PAID + PAY_PAID_AT rules as Reports revenue.

    These probe the full-history shape, so they log in as the clinic admin:
    a receptionist request is always pinned to today's clinic-local window
    (see ReceptionistTodayOnlyTests for that shape)."""

    def _get(self, query=''):
        response = self.client.get(
            f'/api/payments/?{query}', **self._clinic_admin_auth(),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response.data

    def test_summary_ignores_pagination(self):
        now = timezone.now()
        self._make_payment(paid_at=now, amount=Decimal('500.00'))
        self._make_payment(paid_at=now, amount=Decimal('300.00'))
        self._make_payment(
            paid_at=None, pay_status=PaymentStatus.PENDING,
            amount=Decimal('700.00'),
        )

        first = self._get('page=1&page_size=1')
        second = self._get('page=2&page_size=1')
        unpaginated = self._get('page_size=20')

        expected = {
            'paid_total': '800.00',
            'pending_total': '700.00',
            'refunded_total': '0.00',
            'payment_count': 3,
        }
        self.assertEqual(first['summary'], expected)
        self.assertEqual(second['summary'], expected)
        self.assertEqual(unpaginated['summary'], expected)
        # The pages really do differ, so equal summaries prove independence.
        self.assertEqual(len(first['results']), 1)
        self.assertEqual(len(unpaginated['results']), 3)

    def test_summary_respects_status_filter(self):
        self._make_payment(paid_at=timezone.now(), amount=Decimal('500.00'))
        self._make_payment(
            paid_at=None, pay_status=PaymentStatus.PENDING,
            amount=Decimal('700.00'),
        )

        data = self._get('status=PENDING')

        self.assertEqual(data['summary']['paid_total'], '0.00')
        self.assertEqual(data['summary']['pending_total'], '700.00')
        self.assertEqual(data['summary']['payment_count'], 1)

    def test_summary_respects_method_and_reference_filters(self):
        self._make_payment(
            paid_at=timezone.now(), amount=Decimal('500.00'),
            method=PaymentMethod.CASH, pet_name='Rexy',
        )
        self._make_payment(
            paid_at=timezone.now(), amount=Decimal('300.00'),
            method=PaymentMethod.GCASH, pet_name='Milo',
        )

        by_method = self._get('method=CASH')
        by_pet = self._get('reference=Milo')

        self.assertEqual(by_method['summary']['paid_total'], '500.00')
        self.assertEqual(by_method['summary']['payment_count'], 1)
        self.assertEqual(by_pet['summary']['paid_total'], '300.00')
        self.assertEqual(by_pet['summary']['payment_count'], 1)

    def test_summary_paid_range_uses_clinic_local_days(self):
        # 00:30 PHT on Nov 1 is 16:30 UTC on Oct 31.
        self._make_payment(paid_at=datetime(2026, 11, 1, 0, 30, tzinfo=MNL))

        in_nov = self._get('paid_from=2026-11-01&paid_to=2026-11-01')
        in_oct = self._get('paid_from=2026-10-31&paid_to=2026-10-31')

        self.assertEqual(in_nov['summary']['paid_total'], '500.00')
        self.assertEqual(in_nov['summary']['payment_count'], 1)
        self.assertEqual(in_oct['summary']['paid_total'], '0.00')
        self.assertEqual(in_oct['summary']['payment_count'], 0)

    def test_summary_keeps_paid_and_refunded_separate(self):
        self._make_payment(paid_at=timezone.now(), amount=Decimal('100.00'))
        self._make_payment(
            paid_at=timezone.now(), pay_status=PaymentStatus.REFUNDED,
            amount=Decimal('50.00'),
        )

        summary = self._get()['summary']

        # No net revenue: refunded money is its own figure.
        self.assertEqual(summary['paid_total'], '100.00')
        self.assertEqual(summary['refunded_total'], '50.00')
        self.assertEqual(summary['pending_total'], '0.00')

    def test_summary_amounts_are_decimal_exact(self):
        self._make_payment(paid_at=timezone.now(), amount=Decimal('1250.05'))
        self._make_payment(paid_at=timezone.now(), amount=Decimal('0.10'))

        summary = self._get()['summary']

        self.assertEqual(summary['paid_total'], '1250.15')

    def test_summary_is_clinic_scoped(self):
        other_clinic = Clinic.objects.create(cln_name='Rival Clinic')
        self._make_payment(paid_at=timezone.now(), amount=Decimal('500.00'))
        self._make_payment(
            paid_at=timezone.now(), amount=Decimal('999.00'),
            clinic=other_clinic,
        )

        data = self._get()

        self.assertEqual(data['summary']['paid_total'], '500.00')
        self.assertEqual(data['summary']['payment_count'], 1)

    def test_summary_paid_total_matches_reports_revenue(self):
        # Anchor both windows to the payment's own Manila day so "now" near
        # a UTC midnight cannot move the fixture out of range.
        now = timezone.now()
        mnl_day = now.astimezone(MNL).date()
        self._make_payment(paid_at=now, amount=Decimal('1250.00'))  # in, PAID
        self._make_payment(
            paid_at=now, pay_status=PaymentStatus.REFUNDED,
            amount=Decimal('500.00'),
        )  # in window, not revenue
        self._make_payment(
            paid_at=now - timedelta(days=10), amount=Decimal('777.00'),
        )  # PAID but outside the window
        self._make_payment(
            paid_at=None, pay_status=PaymentStatus.PENDING,
        )  # never paid

        data = self._get(f'paid_from={mnl_day}&paid_to={mnl_day}')
        revenue = ReportService.get_revenue(self.clinic.pk, mnl_day, mnl_day)

        self.assertEqual(data['summary']['paid_total'], '1250.00')
        self.assertEqual(data['summary']['paid_total'], revenue['revenue'])


class ReceptionistTodayOnlyTests(PaymentTestBase):
    """The counter page shows only the clinic's collection for the current
    clinic-local day: client date parameters are ignored outright, the strip
    equals the clinic admin's Today figure, and an exact receipt number may
    surface one older payment in the list without ever moving a total. The
    one exception is `?appointment=`: scoped to a single appointment, the
    window is dropped so that appointment's payments (including unpaid
    attempts) are returned regardless of day."""

    def _get(self, query=''):
        response = self.client.get(
            f'/api/payments/?{query}', **self._auth(RECEPTIONIST_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response.data

    def test_client_date_parameters_are_ignored(self):
        now = timezone.now()
        today_paid = self._make_payment(paid_at=now, amount=Decimal('500.00'))
        old_paid = self._make_payment(
            paid_at=now - timedelta(days=120), amount=Decimal('999.00'),
        )
        self._make_payment(
            paid_at=None, pay_status=PaymentStatus.PENDING,
            amount=Decimal('700.00'),
        )
        today = now.astimezone(MNL).date()

        # Malformed values that would 400 for an admin, plus a range far
        # wider than the 366-day cap: none of it is a receptionist parameter,
        # so none of it may fail - or widen - the request.
        data = self._get(
            'paid_from=banana&paid_to=2030-12-31'
            '&date_from=not-a-date&date_to=2030-12-31',
        )

        self.assertEqual(data['paid_from'], today.isoformat())
        self.assertEqual(data['paid_to'], today.isoformat())
        self.assertEqual(data['total'], 1, data)
        self.assertEqual(data['results'][0]['pay_id'], str(today_paid.pay_id))
        self.assertNotIn(
            str(old_paid.pay_id), [row['pay_id'] for row in data['results']],
        )
        self.assertEqual(data['summary']['paid_total'], '500.00')
        self.assertEqual(data['summary']['pending_total'], '0.00')
        self.assertEqual(data['summary']['payment_count'], 1)

    def test_collected_today_matches_clinic_admin_today_and_reports_revenue(self):
        now = timezone.now()
        mnl_day = now.astimezone(MNL).date()
        self._make_payment(paid_at=now, amount=Decimal('1250.00'))  # today, PAID
        self._make_payment(  # today, refunded: in both windows, not revenue
            paid_at=now, pay_status=PaymentStatus.REFUNDED,
            amount=Decimal('500.00'),
        )
        self._make_payment(  # PAID but three days back: outside both
            paid_at=now - timedelta(days=3), amount=Decimal('777.00'),
        )
        self._make_payment(  # never paid
            paid_at=None, pay_status=PaymentStatus.PENDING,
            amount=Decimal('700.00'),
        )

        receptionist = self._get()
        admin = self.client.get(
            f'/api/payments/?paid_from={mnl_day}&paid_to={mnl_day}',
            **self._clinic_admin_auth(),
        )
        self.assertEqual(admin.status_code, status.HTTP_200_OK, admin.data)
        revenue = ReportService.get_revenue(self.clinic.pk, mnl_day, mnl_day)

        r_summary = receptionist['summary']
        a_summary = admin.data['summary']
        self.assertEqual(admin.data['paid_from'], mnl_day.isoformat())
        # Same clinic-local day, same window, same rules: the three figures
        # agree - the receptionist strip IS the admin's Today column.
        self.assertEqual(r_summary['paid_total'], a_summary['paid_total'])
        self.assertEqual(r_summary['paid_total'], revenue['revenue'])
        self.assertEqual(r_summary['paid_total'], '1250.00')
        self.assertEqual(r_summary['payment_count'], a_summary['payment_count'])
        self.assertEqual(r_summary['payment_count'], 2)
        self.assertEqual(r_summary['refunded_total'], a_summary['refunded_total'])
        self.assertEqual(r_summary['refunded_total'], '500.00')

    def test_forced_window_uses_clinic_local_midnights(self):
        tz = MNL
        midnight = datetime.combine(datetime.now(tz).date(), datetime.min.time())
        # 00:30 PHT today sits inside; 23:59:30 PHT yesterday sits outside.
        # A UTC-day window would push 00:30 PHT into yesterday and disagree
        # with the revenue KPI, exactly like the admin date-filter test.
        just_in = self._make_payment(
            paid_at=timezone.make_aware(midnight + timedelta(minutes=30), tz),
            amount=Decimal('100.00'),
        )
        self._make_payment(
            paid_at=timezone.make_aware(midnight - timedelta(seconds=30), tz),
            amount=Decimal('999.00'),
        )

        data = self._get()

        self.assertEqual(data['total'], 1, data)
        self.assertEqual(data['results'][0]['pay_id'], str(just_in.pay_id))
        self.assertEqual(data['summary']['paid_total'], '100.00')
        self.assertEqual(data['summary']['payment_count'], 1)

    def test_exact_receipt_finds_older_payment_without_moving_totals(self):
        now = timezone.now()
        today_payment = self._make_payment(paid_at=now, amount=Decimal('500.00'))
        older = self._make_payment(
            paid_at=now - timedelta(days=90), amount=Decimal('999.00'),
        )

        baseline = self._get()
        found = self._get(f'reference={older.pay_reference}')

        self.assertEqual(baseline['total'], 1)
        self.assertEqual(
            baseline['results'][0]['pay_id'], str(today_payment.pay_id),
        )
        # Exactly one row - the escaped older receipt - not today's row.
        self.assertEqual(found['total'], 1, found)
        self.assertEqual(found['results'][0]['pay_id'], str(older.pay_id))
        # ...and every total still describes today alone: the older 999.00
        # never joins the strip, search or no search.
        self.assertEqual(found['summary'], baseline['summary'])
        self.assertEqual(found['summary']['paid_total'], '500.00')
        self.assertEqual(found['summary']['payment_count'], 1)

    def test_owner_name_search_does_not_escape_the_window(self):
        self._make_payment(
            paid_at=timezone.now() - timedelta(days=90),
            amount=Decimal('999.00'),
        )

        # "Owner" matches this payment's owner surname (icontains), but a
        # name is never a receipt number, so the window still holds it out.
        data = self._get('reference=Owner')

        self.assertEqual(data['total'], 0, data)
        self.assertEqual(data['summary']['paid_total'], '0.00')
        self.assertEqual(data['summary']['payment_count'], 0)

    def test_status_and_method_filters_still_apply(self):
        now = timezone.now()
        self._make_payment(
            paid_at=now, amount=Decimal('500.00'), method=PaymentMethod.CASH,
        )
        self._make_payment(
            paid_at=now, amount=Decimal('300.00'), method=PaymentMethod.GCASH,
        )
        self._make_payment(
            paid_at=now, pay_status=PaymentStatus.REFUNDED,
            amount=Decimal('200.00'), method=PaymentMethod.GCASH,
        )
        self._make_payment(
            paid_at=None, pay_status=PaymentStatus.PENDING,
            amount=Decimal('700.00'),
        )

        cash = self._get('method=CASH')
        refunded = self._get('status=REFUNDED')
        pending = self._get('status=PENDING')

        self.assertEqual(cash['total'], 1)
        self.assertEqual(cash['summary']['paid_total'], '500.00')
        self.assertEqual(cash['summary']['payment_count'], 1)
        self.assertEqual(refunded['total'], 1)
        self.assertEqual(refunded['summary']['refunded_total'], '200.00')
        self.assertEqual(refunded['summary']['paid_total'], '0.00')
        # No unpaid row ever has a PAY_PAID_AT, so "awaiting payment" can
        # never appear in a paid-date list - the documented caveat.
        self.assertEqual(pending['total'], 0)
        self.assertEqual(pending['summary']['payment_count'], 0)

    def test_appointment_scope_shows_payments_from_other_days(self):
        payment = self._pay()
        booking = self._book(pay_id=payment.pay_id)
        self.assertEqual(booking.status_code, status.HTTP_201_CREATED, booking.data)
        payment.refresh_from_db()
        Payment.objects.filter(pk=payment.pk).update(
            pay_paid_at=timezone.now() - timedelta(days=1),
        )

        data = self._get(f'appointment={payment.apt_id_id}')

        self.assertEqual(data['total'], 1, data)
        self.assertEqual(data['results'][0]['pay_id'], str(payment.pay_id))
        # No window applied, so the echo is null rather than today - and
        # the unwindowed summary describes the appointment's own money.
        self.assertIsNone(data['paid_from'])
        self.assertIsNone(data['paid_to'])
        self.assertEqual(data['summary']['paid_total'], '500.00')
        # The counter strip (no appointment param) still pins to today, so
        # the same backdated payment stays invisible there.
        strip = self._get()
        self.assertEqual(strip['total'], 0, strip)

    def test_appointment_scope_returns_unpaid_attempts(self):
        payment = self._pay()
        booking = self._book(pay_id=payment.pay_id)
        self.assertEqual(booking.status_code, status.HTTP_201_CREATED, booking.data)
        payment.refresh_from_db()
        attempt = self._make_payment(
            paid_at=None, pay_status=PaymentStatus.PENDING,
            amount=Decimal('700.00'),
            metadata={'appointment_id': str(payment.apt_id_id)},
        )

        data = self._get(f'appointment={payment.apt_id_id}')

        # The linked PAID row plus the metadata-linked pending attempt; a
        # paid window would have held the unpaid row out entirely.
        self.assertEqual(data['total'], 2, data)
        self.assertIn(
            str(attempt.pay_id), [row['pay_id'] for row in data['results']],
        )
        self.assertEqual(data['summary']['pending_total'], '700.00')


class PaymentNotificationTests(PaymentTestBase):
    """The owner hears about their money without having to poll."""

    def test_paid_checkout_notifies_the_owner(self):
        payment = self._pay(email=OWNER_EMAIL)

        notification = Notification.objects.get(
            ntf_type=NotificationType.PAYMENT_COMPLETED,
        )
        self.assertEqual(notification.usr_id_id, payment.own_id.usr_id_id)
        self.assertEqual(notification.ntf_reference_table, 'PAYMENT')
        self.assertEqual(str(notification.ntf_reference_id), str(payment.pay_id))
        self.assertIn(payment.pay_reference, notification.ntf_message)

    def test_cash_recorded_at_the_counter_notifies_the_owner(self):
        response = self._checkout(self._checkout_payload(method='CASH'))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        payment = Payment.objects.get(pay_id=response.data['pay_id'])

        notification = Notification.objects.get(
            ntf_type=NotificationType.PAYMENT_COMPLETED,
        )
        self.assertEqual(notification.usr_id_id, payment.own_id.usr_id_id)

    def test_expired_checkout_notifies_the_owner(self):
        payment = self._owner_checkout()
        Payment.objects.filter(pay_id=payment.pay_id).update(
            pay_expires_at=timezone.now() - timedelta(minutes=1),
        )

        response = self._book(pay_id=payment.pay_id)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'PAYMENT_REQUIRED')
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.EXPIRED)
        self.assertTrue(
            Notification.objects.filter(
                ntf_type=NotificationType.PAYMENT_EXPIRED,
                ntf_reference_id=payment.pay_id,
            ).exists(),
        )

    def test_replayed_webhook_does_not_duplicate_the_notification(self):
        payment = self._owner_checkout()

        for _ in range(2):
            PaymentService.apply_provider_event(
                reference=payment.pay_reference,
                event_type='checkout_session.payment.paid',
                payload={'event_id': 'evt_replay'},
            )

        self.assertEqual(
            Notification.objects.filter(
                ntf_type=NotificationType.PAYMENT_COMPLETED,
            ).count(),
            1,
        )

    def test_a_broken_notification_never_fails_the_payment(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])

        with patch(
            'notifications.services.NotificationService.create_notification',
            side_effect=RuntimeError('notification backend down'),
        ):
            result = self._confirm(
                payment.pay_reference, self._token_from(payment.pay_checkout_url),
            )

        self.assertEqual(result.status_code, status.HTTP_200_OK, result.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)


class PaymentCancelTests(PaymentTestBase):

    def test_pending_payment_can_be_cancelled(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])

        response = self.client.post(
            f'/api/payments/{payment.pay_id}/cancel/', {}, format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['status'], PaymentStatus.VOID)

        again = self.client.post(
            f'/api/payments/{payment.pay_id}/cancel/', {}, format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )
        self.assertEqual(again.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(again.data['code'], 'PAYMENT_PROCESSED')

    def test_paid_payment_cannot_be_cancelled(self):
        payment = self._pay()

        response = self.client.post(
            f'/api/payments/{payment.pay_id}/cancel/', {}, format='json',
            **self._auth(RECEPTIONIST_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)


@override_settings(PAYMONGO_WEBHOOK_SECRET=WEBHOOK_SECRET)
class PayMongoWebhookTests(PaymentTestBase):

    def _body(self, reference, event_type='checkout_session.payment.paid'):
        return {
            'data': {
                'id': 'evt_test',
                'type': event_type,
                'attributes': {
                    'type': event_type,
                    'data': {
                        'id': 'cs_test',
                        'type': 'checkout_session',
                        'attributes': {'reference_number': reference},
                    },
                },
            },
        }

    def _v2_body(self, reference, event_type='checkout_session.payment.paid'):
        """Payload as /v2/checkout_sessions actually sends it.

        The session sits under ``data.data``, unlike the legacy envelope the
        ``_body`` helper above builds.
        """
        return {
            'data': {
                'id': 'evt_test',
                'type': event_type,
                'resource': 'checkout_session',
                'data': {
                    'id': 'cs_test',
                    'type': 'checkout_session',
                    'attributes': {
                        'reference_number': reference,
                        'payments': [
                            {'id': 'pay_test', 'attributes': {'status': 'paid'}},
                        ],
                    },
                },
            },
        }

    def _post(self, body, header):
        raw = json.dumps(body).encode('utf-8')
        return self.client.post(
            '/api/payments/webhooks/paymongo/',
            data=raw,
            content_type='application/json',
            HTTP_PAYMONGO_SIGNATURE=header,
        )

    def _signed_header(self, raw, secret=WEBHOOK_SECRET, timestamp='1700000000'):
        digest = hmac.new(
            secret.encode('utf-8'), f'{timestamp}.'.encode('utf-8') + raw,
            hashlib.sha256,
        ).hexdigest()
        return f't={timestamp},te={digest},li='

    def test_rejects_bad_signature(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        raw = json.dumps(self._body(payment.pay_reference)).encode('utf-8')

        response = self._post(
            json.loads(raw), self._signed_header(raw, secret='wrong-secret'),
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PENDING)

    def test_paid_event_marks_payment_paid(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        body = self._body(payment.pay_reference)
        raw = json.dumps(body).encode('utf-8')

        response = self._post(body, self._signed_header(raw))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)
        self.assertIsNotNone(payment.pay_paid_at)

    def test_replayed_event_is_applied_once(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        body = self._body(payment.pay_reference)
        raw = json.dumps(body).encode('utf-8')

        self._post(body, self._signed_header(raw))
        Payment.objects.filter(pay_id=payment.pay_id).update(
            pay_status=PaymentStatus.PENDING, pay_paid_at=None,
        )
        second = self._post(body, self._signed_header(raw))

        self.assertEqual(second.status_code, status.HTTP_200_OK)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)
        self.assertEqual(
            payment.events.filter(evt_type='PAID').count(), 1,
        )

    def test_v2_payload_marks_payment_paid(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        body = self._v2_body(payment.pay_reference)
        raw = json.dumps(body).encode('utf-8')

        response = self._post(body, self._signed_header(raw))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)
        self.assertIsNotNone(payment.pay_paid_at)

    def test_v2_expired_event_expires_payment(self):
        checkout = self._checkout()
        payment = Payment.objects.get(pay_id=checkout.data['pay_id'])
        body = self._v2_body(
            payment.pay_reference, event_type='checkout_session.expired',
        )
        raw = json.dumps(body).encode('utf-8')

        response = self._post(body, self._signed_header(raw))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.EXPIRED)

    def test_unknown_reference_is_acknowledged(self):
        body = self._body('XPS-00000000-000000')
        raw = json.dumps(body).encode('utf-8')

        response = self._post(body, self._signed_header(raw))

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_unconfigured_secret_returns_503(self):
        with override_settings(PAYMONGO_WEBHOOK_SECRET=''):
            body = self._body('XPS-00000000-000000')
            raw = json.dumps(body).encode('utf-8')
            response = self._post(body, self._signed_header(raw))

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)


XENDIT_KEY = 'xnd_development_test_key'
XENDIT_TOKEN = 'xendit_callback_token'
XENDIT_SESSION_URL = 'https://checkout.xendit.co/web/ps-test-123'


class FakeXenditResponse:
    def __init__(self, status_code=200, body=None, text=''):
        self.status_code = status_code
        self._body = body or {}
        self.text = text

    def json(self):
        return self._body


XENDIT_RETURN_BASE = 'https://app.xpawsure.test'


@override_settings(
    PAYMENT_MODE='xendit',
    XENDIT_SECRET_KEY=XENDIT_KEY,
    XENDIT_CALLBACK_TOKEN=XENDIT_TOKEN,
    XENDIT_RETURN_BASE_URL=XENDIT_RETURN_BASE,
)
class XenditCheckoutTests(PaymentTestBase):

    def _session(self, **overrides):
        body = {
            'payment_session_id': 'ps-test-123',
            'status': 'ACTIVE',
            'payment_link_url': XENDIT_SESSION_URL,
        }
        body.update(overrides)
        return FakeXenditResponse(body=body)

    @patch('payments.providers.xendit.requests.post')
    def test_checkout_creates_session_and_returns_hosted_url(self, post):
        post.return_value = self._session()

        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['provider'], 'XENDIT')
        self.assertEqual(response.data['checkout_url'], XENDIT_SESSION_URL)

        payment = Payment.objects.get(pay_id=response.data['pay_id'])
        self.assertEqual(payment.pay_provider, 'XENDIT')
        self.assertEqual(payment.pay_provider_ref, 'ps-test-123')

    @patch('payments.providers.xendit.requests.post')
    def test_session_payload_matches_xendit_contract(self, post):
        post.return_value = self._session()

        checkout = self._checkout()

        url = post.call_args.args[0]
        payload = post.call_args.kwargs['json']

        self.assertTrue(url.endswith('/sessions'), url)
        self.assertEqual(post.call_args.kwargs['auth'], (XENDIT_KEY, ''))
        self.assertEqual(payload['reference_id'], checkout.data['reference_no'])
        self.assertEqual(payload['session_type'], 'PAY')
        self.assertEqual(payload['mode'], 'PAYMENT_LINK')
        # Centavos, not pesos.
        self.assertEqual(payload['amount'], 50000)
        self.assertEqual(payload['currency'], 'PHP')
        self.assertEqual(payload['country'], 'PH')
        self.assertEqual(payload['allowed_payment_channels'], ['GCASH'])
        self.assertIn(
            f"/payments/success/{checkout.data['reference_no']}",
            payload['success_return_url'],
        )
        self.assertIn(
            f"/payments/cancelled/{checkout.data['reference_no']}",
            payload['cancel_return_url'],
        )
        self.assertEqual(payload['customer']['email'], self.owner.usr_id.usr_email)

    @override_settings(XENDIT_RETURN_BASE_URL='https://tunnel.example/')
    @patch('payments.providers.xendit.requests.post')
    def test_return_urls_use_the_https_return_base(self, post):
        post.return_value = self._session()

        checkout = self._checkout()

        payload = post.call_args.kwargs['json']
        reference = checkout.data['reference_no']
        self.assertEqual(
            payload['success_return_url'],
            f'https://tunnel.example/payments/success/{reference}',
        )
        self.assertEqual(
            payload['cancel_return_url'],
            f'https://tunnel.example/payments/cancelled/{reference}',
        )

    @override_settings(XENDIT_RETURN_BASE_URL='http://localhost:5173')
    @patch('payments.providers.xendit.requests.post')
    def test_http_return_base_fails_before_calling_xendit(self, post):
        before = Payment.objects.count()

        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data['code'], 'PROVIDER_MISCONFIGURED')
        post.assert_not_called()
        self.assertEqual(Payment.objects.count(), before)

    @patch('payments.providers.xendit.requests.post')
    def test_card_checkout_requests_the_cards_channel(self, post):
        post.return_value = self._session()

        self._checkout(self._checkout_payload(method='CARD'))

        self.assertEqual(
            post.call_args.kwargs['json']['allowed_payment_channels'], ['CARDS'],
        )

    @patch('payments.providers.xendit.requests.post')
    def test_gateway_error_leaves_no_payment_row(self, post):
        post.return_value = FakeXenditResponse(status_code=500, text='boom')
        before = Payment.objects.count()

        response = self._checkout()

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(response.data['code'], 'PROVIDER_ERROR')
        self.assertEqual(Payment.objects.count(), before)


@override_settings(
    PAYMENT_MODE='xendit',
    XENDIT_SECRET_KEY=XENDIT_KEY,
    XENDIT_CALLBACK_TOKEN=XENDIT_TOKEN,
    XENDIT_RETURN_BASE_URL=XENDIT_RETURN_BASE,
)
class XenditWebhookTests(PaymentTestBase):

    def _pending_payment(self):
        with patch('payments.providers.xendit.requests.post') as post:
            post.return_value = FakeXenditResponse(body={
                'payment_session_id': 'ps-test-123',
                'payment_link_url': XENDIT_SESSION_URL,
            })
            checkout = self._checkout()
        self.assertEqual(checkout.status_code, status.HTTP_201_CREATED, checkout.data)
        return Payment.objects.get(pay_id=checkout.data['pay_id'])

    def _body(self, reference, event='payment_session.completed'):
        return {
            'event': event,
            'business_id': 'biz_test',
            'created': '2026-10-26T12:00:00.000Z',
            'data': {
                'id': 'ps-test-123',
                'payment_session_id': 'ps-test-123',
                'reference_id': reference,
                'status': 'COMPLETED',
                'amount': 50000,
                'currency': 'PHP',
            },
        }

    def _post(self, body, token=XENDIT_TOKEN):
        return self.client.post(
            '/api/payments/webhooks/xendit/',
            data=json.dumps(body).encode('utf-8'),
            content_type='application/json',
            HTTP_X_CALLBACK_TOKEN=token,
        )

    def test_completed_event_marks_payment_paid(self):
        payment = self._pending_payment()

        response = self._post(self._body(payment.pay_reference))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PAID)
        self.assertIsNotNone(payment.pay_paid_at)

    def test_expired_event_expires_payment(self):
        payment = self._pending_payment()

        response = self._post(
            self._body(payment.pay_reference, event='payment_session.expired'),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.EXPIRED)

    def test_wrong_callback_token_is_rejected(self):
        payment = self._pending_payment()

        response = self._post(self._body(payment.pay_reference), token='not-the-token')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PENDING)

    def test_unknown_event_is_acknowledged(self):
        payment = self._pending_payment()

        response = self._post(
            self._body(payment.pay_reference, event='payment.capture'),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        payment.refresh_from_db()
        self.assertEqual(payment.pay_status, PaymentStatus.PENDING)

    def test_unconfigured_token_returns_503(self):
        with override_settings(XENDIT_CALLBACK_TOKEN=''):
            response = self._post(self._body('XPS-00000000-000000'))

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

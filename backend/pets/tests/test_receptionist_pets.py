import uuid
from datetime import date, timedelta
from unittest import mock

from django.db import connection
from django.db.models import Max
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ai_screenings.models import AiScreening, Disease
from appointments.models import Appointment, AppointmentStatus, AppointmentType
from appointments.services import get_clinic_timezone
from clinics.models import Clinic
from consultations.models import Consultation
from core.email_service import EmailResult
from notifications.models import Notification, NotificationType
from notifications.services import NotificationService
from owners.models import OwnerProfile
from pets.models import Pet, Sex
from prescriptions.models import Prescription, PrescriptionItem, PrescriptionRoute
from users.models import StaffPosition, StaffProfile, User, UserRole
from vaccinations.models import VaccinationRecord, VaccinationRoute, VaccinationSource

PASSWORD = 'TestPass123!'
REC_A_EMAIL = 'rec-a@example.com'
REC_B_EMAIL = 'rec-b@example.com'
OWNER_EMAIL = 'pat.owner@example.com'

# The reception desk sees who was seen and when, never what was found.
FORBIDDEN_HISTORY_KEYS = {
    'consultations', 'prescriptions', 'screenings',
    'consultation', 'prescription', 'screening',
    'diagnosis', 'subjective', 'objective', 'assessment', 'treatment', 'plan',
    'chief_complaint', 'instructions', 'medicine_name', 'dosage', 'disease',
    'ais_id', 'ais_confidence', 'ais_model_version', 'ais_status',
    'ais_source', 'ais_created_at', 'ais_is_correct',
}


def _keys(payload):
    if isinstance(payload, dict):
        for key, value in payload.items():
            yield key
            yield from _keys(value)
    elif isinstance(payload, list):
        for item in payload:
            yield from _keys(item)


def _string_values(payload):
    if isinstance(payload, dict):
        for value in payload.values():
            yield from _string_values(value)
    elif isinstance(payload, list):
        for item in payload:
            yield from _string_values(item)
    elif isinstance(payload, str):
        yield payload


class ReceptionistPetBase(TestCase):

    def setUp(self):
        self.clinic_a = Clinic.objects.create(cln_name='Clinic A')
        self.clinic_b = Clinic.objects.create(cln_name='Clinic B')

        self.receptionist_a = self._create_user(
            REC_A_EMAIL, UserRole.RECEPTIONIST, 'Rita', 'Alpha',
        )
        self.receptionist_b = self._create_user(
            REC_B_EMAIL, UserRole.RECEPTIONIST, 'Rob', 'Beta',
        )
        StaffProfile.objects.create(
            usr_id=self.receptionist_a,
            cln_id=self.clinic_a,
            stf_position=StaffPosition.RECEPTIONIST,
        )
        StaffProfile.objects.create(
            usr_id=self.receptionist_b,
            cln_id=self.clinic_b,
            stf_position=StaffPosition.RECEPTIONIST,
        )

        self.owner_user = self._create_user(
            OWNER_EMAIL, UserRole.OWNER, 'Olga', 'Owner',
        )
        self.owner = OwnerProfile.objects.create(usr_id=self.owner_user)

        self.patient_a = Pet.objects.create(
            own_id=self.owner, pet_name='Rex', pet_sex=Sex.MALE,
        )
        Appointment.objects.create(
            pet_id=self.patient_a,
            cln_id=self.clinic_a,
            apt_type=AppointmentType.CONSULTATION,
            apt_status=AppointmentStatus.CONFIRMED,
            apt_scheduled_at=timezone.now(),
        )

        self.stray = Pet.objects.create(
            own_id=self.owner, pet_name='Stray', pet_sex=Sex.FEMALE,
        )

    def _create_user(self, email, role, first_name, last_name):
        user = User.objects.create(
            usr_email=email,
            usr_password_hash='hashed',
            usr_role=role,
            usr_first_name=first_name,
            usr_last_name=last_name,
        )
        user.set_password(PASSWORD)
        user.save()
        return user

    def _auth(self, email):
        response = self.client.post(
            '/api/auth/login/',
            {'email': email, 'password': PASSWORD},
        )
        self.assertEqual(response.status_code, 200, response.data)
        return {'HTTP_AUTHORIZATION': f"Bearer {response.data['access']}"}


class ReceptionistPetListTests(ReceptionistPetBase):

    def test_list_returns_only_pets_with_appointment_at_own_clinic(self):
        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        names = [pet['name'] for pet in response.data['results']]
        self.assertEqual(names, ['Rex'])
        self.assertEqual(response.data['total'], 1)

    def test_pets_without_appointments_are_not_listed(self):
        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )
        names = [pet['name'] for pet in response.data['results']]
        self.assertNotIn('Stray', names)

    def test_other_clinic_sees_no_patients(self):
        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_B_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['total'], 0)
        self.assertEqual(response.data['results'], [])

    def test_owner_scope_returns_owner_pets_across_clinics(self):
        response = self.client.get(
            '/api/receptionist/pets/',
            {'scope': 'owner', 'owner_id': str(self.owner.own_id)},
            **self._auth(REC_B_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        names = sorted(pet['name'] for pet in response.data['results'])
        self.assertEqual(names, ['Rex', 'Stray'])

    def test_owner_scope_requires_owner_id(self):
        response = self.client.get(
            '/api/receptionist/pets/',
            {'scope': 'owner'},
            **self._auth(REC_B_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['total'], 0)

    def test_invalid_page_params_fall_back_to_defaults(self):
        response = self.client.get(
            '/api/receptionist/pets/',
            {'page': 'abc', 'page_size': 'xyz'},
            **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['page'], 1)
        self.assertEqual(response.data['page_size'], 20)

    def test_cancelled_and_no_show_only_pets_are_not_listed(self):
        cancelled_pet = Pet.objects.create(
            own_id=self.owner, pet_name='Cancelled Only', pet_sex=Sex.FEMALE,
        )
        no_show_pet = Pet.objects.create(
            own_id=self.owner, pet_name='No Show Only', pet_sex=Sex.FEMALE,
        )
        self._appointment(cancelled_pet, AppointmentStatus.CANCELLED)
        self._appointment(no_show_pet, AppointmentStatus.NO_SHOW)

        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )

        self.assertEqual(response.status_code, 200, response.data)
        names = [pet['name'] for pet in response.data['results']]
        self.assertEqual(names, ['Rex'])
        self.assertEqual(response.data['total'], 1)

    def test_pet_with_cancelled_and_confirmed_appointments_is_listed_once(self):
        mixed_pet = Pet.objects.create(
            own_id=self.owner, pet_name='Mixed History', pet_sex=Sex.FEMALE,
        )
        self._appointment(mixed_pet, AppointmentStatus.CANCELLED)
        self._appointment(mixed_pet, AppointmentStatus.CONFIRMED)

        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )

        self.assertEqual(response.status_code, 200, response.data)
        names = sorted(pet['name'] for pet in response.data['results'])
        self.assertEqual(names, ['Mixed History', 'Rex'])
        self.assertEqual(response.data['total'], 2)

    def test_list_returns_owner_name_and_visit_dates(self):
        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        rex = response.data['results'][0]
        self.assertEqual(rex['name'], 'Rex')
        self.assertEqual(rex['owner_name'], 'Olga Owner')
        self.assertIsNone(rex['next_appointment_date'])
        tz = get_clinic_timezone(self.clinic_a.cln_id)
        last_visit = Appointment.objects.filter(
            pet_id=self.patient_a,
            cln_id=self.clinic_a,
        ).aggregate(value=Max('apt_scheduled_at'))['value']
        self.assertEqual(
            rex['last_visit_date'],
            timezone.localtime(last_visit, tz).date().isoformat(),
        )

    def test_next_appointment_date_skips_cancelled_and_past(self):
        tz = get_clinic_timezone(self.clinic_a.cln_id)
        future = timezone.now() + timedelta(days=3)
        Appointment.objects.create(
            pet_id=self.patient_a,
            cln_id=self.clinic_a,
            apt_type=AppointmentType.CONSULTATION,
            apt_status=AppointmentStatus.CONFIRMED,
            apt_scheduled_at=future,
        )
        Appointment.objects.create(
            pet_id=self.patient_a,
            cln_id=self.clinic_a,
            apt_type=AppointmentType.CONSULTATION,
            apt_status=AppointmentStatus.CANCELLED,
            apt_scheduled_at=future + timedelta(days=1),
        )

        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )

        self.assertEqual(response.status_code, 200, response.data)
        rex = response.data['results'][0]
        self.assertEqual(rex['name'], 'Rex')
        self.assertEqual(
            rex['next_appointment_date'],
            timezone.localtime(future, tz).date().isoformat(),
        )

    def test_list_next_appointment_date_matches_history_earliest_upcoming(self):
        now = timezone.now()
        near = now + timedelta(days=2)
        far = now + timedelta(days=9)
        for scheduled_at, apt_status in (
            (far, AppointmentStatus.PENDING),
            (near, AppointmentStatus.CONFIRMED),
            (far + timedelta(days=1), AppointmentStatus.CANCELLED),
        ):
            Appointment.objects.create(
                pet_id=self.patient_a,
                cln_id=self.clinic_a,
                apt_type=AppointmentType.CONSULTATION,
                apt_status=apt_status,
                apt_scheduled_at=scheduled_at,
            )

        list_response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(list_response.status_code, 200, list_response.data)
        row = next(
            pet for pet in list_response.data['results']
            if pet['name'] == 'Rex'
        )

        history_response = self.client.get(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/history/',
            **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(
            history_response.status_code, 200, history_response.data,
        )
        upcoming = [
            apt for apt in history_response.data['appointments']
            if apt['apt_status'] in ('PENDING', 'CONFIRMED')
            and parse_datetime(apt['apt_scheduled_at']) >= now
        ]
        self.assertTrue(upcoming)
        # The frontend derives "next appointment" from this same array, so its
        # minimum must agree with the annotated list column.
        earliest = min(
            upcoming,
            key=lambda apt: parse_datetime(apt['apt_scheduled_at']),
        )

        tz = get_clinic_timezone(self.clinic_a.cln_id)
        expected = timezone.localtime(near, tz).date().isoformat()
        self.assertEqual(row['next_appointment_date'], expected)
        self.assertEqual(
            timezone.localtime(
                parse_datetime(earliest['apt_scheduled_at']), tz,
            ).date().isoformat(),
            row['next_appointment_date'],
        )

    def _appointment(self, pet, status):
        return Appointment.objects.create(
            pet_id=pet,
            cln_id=self.clinic_a,
            apt_type=AppointmentType.CONSULTATION,
            apt_status=status,
            apt_scheduled_at=timezone.now(),
        )


class ReceptionistPetDetailTests(ReceptionistPetBase):

    def test_detail_of_own_clinic_patient_returns_200(self):
        response = self.client.get(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/',
            **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['name'], 'Rex')

    def test_detail_includes_owner_contact(self):
        self.owner_user.usr_phone = '+639171234567'
        self.owner_user.save(update_fields=['usr_phone'])

        response = self.client.get(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/',
            **self._auth(REC_A_EMAIL),
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data['owner'],
            {'name': 'Olga Owner', 'phone': '+639171234567', 'email': OWNER_EMAIL},
        )

    def test_list_rows_do_not_carry_owner_contact(self):
        response = self.client.get(
            '/api/receptionist/pets/', **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn('owner', response.data['results'][0])

    def test_detail_of_other_clinic_pet_returns_404(self):
        response = self.client.get(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/',
            **self._auth(REC_B_EMAIL),
        )
        self.assertEqual(response.status_code, 404)

    def test_detail_of_unregistered_pet_returns_404(self):
        response = self.client.get(
            f'/api/receptionist/pets/{self.stray.pet_id}/',
            **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 404)

    def test_patch_of_other_clinic_pet_returns_404(self):
        response = self.client.patch(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/',
            {'pet_name': 'Hijacked'},
            content_type='application/json',
            **self._auth(REC_B_EMAIL),
        )
        self.assertEqual(response.status_code, 404)
        self.patient_a.refresh_from_db()
        self.assertEqual(self.patient_a.pet_name, 'Rex')

    def test_patch_of_own_clinic_patient_succeeds(self):
        response = self.client.patch(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/',
            {'pet_name': 'Rexy'},
            content_type='application/json',
            **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.patient_a.refresh_from_db()
        self.assertEqual(self.patient_a.pet_name, 'Rexy')


class ReceptionistOwnerPetsScopingTests(ReceptionistPetBase):

    def test_owner_list_clinic_scope_hides_owners_without_clinic_records(self):
        response = self.client.get(
            '/api/owners/', {'scope': 'clinic'}, **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['total'], 1)
        self.assertEqual(
            response.data['results'][0]['own_id'], str(self.owner.own_id),
        )

        response = self.client.get(
            '/api/owners/', {'scope': 'clinic'}, **self._auth(REC_B_EMAIL),
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['total'], 0)
        self.assertEqual(response.data['results'], [])

    def test_owner_list_without_scope_stays_platform_wide(self):
        response = self.client.get('/api/owners/', **self._auth(REC_B_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['total'], 1)

    def test_owner_list_pet_count_is_clinic_scoped(self):
        response = self.client.get('/api/owners/', **self._auth(REC_A_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['total'], 1)
        self.assertEqual(response.data['results'][0]['pet_count'], 1)

        response = self.client.get('/api/owners/', **self._auth(REC_B_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['results'][0]['pet_count'], 0)

    def test_owner_detail_pets_are_clinic_scoped(self):
        path = f'/api/owners/{self.owner.own_id}/'

        response = self.client.get(path, **self._auth(REC_A_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([pet['name'] for pet in response.data['pets']], ['Rex'])

        response = self.client.get(path, **self._auth(REC_B_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['pets'], [])


class ReceptionistPetHistoryTests(ReceptionistPetBase):

    def setUp(self):
        super().setUp()
        self.vet_a = self._create_user(
            'vet-a@example.com', UserRole.VETERINARIAN, 'Vera', 'Alpha',
        )
        self.vet_profile_a = StaffProfile.objects.create(
            usr_id=self.vet_a,
            cln_id=self.clinic_a,
            stf_position=StaffPosition.VETERINARIAN,
        )
        self.vet_b = self._create_user(
            'vet-b@example.com', UserRole.VETERINARIAN, 'Vince', 'Beta',
        )
        self.vet_profile_b = StaffProfile.objects.create(
            usr_id=self.vet_b,
            cln_id=self.clinic_b,
            stf_position=StaffPosition.VETERINARIAN,
        )

        self.appt_a = Appointment.objects.create(
            pet_id=self.patient_a,
            cln_id=self.clinic_a,
            stf_id=self.vet_profile_a,
            apt_type=AppointmentType.CONSULTATION,
            apt_status=AppointmentStatus.COMPLETED,
            apt_scheduled_at=timezone.now() - timedelta(days=2),
        )
        self.con_a = Consultation.objects.create(
            apt_id=self.appt_a,
            stf_id=self.vet_profile_a,
            con_chief_complaint='Itching',
            con_diagnosis='Skin infection',
        )
        self.prs_a = Prescription.objects.create(
            con_id=self.con_a,
            stf_id=self.vet_profile_a,
            prs_instructions='Give after meals',
        )
        PrescriptionItem.objects.create(
            prs_id=self.prs_a,
            pri_medicine_name='Amoxicillin',
            pri_dosage='10 mg',
            pri_frequency='Twice daily',
            pri_duration='7 days',
            pri_route=PrescriptionRoute.ORAL,
        )

        self.appt_b = Appointment.objects.create(
            pet_id=self.patient_a,
            cln_id=self.clinic_b,
            stf_id=self.vet_profile_b,
            apt_type=AppointmentType.CONSULTATION,
            apt_status=AppointmentStatus.COMPLETED,
            apt_scheduled_at=timezone.now() - timedelta(days=1),
        )
        self.con_b = Consultation.objects.create(
            apt_id=self.appt_b,
            stf_id=self.vet_profile_b,
            con_diagnosis='Other clinic diagnosis',
        )

        self.vac_vet = VaccinationRecord.objects.create(
            pet_id=self.patient_a,
            con_id=self.con_a,
            stf_id=self.vet_profile_a,
            vac_name='Rabies',
            vac_dose='1 ml',
            vac_route=VaccinationRoute.SUBCUTANEOUS,
            vac_date_given=date(2026, 1, 15),
            vac_source=VaccinationSource.VET,
        )
        self.vac_owner = VaccinationRecord.objects.create(
            pet_id=self.patient_a,
            vac_name='DHPPi (owner reported)',
            vac_dose='1 ml',
            vac_route=VaccinationRoute.SUBCUTANEOUS,
            vac_date_given=date(2026, 2, 20),
            vac_source=VaccinationSource.OWNER,
        )

        self.disease = Disease.objects.create(
            dis_code='DERM01', dis_name='Dermatitis',
        )
        self.screening = AiScreening.objects.create(
            pet_id=self.patient_a,
            dis_id=self.disease,
            usr_id=self.owner_user,
            ais_confidence=87.50,
            ais_model_version='v1.0',
            ais_status='PENDING_REVIEW',
            ais_source='DEVICE',
        )

    def _history(self, pet_id, email):
        return self.client.get(
            f'/api/receptionist/pets/{pet_id}/history/',
            **self._auth(email),
        )

    def test_history_returns_only_vaccinations_and_appointments(self):
        response = self._history(self.patient_a.pet_id, REC_A_EMAIL)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            set(response.data.keys()), {'vaccinations', 'appointments'},
        )
        self.assertEqual(len(response.data['appointments']), 2)
        for appointment in response.data['appointments']:
            self.assertEqual(
                set(appointment.keys()),
                {
                    'apt_id', 'apt_scheduled_at', 'apt_type',
                    'apt_status', 'vet_name',
                },
            )

        # Clinical data must not reach the desk in any shape: no forbidden keys
        # anywhere in the payload, and none of the fixture text either.
        self.assertEqual(
            FORBIDDEN_HISTORY_KEYS.intersection(_keys(response.data)), set(),
        )
        values = set(_string_values(response.data))
        for clinical_text in (
            'Skin infection',
            'Other clinic diagnosis',
            'Amoxicillin',
            'Dermatitis',
        ):
            self.assertNotIn(clinical_text, values)

    def test_shared_patient_clinic_b_sees_own_appointments_only(self):
        response = self._history(self.patient_a.pet_id, REC_B_EMAIL)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [a['apt_id'] for a in response.data['appointments']],
            [str(self.appt_b.apt_id)],
        )
        self.assertEqual(
            response.data['appointments'][0]['vet_name'], 'Vince Beta',
        )

    def test_vaccinations_are_pet_level(self):
        response = self._history(self.patient_a.pet_id, REC_A_EMAIL)
        names = {v['name'] for v in response.data['vaccinations']}
        self.assertEqual(names, {'Rabies', 'DHPPi (owner reported)'})
        sources = {v['source'] for v in response.data['vaccinations']}
        self.assertEqual(sources, {'VET', 'OWNER'})

        response_b = self._history(self.patient_a.pet_id, REC_B_EMAIL)
        names_b = {v['name'] for v in response_b.data['vaccinations']}
        self.assertIn('Rabies', names_b)

    def test_appointments_clinic_scoped(self):
        response = self._history(self.patient_a.pet_id, REC_A_EMAIL)
        self.assertEqual(len(response.data['appointments']), 2)

        response_b = self._history(self.patient_a.pet_id, REC_B_EMAIL)
        self.assertEqual(len(response_b.data['appointments']), 1)

    def test_history_of_non_patient_returns_404(self):
        response = self._history(self.stray.pet_id, REC_A_EMAIL)
        self.assertEqual(response.status_code, 404)

    def test_history_requires_staff_profile(self):
        user = self._create_user(
            'rec-noprofile@example.com', UserRole.RECEPTIONIST, 'Nina', 'NoProfile',
        )
        user.save()
        response = self._history(self.patient_a.pet_id, 'rec-noprofile@example.com')
        self.assertEqual(response.status_code, 400)


class ReceptionistVaccinationRemindBase(ReceptionistPetBase):

    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        self.vac_due = self._vaccination(self.patient_a, 'Rabies', today + timedelta(days=5))
        self.vac_far = self._vaccination(self.patient_a, 'DHPP', today + timedelta(days=60))
        self.vac_old = self._vaccination(self.patient_a, 'Bordetella', today - timedelta(days=200))
        self.vac_stray = self._vaccination(self.stray, 'Rabies', today + timedelta(days=5))

    def _vaccination(self, pet, name, next_due, date_given=None, series_id=None):
        return VaccinationRecord.objects.create(
            pet_id=pet,
            vac_name=name,
            vac_date_given=date_given or (timezone.localdate() - timedelta(days=300)),
            vac_next_due=next_due,
            vac_series_id=series_id or uuid.uuid4(),
            vac_source=VaccinationSource.VET,
        )

    def _remind(self, vac, email=REC_A_EMAIL):
        return self.client.post(
            f'/api/receptionist/vaccinations/{vac.vac_id}/remind/',
            **self._auth(email),
        )

    def _owner_reminders(self):
        return Notification.objects.filter(
            usr_id_id=self.owner_user.usr_id,
            ntf_type=NotificationType.VACCINATION_REMINDER,
        )

    def _patch_email(self, success=True):
        return mock.patch(
            'pets.views_receptionist.send_templated_email',
            return_value=EmailResult(success=success),
        )


class ReceptionistVaccinationRemindTests(ReceptionistVaccinationRemindBase):

    def test_remind_creates_one_clinic_notification_and_one_email(self):
        with self._patch_email() as send_email, self.captureOnCommitCallbacks(execute=True):
            response = self._remind(self.vac_due)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {'already_sent': False, 'email_sent': True})
        self.assertEqual(self._owner_reminders().count(), 1)

        reminder = self._owner_reminders().get()
        self.assertEqual(reminder.ntf_title, 'Clinic reminder')
        self.assertEqual(
            reminder.ntf_message,
            f"Clinic A reminds you: Rex's Rabies is due on "
            f'{self.vac_due.vac_next_due:%Y-%m-%d}. Please book an appointment.',
        )

        send_email.assert_called_once()
        kwargs = send_email.call_args.kwargs
        self.assertEqual(kwargs['to_email'], OWNER_EMAIL)
        self.assertEqual(kwargs['template_name'], 'emails/clinic_vaccination_reminder.html')
        self.assertEqual(kwargs['context'], {
            'clinic': 'Clinic A',
            'pet': 'Rex',
            'vaccine': 'Rabies',
            'due_date': self.vac_due.vac_next_due,
        })
        self.assertEqual(kwargs['text_body'], reminder.ntf_message)

    def test_remind_creates_notification_visible_in_owner_bell(self):
        with self._patch_email(), self.captureOnCommitCallbacks(execute=True):
            self._remind(self.vac_due)

        bell = self.client.get('/api/notifications/', **self._auth(OWNER_EMAIL))
        self.assertEqual(bell.status_code, 200, bell.data)
        titles = [row['ntf_title'] for row in bell.data['results']]
        self.assertIn('Clinic reminder', titles)
        self.assertIn('Vaccination Due Soon', titles)

    def test_remind_is_idempotent_without_a_second_email(self):
        with self._patch_email() as send_email, self.captureOnCommitCallbacks(execute=True):
            first = self._remind(self.vac_due)
            second = self._remind(self.vac_due)
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data, {'already_sent': False, 'email_sent': True})
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data, {'already_sent': True})
        self.assertEqual(self._owner_reminders().count(), 1)
        send_email.assert_called_once()

    def test_email_failure_returns_success_with_email_sent_false(self):
        with (
            self._patch_email(success=False) as send_email,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self._remind(self.vac_due)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {'already_sent': False, 'email_sent': False})
        self.assertEqual(self._owner_reminders().count(), 1)
        send_email.assert_called_once()

    def test_not_due_returns_400(self):
        response = self._remind(self.vac_far)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('not due', response.data['detail'])

        beyond_lookback = self._remind(self.vac_old)
        self.assertEqual(beyond_lookback.status_code, 400, beyond_lookback.data)
        self.assertEqual(self._owner_reminders().count(), 0)

    def test_non_latest_dose_returns_400(self):
        today = timezone.localdate()
        self._vaccination(
            self.patient_a, 'Rabies', today + timedelta(days=500),
            date_given=today - timedelta(days=5),
            series_id=self.vac_due.vac_series_id,
        )
        response = self._remind(self.vac_due)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self._owner_reminders().count(), 0)

    def test_other_clinic_vaccination_returns_404(self):
        response = self._remind(self.vac_due, email=REC_B_EMAIL)
        self.assertEqual(response.status_code, 404, response.data)
        self.assertEqual(self._owner_reminders().count(), 0)

    def test_non_patient_pet_returns_404(self):
        response = self._remind(self.vac_stray)
        self.assertEqual(response.status_code, 404, response.data)
        self.assertEqual(self._owner_reminders().count(), 0)

    def test_unknown_vaccination_returns_404(self):
        response = self.client.post(
            f'/api/receptionist/vaccinations/{uuid.uuid4()}/remind/',
            **self._auth(REC_A_EMAIL),
        )
        self.assertEqual(response.status_code, 404, response.data)

    def test_non_receptionist_roles_get_403(self):
        self._create_user('remind-vet@example.com', UserRole.VETERINARIAN, 'Vic', 'Vet')
        self._create_user('remind-admin@example.com', UserRole.CLINIC_ADMIN, 'Ada', 'Admin')
        for email in (OWNER_EMAIL, 'remind-vet@example.com', 'remind-admin@example.com'):
            response = self._remind(self.vac_due, email=email)
            self.assertEqual(response.status_code, 403, email)
        self.assertEqual(self._owner_reminders().count(), 0)

    def test_overdue_stage_can_follow_due_soon(self):
        with self._patch_email() as send_email, self.captureOnCommitCallbacks(execute=True):
            first = self._remind(self.vac_due)
            auth = self._auth(REC_A_EMAIL)
            with mock.patch(
                'vaccinations.services.timezone.localdate',
                return_value=timezone.localdate() + timedelta(days=20),
            ):
                second = self.client.post(
                    f'/api/receptionist/vaccinations/{self.vac_due.vac_id}/remind/',
                    **auth,
                )
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data, {'already_sent': False, 'email_sent': True})
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data, {'already_sent': False, 'email_sent': True})
        self.assertEqual(self._owner_reminders().count(), 2)
        self.assertEqual(send_email.call_count, 2)


class ReceptionistVaccinationHistoryDueTests(ReceptionistVaccinationRemindBase):

    def _history(self):
        return self.client.get(
            f'/api/receptionist/pets/{self.patient_a.pet_id}/history/',
            **self._auth(REC_A_EMAIL),
        )

    def _row(self, response, vac_id):
        return next(
            row for row in response.data['vaccinations']
            if row['id'] == str(vac_id)
        )

    def test_history_carries_due_status_and_owner_reminded(self):
        response = self._history()
        self.assertEqual(response.status_code, 200, response.data)

        due_row = self._row(response, self.vac_due.vac_id)
        self.assertEqual(due_row['due_status'], 'DUE_SOON')
        self.assertFalse(due_row['owner_reminded'])
        self.assertIsNone(self._row(response, self.vac_far.vac_id)['due_status'])
        self.assertIsNone(self._row(response, self.vac_old.vac_id)['due_status'])

    def test_history_overdue_within_lookback(self):
        self.vac_far.vac_next_due = timezone.localdate() - timedelta(days=40)
        self.vac_far.save(update_fields=['vac_next_due'])
        response = self._history()
        self.assertEqual(
            self._row(response, self.vac_far.vac_id)['due_status'], 'OVERDUE',
        )

    def test_history_non_latest_dose_has_no_due_status(self):
        today = timezone.localdate()
        self._vaccination(
            self.patient_a, 'Rabies', today + timedelta(days=500),
            date_given=today - timedelta(days=5),
            series_id=self.vac_due.vac_series_id,
        )
        response = self._history()
        self.assertIsNone(self._row(response, self.vac_due.vac_id)['due_status'])

    def test_history_owner_reminded_true_after_remind(self):
        self._remind(self.vac_due)
        response = self._history()
        row = self._row(response, self.vac_due.vac_id)
        self.assertEqual(row['due_status'], 'DUE_SOON')
        self.assertTrue(row['owner_reminded'])

    def test_automatic_scan_does_not_set_owner_reminded(self):
        NotificationService.ensure_vaccination_reminders(self.owner_user.usr_id)
        automatic = self._owner_reminders().filter(
            ntf_reference_id=self.vac_due.vac_id,
        )
        self.assertEqual(automatic.count(), 1)
        self.assertEqual(automatic.get().ntf_title, 'Vaccination Due Soon')

        response = self._history()
        self.assertFalse(
            self._row(response, self.vac_due.vac_id)['owner_reminded'],
        )

        with self._patch_email(), self.captureOnCommitCallbacks(execute=True):
            self._remind(self.vac_due)
        response = self._history()
        self.assertTrue(
            self._row(response, self.vac_due.vac_id)['owner_reminded'],
        )

    def test_history_queries_notification_table_once(self):
        self._remind(self.vac_due)
        auth = self._auth(REC_A_EMAIL)
        with CaptureQueriesContext(connection) as context:
            response = self.client.get(
                f'/api/receptionist/pets/{self.patient_a.pet_id}/history/',
                **auth,
            )
        self.assertEqual(response.status_code, 200, response.data)
        notification_queries = [
            query for query in context.captured_queries
            if 'NOTIFICATION' in query['sql']
        ]
        self.assertEqual(len(notification_queries), 1)

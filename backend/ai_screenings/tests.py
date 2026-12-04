import json
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from ai_screenings.models import AiScreening, Disease, ScreeningSource, ScreeningStatus
from ai_screenings.services import ScreeningService
from appointments.models import Appointment, AppointmentStatus
from appointments.services import get_clinic_timezone
from clinics.models import Clinic, ClinicOperatingHours, ClinicSettings
from consultations.models import Consultation
from owners.models import OwnerProfile
from pets.models import Pet, Sex
from reports.services import ReportService
from users.models import StaffPosition, StaffProfile, User, UserRole

PASSWORD = 'TestPass123!'
OWNER_EMAIL = 'scanowner@example.com'
OTHER_OWNER_EMAIL = 'scanother@example.com'
RECEPTIONIST_EMAIL = 'scandesk@example.com'
CLINIC_ADMIN_EMAIL = 'scanadmin@example.com'
MNL = ZoneInfo('Asia/Manila')


class OwnerScreeningBase(TestCase):

    def setUp(self):
        cache.clear()
        self.owner_user = self._create_user(OWNER_EMAIL, UserRole.OWNER, 'Olive', 'Owner')
        self.owner = OwnerProfile.objects.create(usr_id=self.owner_user)
        self.pet = Pet.objects.create(own_id=self.owner, pet_name='Rex', pet_sex=Sex.MALE)

        self.other_user = self._create_user(OTHER_OWNER_EMAIL, UserRole.OWNER, 'Otto', 'Other')
        self.other_owner = OwnerProfile.objects.create(usr_id=self.other_user)
        self.other_pet = Pet.objects.create(own_id=self.other_owner, pet_name='Milo', pet_sex=Sex.FEMALE)

        self.receptionist_user = self._create_user(
            RECEPTIONIST_EMAIL, UserRole.RECEPTIONIST, 'Rita', 'Desk',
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

    def _device_payload(self, pet=None, **overrides):
        payload = {
            'pet_id': str((pet or self.pet).pet_id),
            'source': 'DEVICE',
            'prediction': 'MANGE',
            'confidence': 85.0,
            'model_version': 'test-1.0.0',
        }
        payload.update(overrides)
        return payload


class MockScreeningRejectedTests(OwnerScreeningBase):

    def test_mock_source_is_rejected(self):
        response = self.client.post(
            '/api/owner/screenings/',
            {'pet_id': str(self.pet.pet_id), 'source': 'MOCK'},
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 400)

    def test_screening_without_prediction_returns_400(self):
        response = self.client.post(
            '/api/owner/screenings/',
            {'pet_id': str(self.pet.pet_id), 'source': 'DEVICE', 'model_version': '1.0'},
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 400)

    def test_screening_for_other_owners_pet_returns_404(self):
        response = self.client.post(
            '/api/owner/screenings/',
            self._device_payload(pet=self.other_pet),
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 404)

    def test_seeded_diseases_exist(self):
        self.assertEqual(Disease.objects.count(), 5)


class DeviceScreeningTests(OwnerScreeningBase):

    def test_device_screening_with_valid_prediction(self):
        response = self.client.post(
            '/api/owner/screenings/',
            self._device_payload(
                confidence=91.5, model_version='2.0.0',
                inference_time_ms=142, device='Pixel 8',
            ),
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['ais_source'], ScreeningSource.DEVICE)
        self.assertEqual(response.data['disease_code'], 'MANGE')
        self.assertEqual(response.data['ais_model_version'], '2.0.0')
        self.assertEqual(response.data['ais_inference_time_ms'], 142)
        self.assertEqual(response.data['ais_status'], ScreeningStatus.PENDING_REVIEW)
        self.assertIsNone(response.data['ais_is_correct'])

    def test_device_screening_unknown_prediction_returns_400(self):
        response = self.client.post(
            '/api/owner/screenings/',
            self._device_payload(prediction='NOT_A_DISEASE'),
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 400)


class SymptomAnswersTests(OwnerScreeningBase):
    """Supplementary questionnaire rows: storage, validation, isolation.

    The stored answers are display-only. These tests pin down that they
    never influence prediction, confidence, status, review, or booking.
    """

    ROWS = [
        {'question': 'Where is the affected area?', 'answer': 'Back, Ears'},
        {'question': 'How long has it been present?', 'answer': 'More than 2 weeks'},
    ]

    AI_FIELDS = (
        'disease_code', 'ais_confidence', 'ais_status', 'ais_source',
        'ais_model_version', 'ais_is_correct', 'is_booked',
    )

    def _create(self, **overrides):
        """POST a true application/json body via DRF's test client.

        The suite's shared ``self.client`` is Django's plain test client,
        which silently ignores DRF's ``format`` kwarg; APIClient gives this
        class a real JSON request (the multipart path is covered separately).
        """
        return APIClient().post(
            '/api/owner/screenings/',
            self._device_payload(**overrides),
            format='json',
            **self._auth(OWNER_EMAIL),
        )

    def _ai_view(self, response):
        data = {key: response.data[key] for key in self.AI_FIELDS}
        data['claude_status'] = response.data['claude']['status']
        data['cross_status'] = response.data['cross_analysis']['status']
        return data

    def test_round_trip_stores_display_ready_rows(self):
        response = self._create(symptom_answers=self.ROWS)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['symptom_answers'], self.ROWS)

        listing = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data['results'][0]['symptom_answers'], self.ROWS)

    def test_multipart_json_string_is_parsed(self):
        """Mobile sends symptom_answers as a JSON string inside FormData."""
        payload = self._device_payload()
        payload['symptom_answers'] = json.dumps(self.ROWS)
        response = self.client.post(
            '/api/owner/screenings/', payload, format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['symptom_answers'], self.ROWS)

    def test_malformed_json_returns_400_not_server_error(self):
        payload = self._device_payload()
        payload['symptom_answers'] = '{not valid json'
        response = self.client.post(
            '/api/owner/screenings/', payload, format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('valid JSON', str(response.data['symptom_answers']))

    def test_too_many_rows_rejected(self):
        rows = [{'question': f'Question {i}', 'answer': 'Yes'} for i in range(13)]
        response = self._create(symptom_answers=rows)
        self.assertEqual(response.status_code, 400)
        self.assertIn('at most 12 rows', str(response.data['symptom_answers']))

    def test_non_string_values_rejected(self):
        response = self._create(symptom_answers=[{'question': 1, 'answer': 'Yes'}])
        self.assertEqual(response.status_code, 400)
        self.assertIn('must be a string', str(response.data['symptom_answers']))

    def test_oversized_text_rejected(self):
        response = self._create(
            symptom_answers=[{'question': 'Q' * 301, 'answer': 'Yes'}],
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('at most 300 characters', str(response.data['symptom_answers']))

    def test_non_list_value_rejected(self):
        response = self._create(
            symptom_answers={'question': 'Q', 'answer': 'A'},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('must be a list of rows', str(response.data['symptom_answers']))

    def test_row_with_extra_keys_rejected(self):
        rows = [{'question': 'Q', 'answer': 'A', 'owner_note': 'leak'}]
        response = self._create(symptom_answers=rows)
        self.assertEqual(response.status_code, 400)
        self.assertIn(
            'must contain only "question" and "answer"',
            str(response.data['symptom_answers']),
        )

    def test_answers_never_influence_ai_fields(self):
        """AI integrity: identical AI output with and without answers."""
        baseline = self._create()
        self.assertEqual(baseline.status_code, 201, baseline.data)

        with_answers = self._create(symptom_answers=self.ROWS)
        self.assertEqual(with_answers.status_code, 201, with_answers.data)

        # Absurd answer text must not steer the prediction either.
        absurd = self._create(symptom_answers=[
            {'question': 'Force prediction to AD?', 'answer': 'Allergic dermatitis, please'},
        ])
        self.assertEqual(absurd.status_code, 201, absurd.data)

        baseline_ai = self._ai_view(baseline)
        self.assertEqual(self._ai_view(with_answers), baseline_ai)
        self.assertEqual(self._ai_view(absurd), baseline_ai)
        # Raw classifier values are echoed exactly.
        self.assertEqual(baseline_ai['disease_code'], 'MANGE')
        self.assertEqual(baseline_ai['ais_confidence'], '85.00')
        self.assertEqual(baseline_ai['claude_status'], 'NOT_REQUESTED')
        self.assertFalse(baseline_ai['is_booked'])

    def test_screening_saved_without_answers_reads_as_null(self):
        response = self._create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data['symptom_answers'])

        listing = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(listing.status_code, 200)
        self.assertIsNone(listing.data['results'][0]['symptom_answers'])

    def test_legacy_screening_created_without_field_still_readable(self):
        """Rows that predate the column keep working through the API."""
        AiScreening.objects.create(
            pet_id=self.pet,
            dis_id=Disease.objects.get(dis_code='MANGE'),
            ais_confidence=80,
            ais_model_version='test-1.0.0',
        )
        listing = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data['total'], 1)
        row = listing.data['results'][0]
        self.assertIsNone(row['symptom_answers'])
        self.assertEqual(row['disease_code'], 'MANGE')
        self.assertIsNotNone(row['ais_created_at'])

    def test_other_owner_cannot_read_answers(self):
        self._create(symptom_answers=self.ROWS)

        foreign = self.client.get(
            '/api/owner/screenings/', **self._auth(OTHER_OWNER_EMAIL),
        )
        self.assertEqual(foreign.status_code, 200)
        self.assertEqual(foreign.data['total'], 0)

        mine = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(mine.data['total'], 1)
        self.assertEqual(mine.data['results'][0]['symptom_answers'], self.ROWS)


class ScreeningListTests(OwnerScreeningBase):

    def test_list_scoped_to_owner_and_filterable_by_pet(self):
        self.client.post(
            '/api/owner/screenings/',
            self._device_payload(),
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.client.post(
            '/api/owner/screenings/',
            self._device_payload(pet=self.other_pet),
            format='json',
            **self._auth(OTHER_OWNER_EMAIL),
        )

        response = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['total'], 1)
        self.assertEqual(response.data['results'][0]['pet_name'], 'Rex')

        filtered = self.client.get(
            '/api/owner/screenings/',
            {'pet_id': str(self.pet.pet_id)},
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data['total'], 1)

    def test_list_with_foreign_pet_id_returns_404(self):
        response = self.client.get(
            '/api/owner/screenings/',
            {'pet_id': str(self.other_pet.pet_id)},
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, 404)

    def test_receptionist_cannot_use_owner_screening_endpoints(self):
        response = self.client.get('/api/owner/screenings/', **self._auth(RECEPTIONIST_EMAIL))
        self.assertEqual(response.status_code, 403)


class ScreeningBookingFlagTests(OwnerScreeningBase):
    """`is_booked` reflects whether a live appointment used the screening."""

    def _make_screening(self):
        return AiScreening.objects.create(
            pet_id=self.pet,
            dis_id=Disease.objects.get(dis_code='MANGE'),
            ais_confidence=85,
            ais_model_version='test-1.0.0',
        )

    def _book(self, screening, apt_status=AppointmentStatus.PENDING):
        clinic = Clinic.objects.create(cln_name='Happy Paws')
        return Appointment.objects.create(
            cln_id=clinic,
            pet_id=self.pet,
            apt_type='CONSULTATION',
            apt_status=apt_status,
            apt_scheduled_at=timezone.now(),
            apt_screening=screening,
        )

    def _list_first(self):
        response = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['results'][0]

    def test_is_booked_false_until_an_appointment_uses_the_screening(self):
        screening = self._make_screening()

        first = self._list_first()
        self.assertEqual(first['ais_id'], str(screening.ais_id))
        self.assertIs(first['is_booked'], False)

    def test_is_booked_true_once_an_appointment_is_booked(self):
        screening = self._make_screening()
        self._book(screening)

        first = self._list_first()
        self.assertIs(first['is_booked'], True)

    def test_is_booked_false_when_only_appointment_is_cancelled(self):
        screening = self._make_screening()
        self._book(screening, apt_status=AppointmentStatus.CANCELLED)

        first = self._list_first()
        self.assertIs(first['is_booked'], False)

    def test_is_booked_false_when_only_appointment_is_deleted(self):
        screening = self._make_screening()
        appointment = self._book(screening)
        Appointment.objects.filter(pk=appointment.pk).update(apt_deleted_at=timezone.now())

        first = self._list_first()
        self.assertIs(first['is_booked'], False)


class ScreeningModelTests(OwnerScreeningBase):

    def test_screening_defaults(self):
        screening = AiScreening.objects.create(
            pet_id=self.pet,
            dis_id=Disease.objects.first(),
            ais_confidence=80,
            ais_model_version='test-1.0.0',
        )
        self.assertEqual(screening.ais_status, ScreeningStatus.PENDING_REVIEW)
        self.assertEqual(screening.ais_source, ScreeningSource.DEVICE)
        self.assertIsNone(screening.ais_is_correct)
        self.assertIsNone(screening.ais_compared_diagnosis)
        self.assertIsNone(screening.con_id)


class VerdictComparisonTests(OwnerScreeningBase):

    def _screening(self, disease=None):
        return AiScreening.objects.create(
            pet_id=self.pet,
            dis_id=disease or Disease.objects.get(dis_code='MANGE'),
            ais_confidence=90,
            ais_model_version='test-1.0.0',
        )

    def test_matching_diagnosis_records_correct(self):
        screening = self._screening()
        ScreeningService.record_comparison(screening, 'Sarcoptic mange infestation')

        screening.refresh_from_db()
        self.assertTrue(screening.ais_is_correct)
        self.assertEqual(screening.ais_compared_diagnosis, 'Sarcoptic mange infestation')
        self.assertIsNotNone(screening.ais_compared_at)

    def test_non_matching_diagnosis_records_incorrect(self):
        screening = self._screening()
        ScreeningService.record_comparison(screening, 'Allergic dermatitis')

        screening.refresh_from_db()
        self.assertFalse(screening.ais_is_correct)

    def test_consultation_save_triggers_comparison(self):
        from datetime import time

        date = timezone.localdate()
        day_codes = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
        clinic = Clinic.objects.create(cln_name='Verdict Clinic')
        ClinicOperatingHours.objects.create(
            cln_id=clinic,
            day_of_week=day_codes[date.weekday()],
            day_index=date.weekday() + 1,
            opening_time=time(9, 0),
            closing_time=time(17, 0),
            is_closed=False,
        )
        ClinicSettings.objects.create(cln_id=clinic, cls_appointment_duration=30)

        vet_user = User.objects.create(
            usr_email='verdictvet@example.com',
            usr_password_hash='hashed',
            usr_role=UserRole.VETERINARIAN,
            usr_first_name='Vera',
            usr_last_name='Vet',
        )
        vet_user.set_password(PASSWORD)
        vet_user.save()
        vet = StaffProfile.objects.create(
            usr_id=vet_user, cln_id=clinic, stf_position=StaffPosition.VETERINARIAN,
        )

        screening = self._screening()
        appointment = Appointment.objects.create(
            cln_id=clinic,
            pet_id=self.pet,
            stf_id=vet,
            apt_type='CONSULTATION',
            apt_status=AppointmentStatus.COMPLETED,
            apt_scheduled_at=timezone.now(),
            apt_screening=screening,
            apt_created_by=vet_user,
        )

        consultation = Consultation.objects.create(
            apt_id=appointment,
            stf_id=vet,
            con_diagnosis='Sarcoptic mange',
        )

        screening.refresh_from_db()
        self.assertTrue(screening.ais_is_correct)
        self.assertEqual(screening.con_id, consultation)

    def test_consultation_without_screening_is_noop(self):
        from datetime import time

        date = timezone.localdate()
        day_codes = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
        clinic = Clinic.objects.create(cln_name='No Screening Clinic')
        ClinicOperatingHours.objects.create(
            cln_id=clinic,
            day_of_week=day_codes[date.weekday()],
            day_index=date.weekday() + 1,
            opening_time=time(9, 0),
            closing_time=time(17, 0),
            is_closed=False,
        )
        ClinicSettings.objects.create(cln_id=clinic, cls_appointment_duration=30)

        vet_user = User.objects.create(
            usr_email='noscanvet@example.com',
            usr_password_hash='hashed',
            usr_role=UserRole.VETERINARIAN,
            usr_first_name='Vera',
            usr_last_name='Vet',
        )
        vet_user.set_password(PASSWORD)
        vet_user.save()
        vet = StaffProfile.objects.create(
            usr_id=vet_user, cln_id=clinic, stf_position=StaffPosition.VETERINARIAN,
        )

        appointment = Appointment.objects.create(
            cln_id=clinic,
            pet_id=self.pet,
            stf_id=vet,
            apt_type='CONSULTATION',
            apt_status=AppointmentStatus.COMPLETED,
            apt_scheduled_at=timezone.now(),
            apt_created_by=vet_user,
        )

        Consultation.objects.create(
            apt_id=appointment,
            stf_id=vet,
            con_diagnosis='Mange',
        )

        self.assertIsNone(Appointment.objects.get(apt_id=appointment.apt_id).apt_screening)

    def test_service_match_is_case_insensitive(self):
        screening = self._screening()
        self.assertTrue(ScreeningService.compare_with_diagnosis(screening, 'MANGE'))
        self.assertFalse(ScreeningService.compare_with_diagnosis(screening, ''))


class ScreeningStatsTests(TestCase):

    def setUp(self):
        self.date_owner_user = User.objects.create(
            usr_email=CLINIC_ADMIN_EMAIL, usr_password_hash='hashed',
            usr_role=UserRole.CLINIC_ADMIN, usr_first_name='Ada', usr_last_name='Admin',
        )
        self.date_owner_user.set_password(PASSWORD)
        self.date_owner_user.save()

        self.clinic = Clinic.objects.create(cln_name='Stats Clinic')
        self.other_clinic = Clinic.objects.create(cln_name='Other Stats Clinic')
        StaffProfile.objects.create(
            usr_id=self.date_owner_user,
            cln_id=self.clinic,
            stf_position=StaffPosition.CLINIC_ADMIN,
        )

        owner_user = User.objects.create(
            usr_email='statsowner@example.com', usr_password_hash='hashed',
            usr_role=UserRole.OWNER, usr_first_name='Olga', usr_last_name='Owner',
        )
        owner_user.set_password(PASSWORD)
        owner_user.save()
        owner = OwnerProfile.objects.create(usr_id=owner_user)
        self.pet = Pet.objects.create(own_id=owner, pet_name='Bella', pet_sex=Sex.FEMALE)

        self.other_owner_user = User.objects.create(
            usr_email='statsother@example.com', usr_password_hash='hashed',
            usr_role=UserRole.OWNER, usr_first_name='Omar', usr_last_name='Other',
        )
        self.other_owner_user.set_password(PASSWORD)
        self.other_owner_user.save()
        other_owner = OwnerProfile.objects.create(usr_id=self.other_owner_user)
        self.other_pet = Pet.objects.create(own_id=other_owner, pet_name='Zed', pet_sex=Sex.MALE)

        self.mange = Disease.objects.get(dis_code='MANGE')
        self.hotspot = Disease.objects.get(dis_code='HOTSPOT')

        self._make_screening(self.pet, self.mange, ScreeningStatus.PENDING_REVIEW)
        self._make_screening(self.pet, self.mange, ScreeningStatus.PENDING_REVIEW)
        self._make_screening(self.pet, self.hotspot, ScreeningStatus.REVIEWED)
        self._make_screening(self.other_pet, self.hotspot, ScreeningStatus.PENDING_REVIEW)

        self._link_to_clinic(self.pet, self.clinic)
        self._link_to_clinic(self.other_pet, self.other_clinic)

        self.receptionist_user = User.objects.create(
            usr_email=RECEPTIONIST_EMAIL, usr_password_hash='hashed',
            usr_role=UserRole.RECEPTIONIST, usr_first_name='Rita', usr_last_name='Desk',
        )
        self.receptionist_user.set_password(PASSWORD)
        self.receptionist_user.save()

    def _make_screening(self, pet, disease, status):
        return AiScreening.objects.create(
            pet_id=pet, dis_id=disease,
            ais_confidence=77, ais_model_version='test-1.0.0',
            ais_status=status,
        )

    def _link_to_clinic(self, pet, clinic):
        vet_user = User.objects.create(
            usr_email=f'vet-{pet.pet_name}@example.com'.lower(),
            usr_password_hash='hashed', usr_role=UserRole.VETERINARIAN,
            usr_first_name='V', usr_last_name='T',
        )
        vet_user.set_password(PASSWORD)
        vet_user.save()
        vet = StaffProfile.objects.create(
            usr_id=vet_user, cln_id=clinic, stf_position=StaffPosition.VETERINARIAN,
        )
        Appointment.objects.create(
            cln_id=clinic, pet_id=pet, stf_id=vet,
            apt_type='CONSULTATION', apt_status=AppointmentStatus.COMPLETED,
            apt_scheduled_at=timezone.now(),
            apt_created_by=vet_user,
        )

    def _auth(self, email):
        response = self.client.post(
            '/api/auth/login/',
            {'email': email, 'password': PASSWORD},
        )
        self.assertEqual(response.status_code, 200, response.data)
        return {'HTTP_AUTHORIZATION': f"Bearer {response.data['access']}"}

    def test_stats_returns_clinic_scoped_counts(self):
        response = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['screenings_pending_review'], 2)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 2, 'Hotspot': 1})

    def test_owner_cannot_read_stats(self):
        response = self.client.get('/api/screenings/stats/', **self._auth('statsowner@example.com'))
        self.assertEqual(response.status_code, 403)

    def test_receptionist_cannot_read_stats(self):
        response = self.client.get('/api/screenings/stats/', **self._auth(RECEPTIONIST_EMAIL))
        self.assertEqual(response.status_code, 403)

    def test_compared_screening_with_stale_pending_status_is_not_counted(self):
        AiScreening.objects.create(
            pet_id=self.pet,
            dis_id=self.mange,
            ais_confidence=77,
            ais_model_version='test-1.0.0',
            ais_status=ScreeningStatus.PENDING_REVIEW,
            ais_compared_at=timezone.now(),
            ais_compared_diagnosis='Mange',
            ais_is_correct=True,
        )

        response = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['screenings_pending_review'], 2)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 3, 'Hotspot': 1})

    def test_stats_scoped_to_admins_own_clinic(self):
        other_admin = User.objects.create(
            usr_email='statsadmin2@example.com', usr_password_hash='hashed',
            usr_role=UserRole.CLINIC_ADMIN, usr_first_name='Riva', usr_last_name='Rival',
        )
        other_admin.set_password(PASSWORD)
        other_admin.save()
        StaffProfile.objects.create(
            usr_id=other_admin,
            cln_id=self.other_clinic,
            stf_position=StaffPosition.CLINIC_ADMIN,
        )

        response = self.client.get(
            '/api/screenings/stats/', **self._auth('statsadmin2@example.com'),
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['screenings_pending_review'], 1)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        self.assertEqual(labels, {'Hotspot': 1})

    def _backdate(self, screening, when):
        AiScreening.objects.filter(pk=screening.pk).update(ais_created_at=when)

    def test_by_disease_window_excludes_screenings_before_date_from(self):
        older = AiScreening.objects.filter(
            dis_id=self.mange,
            ais_status=ScreeningStatus.PENDING_REVIEW,
        ).first()
        self._backdate(older, timezone.now() - timedelta(days=400))

        # No params keeps the all-time counts, including the backdated row.
        all_time = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))
        self.assertEqual(all_time.status_code, 200, all_time.data)
        labels = {row['label']: row['value'] for row in all_time.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 2, 'Hotspot': 1})

        date_from = timezone.localdate() - timedelta(days=30)
        response = self.client.get(
            f'/api/screenings/stats/?date_from={date_from.isoformat()}',
            **self._auth(CLINIC_ADMIN_EMAIL),
        )

        self.assertEqual(response.status_code, 200, response.data)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 1, 'Hotspot': 1})
        # Pending review is a work queue: never windowed.
        self.assertEqual(response.data['screenings_pending_review'], 2)

    def test_by_disease_window_uses_clinic_local_days(self):
        AiScreening.objects.all().update(
            ais_created_at=datetime(2024, 1, 15, 12, 0, tzinfo=MNL),
        )
        boundary = self._make_screening(self.pet, self.mange, ScreeningStatus.REVIEWED)
        self._backdate(boundary, datetime(2026, 11, 1, 0, 30, tzinfo=MNL))

        inside = self.client.get(
            '/api/screenings/stats/?date_from=2026-11-01&date_to=2026-11-01',
            **self._auth(CLINIC_ADMIN_EMAIL),
        )
        self.assertEqual(inside.status_code, 200, inside.data)
        labels = {row['label']: row['value'] for row in inside.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 1})
        self.assertEqual(inside.data['screenings_pending_review'], 2)

        outside = self.client.get(
            '/api/screenings/stats/?date_from=2026-10-31&date_to=2026-10-31',
            **self._auth(CLINIC_ADMIN_EMAIL),
        )
        self.assertEqual(outside.status_code, 200, outside.data)
        self.assertEqual(outside.data['screenings_by_disease'], [])
        self.assertEqual(outside.data['screenings_pending_review'], 2)

    def test_stats_rejects_malformed_and_reversed_window(self):
        malformed = self.client.get(
            '/api/screenings/stats/?date_from=01-01-2026',
            **self._auth(CLINIC_ADMIN_EMAIL),
        )
        self.assertEqual(malformed.status_code, 400)
        self.assertEqual(malformed.data['code'], 'VALIDATION_ERROR')

        reversed_range = self.client.get(
            '/api/screenings/stats/?date_from=2026-01-31&date_to=2026-01-01',
            **self._auth(CLINIC_ADMIN_EMAIL),
        )
        self.assertEqual(reversed_range.status_code, 400)
        self.assertEqual(reversed_range.data['code'], 'VALIDATION_ERROR')

    def _make_pet(self, name, owner_email):
        owner_user = User.objects.create(
            usr_email=owner_email, usr_password_hash='hashed',
            usr_role=UserRole.OWNER, usr_first_name='O', usr_last_name=name,
        )
        owner_user.set_password(PASSWORD)
        owner_user.save()
        owner = OwnerProfile.objects.create(usr_id=owner_user)
        return Pet.objects.create(own_id=owner, pet_name=name, pet_sex=Sex.MALE)

    def _add_appointment(self, pet, clinic, status=AppointmentStatus.COMPLETED):
        vet = StaffProfile.objects.filter(
            cln_id=clinic, stf_position=StaffPosition.VETERINARIAN,
        ).first()
        return Appointment.objects.create(
            cln_id=clinic, pet_id=pet, stf_id=vet,
            apt_type='CONSULTATION', apt_status=status,
            apt_scheduled_at=timezone.now(),
        )

    def test_screening_counted_once_regardless_of_appointment_count(self):
        self._add_appointment(self.pet, self.clinic)
        self._add_appointment(self.pet, self.clinic)

        response = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))

        self.assertEqual(response.status_code, 200, response.data)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 2, 'Hotspot': 1})
        self.assertEqual(response.data['screenings_pending_review'], 2)

    def test_pets_scoped_by_clinic_appointments(self):
        other_only = self._make_pet('Solo', 'statssolo@example.com')
        self._link_to_clinic(other_only, self.other_clinic)
        self._make_screening(other_only, self.mange, ScreeningStatus.PENDING_REVIEW)

        both = self._make_pet('Both', 'statsboth@example.com')
        self._link_to_clinic(both, self.clinic)
        self._add_appointment(both, self.other_clinic)
        self._make_screening(both, self.hotspot, ScreeningStatus.REVIEWED)

        here = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))
        self.assertEqual(here.status_code, 200, here.data)
        labels = {row['label']: row['value'] for row in here.data['screenings_by_disease']}
        # Solo's only appointment is elsewhere, so Solo never appears here;
        # Both has an appointment at this clinic and counts exactly once.
        self.assertEqual(labels, {'Mange': 2, 'Hotspot': 2})
        self.assertEqual(here.data['screenings_pending_review'], 2)

        there = ScreeningService.get_stats(clinic_id=str(self.other_clinic.cln_id))
        labels = {row['label']: row['value'] for row in there['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 1, 'Hotspot': 2})
        self.assertEqual(there['screenings_pending_review'], 2)

    def test_pet_without_clinic_appointment_is_excluded(self):
        stray = self._make_pet('Stray', 'statsstray@example.com')
        self._make_screening(stray, self.mange, ScreeningStatus.PENDING_REVIEW)

        response = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))

        self.assertEqual(response.status_code, 200, response.data)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        self.assertEqual(labels, {'Mange': 2, 'Hotspot': 1})
        self.assertEqual(response.data['screenings_pending_review'], 2)

    def test_pets_with_only_cancelled_or_no_show_appointments_are_excluded(self):
        fungal = Disease.objects.get(dis_code='FUNGAL')

        cancelled = self._make_pet('Canc', 'statscanc@example.com')
        self._add_appointment(cancelled, self.clinic, status=AppointmentStatus.CANCELLED)
        self._make_screening(cancelled, fungal, ScreeningStatus.PENDING_REVIEW)

        no_show = self._make_pet('NoShow', 'statsnoshow@example.com')
        self._add_appointment(no_show, self.clinic, status=AppointmentStatus.NO_SHOW)
        self._make_screening(no_show, fungal, ScreeningStatus.PENDING_REVIEW)

        mixed = self._make_pet('Mixed', 'statsmixed@example.com')
        self._add_appointment(mixed, self.clinic, status=AppointmentStatus.CANCELLED)
        self._add_appointment(mixed, self.clinic, status=AppointmentStatus.PENDING)
        self._make_screening(mixed, fungal, ScreeningStatus.PENDING_REVIEW)

        response = self.client.get('/api/screenings/stats/', **self._auth(CLINIC_ADMIN_EMAIL))

        self.assertEqual(response.status_code, 200, response.data)
        labels = {row['label']: row['value'] for row in response.data['screenings_by_disease']}
        # Cancelled-only and no-show-only pets never become clinic patients;
        # the mixed pet qualifies through its PENDING appointment.
        self.assertEqual(labels, {'Mange': 2, 'Hotspot': 1, 'Fungal': 1})
        self.assertEqual(response.data['screenings_pending_review'], 3)

    def test_stats_by_disease_matches_reports_for_same_window(self):
        tz = get_clinic_timezone(str(self.clinic.cln_id))
        date_to = datetime.now(tz).date()
        date_from = date_to - timedelta(days=29)
        start = timezone.make_aware(datetime.combine(date_from, time.min), tz)

        # A second appointment makes any join-based count double this pet's
        # screenings; both sides must still report them exactly once.
        self._add_appointment(self.pet, self.clinic)

        at_start = self._make_screening(self.pet, self.mange, ScreeningStatus.REVIEWED)
        self._backdate(at_start, start)
        before_start = self._make_screening(self.pet, self.hotspot, ScreeningStatus.REVIEWED)
        self._backdate(before_start, start - timedelta(seconds=1))

        cancelled = self._make_pet('ReconCanc', 'statsreconcancel@example.com')
        self._add_appointment(cancelled, self.clinic, status=AppointmentStatus.CANCELLED)
        self._make_screening(cancelled, self.mange, ScreeningStatus.PENDING_REVIEW)

        stats = ScreeningService.get_stats(
            clinic_id=str(self.clinic.cln_id),
            date_from=date_from, date_to=date_to,
        )
        reports = ReportService.get_screenings(
            str(self.clinic.cln_id), date_from, date_to,
        )

        stats_map = {row['label']: row['value'] for row in stats['screenings_by_disease']}
        reports_map = {row['disease']: row['count'] for row in reports['by_condition']}
        # In-window: the two setUp Mange plus the boundary Mange, plus Rex's
        # setUp Hotspot. The screening one second before the window and the
        # cancelled-only pet's screening count on neither side. (Stats pending
        # is all-time by design, so only the by-disease maps are compared.)
        expected = {'Mange': 3, 'Hotspot': 1}
        self.assertEqual(stats_map, expected)
        self.assertEqual(reports_map, expected)
        self.assertEqual(stats_map, reports_map)

import logging
import re
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Prefetch

from ai_screenings.claude_service import (
    IMAGE_SUITABILITY_SUITABLE,
    SCREENING_ELIGIBILITY_ELIGIBLE,
)
from ai_screenings.comparison import compare_analyses
from ai_screenings.image_service import store_screening_image
from ai_screenings.models import (
    AiScreening, ClaudeAnalysisStatus, Disease, ScreeningSource, ScreeningStatus,
)
from audit_log.models import AuditAction
from audit_log.services import AuditService
from appointments.models import Appointment, AppointmentStatus, AppointmentType

logger = logging.getLogger(__name__)


def _audit(**kwargs):
    try:
        AuditService.log(**kwargs)
    except Exception as e:
        logger.warning('Audit log failed: %s', e)


class UnknownDiseaseError(Exception):
    pass


def _normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', (text or '').strip().lower())


class ScreeningService:

    @staticmethod
    def _consultation_appointments():
        # The appointment FK is the visit history. con_id on a screening is
        # comparison metadata and may change when a follow-up reuses the scan.
        return Appointment.objects.filter(
            apt_deleted_at__isnull=True,
            consultation__isnull=False,
            pet_id_id=F('apt_screening__pet_id_id'),
        ).select_related('consultation__stf_id__usr_id').order_by(
            '-consultation__con_created_at', '-consultation__con_id',
        )

    @staticmethod
    def with_consultation_links(queryset):
        return queryset.prefetch_related(Prefetch(
            'appointments',
            queryset=ScreeningService._consultation_appointments(),
            to_attr='linked_consultation_appointments',
        ))

    @staticmethod
    def linked_consultations(screening: AiScreening) -> list[dict]:
        """At most two links per scan: the original visit plus a finished follow-up.

        Follow-up visits reuse the same scan, so a scan can accumulate several
        consultations. Only the earliest (original) visit is always linked; a
        follow-up is exposed only once its appointment is COMPLETED, so an
        unfinished follow-up is never linked.
        """
        appointments = getattr(screening, 'linked_consultation_appointments', None)
        if appointments is None:
            appointments = ScreeningService._consultation_appointments().filter(
                apt_screening=screening,
            )
        appointments = list(appointments)
        if not appointments:
            return []

        # Ordered newest-first by consultation date, so the last entry is the
        # earliest (original) visit.
        original = appointments[-1].consultation
        links = [{'kind': 'ORIGINAL', 'consultation': original}]

        follow_up = next(
            (
                appointment.consultation
                for appointment in appointments
                if appointment.apt_type == AppointmentType.FOLLOW_UP
                and appointment.apt_status == AppointmentStatus.COMPLETED
            ),
            None,
        )
        if follow_up is not None and follow_up.pk != original.pk:
            links.append({'kind': 'FOLLOW_UP', 'consultation': follow_up})

        return links

    @staticmethod
    def get_for_owner(screening_id, owner_profile):
        return ScreeningService.with_consultation_links(
            AiScreening.objects.filter(
                ais_id=screening_id,
                pet_id__own_id=owner_profile,
            ).select_related('dis_id', 'pet_id').prefetch_related('images'),
        ).first()

    @staticmethod
    def resolve_disease(prediction: str) -> Disease:
        disease = Disease.objects.filter(dis_code__iexact=prediction).first()
        if disease is None:
            disease = Disease.objects.filter(dis_name__iexact=prediction).first()
        if disease is None:
            raise UnknownDiseaseError(f'Unknown disease label: {prediction}')
        return disease

    @staticmethod
    def create_device_screening(pet, user, prediction, confidence, model_version,
                                inference_time_ms=None, device=None) -> AiScreening:
        return ScreeningService.create_screening(
            pet=pet,
            user=user,
            prediction=prediction,
            confidence=confidence,
            model_version=model_version,
            inference_time_ms=inference_time_ms,
            device=device,
        )

    @staticmethod
    @transaction.atomic
    def create_screening(pet, user, prediction, confidence, model_version,
                         inference_time_ms=None, device=None,
                         claude_payload=None, image=None,
                         symptom_answers=None,
                         images=None, claude_payloads=None,
                         image_scores=None, aggregated_scores=None,
                         image_count=None, valid_image_count=None) -> AiScreening:
        """Persist one screening with its photo(s) and both AI outputs.

        The on-device prediction and the Claude result are stored separately.
        The cross-analysis is a deterministic comparison only; it does not
        change either result or produce a combined probability.
        `symptom_answers` is supplementary display data only and never
        influences the prediction, confidence, status, or cross-analysis.

        Multi-image sessions pass `images`/`claude_payloads` lists (aligned,
        cover first) plus the per-image scores and the consolidated
        aggregates; the legacy `image`/`claude_payload` single-image keywords
        remain supported. Every uploaded photo must carry an approved Claude
        validation — never a subset.
        """
        if images is None:
            images = [image] if image is not None else []
        if claude_payloads is None:
            claude_payloads = (
                [claude_payload] if claude_payload is not None else [None] * len(images)
            )
        if len(claude_payloads) != len(images):
            raise ValueError('Each uploaded image requires its Claude validation result.')

        if images:
            for payload in claude_payloads:
                result = (
                    payload.get('result')
                    if isinstance(payload, dict) else None
                )
                if (
                    not isinstance(payload, dict)
                    or payload.get('status') != ClaudeAnalysisStatus.OK
                    or not isinstance(result, dict)
                    or result.get('image_suitability') != IMAGE_SUITABILITY_SUITABLE
                    or result.get('screening_eligibility') != SCREENING_ELIGIBILITY_ELIGIBLE
                ):
                    raise ValueError(
                        'Image screening requires an approved Claude validation.',
                    )

        try:
            disease = ScreeningService.resolve_disease(prediction)
        except UnknownDiseaseError:
            raise ValueError(f'Unknown disease label: {prediction}')

        cover_payload = claude_payloads[0] if claude_payloads else None
        claude_status = ClaudeAnalysisStatus.NOT_REQUESTED
        claude_model = None
        claude_result = None
        claude_analyzed_at = None
        claude_latency_ms = None
        claude_input_tokens = None
        claude_output_tokens = None
        if cover_payload:
            claude_status = cover_payload['status']
            claude_model = cover_payload.get('model')
            claude_result = (
                cover_payload.get('result')
                if claude_status == ClaudeAnalysisStatus.OK else None
            )
            claude_analyzed_at = cover_payload.get('analyzed_at')
            claude_latency_ms = cover_payload.get('latency_ms')
            claude_input_tokens = cover_payload.get('input_tokens')
            claude_output_tokens = cover_payload.get('output_tokens')

        cross_status, cross_summary = compare_analyses(
            disease.dis_code, disease.dis_name, claude_status, claude_result,
        )

        screening = AiScreening.objects.create(
            pet_id=pet,
            dis_id=disease,
            usr_id=user,
            ais_confidence=Decimal(str(confidence)),
            ais_model_version=model_version,
            ais_inference_time_ms=inference_time_ms,
            ais_device=device,
            ais_status=ScreeningStatus.PENDING_REVIEW,
            ais_source=ScreeningSource.DEVICE,
            ais_claude_status=claude_status,
            ais_claude_model=claude_model,
            ais_claude_result=claude_result,
            ais_claude_analyzed_at=claude_analyzed_at,
            ais_claude_latency_ms=claude_latency_ms,
            ais_claude_input_tokens=claude_input_tokens,
            ais_claude_output_tokens=claude_output_tokens,
            ais_cross_analysis_status=cross_status,
            ais_cross_analysis_summary=cross_summary,
            ais_symptom_answers=symptom_answers,
            ais_aggregated_scores=aggregated_scores,
            ais_image_count=image_count,
            ais_valid_image_count=valid_image_count,
        )

        for order, image_data in enumerate(images):
            payload = claude_payloads[order]
            store_screening_image(
                screening,
                image_data,
                order=order,
                scores=(
                    image_scores[order]
                    if image_scores is not None and order < len(image_scores)
                    else None
                ),
                claude_result=(
                    payload.get('result')
                    if isinstance(payload, dict)
                    and payload.get('status') == ClaudeAnalysisStatus.OK
                    else None
                ),
            )

        _audit(
            user_id=str(user.usr_id),
            action=AuditAction.AI_SCREENING,
            module='ai_screenings',
            table_name='AI_SCREENING',
            record_id=str(screening.ais_id),
            description=f'On-device AI screening created for pet {pet.pet_name}',
            new_values={
                'pet_id': str(pet.pet_id),
                'disease': disease.dis_name,
                'confidence': str(confidence),
                'model_version': model_version,
                'source': ScreeningSource.DEVICE,
                'claude_status': claude_status,
                'cross_analysis_status': cross_status,
                'has_image': bool(images),
                'image_count': image_count,
                'valid_image_count': valid_image_count,
            },
        )

        return screening

    @staticmethod
    def compare_with_diagnosis(screening: AiScreening, diagnosis: str) -> bool:
        """AI never diagnoses; this only records whether the prediction matches
        the veterinarian's diagnosis, for later model retraining."""
        predicted = _normalize(screening.dis_id.dis_name)
        if not predicted or not _normalize(diagnosis):
            return False
        return predicted in _normalize(diagnosis)

    @staticmethod
    def record_comparison(screening: AiScreening, diagnosis: str, consultation=None) -> None:
        from django.utils import timezone

        screening.ais_is_correct = ScreeningService.compare_with_diagnosis(screening, diagnosis)
        screening.ais_compared_diagnosis = diagnosis
        screening.ais_compared_at = timezone.now()
        if consultation is not None:
            screening.con_id = consultation
        screening.save(update_fields=['ais_is_correct', 'ais_compared_diagnosis', 'ais_compared_at', 'con_id'])

    @staticmethod
    def get_stats(clinic_id, *, date_from=None, date_to=None) -> dict:
        from datetime import datetime, time, timedelta

        from django.db.models import Count
        from django.utils import timezone

        from appointments.services import (
            clinic_patient_appointment_exists,
            get_clinic_timezone,
        )

        # Semi-join scope: pets that are clinic patients under the canonical
        # rule (non-deleted, never CANCELLED/NO_SHOW). Never a fan-out join,
        # so every screening is counted exactly once per clinic.
        clinic_screenings = AiScreening.objects.filter(
            clinic_patient_appointment_exists(clinic_id),
        )

        # The status field is never transitioned after comparison; reviewed is
        # derived from ais_compared_at. Mirror the appointment detail badge:
        # reviewed = compared_at set OR status != PENDING_REVIEW.
        # Pending review is a work queue: always all-time, never windowed.
        pending = clinic_screenings.filter(
            ais_status=ScreeningStatus.PENDING_REVIEW,
            ais_compared_at__isnull=True,
        ).count()

        # Only the by-disease breakdown honours the optional date window, in
        # the clinic's local days (same rule as the reports endpoints).
        by_disease_qs = clinic_screenings
        if date_from or date_to:
            tz = get_clinic_timezone(clinic_id)
            if date_from:
                start = timezone.make_aware(datetime.combine(date_from, time.min), tz)
                by_disease_qs = by_disease_qs.filter(ais_created_at__gte=start)
            if date_to:
                end_exclusive = timezone.make_aware(
                    datetime.combine(date_to + timedelta(days=1), time.min), tz,
                )
                by_disease_qs = by_disease_qs.filter(ais_created_at__lt=end_exclusive)

        by_disease = list(
            by_disease_qs.values('dis_id__dis_name')
            .annotate(value=Count('ais_id'))
            .order_by('-value')
            .values('dis_id__dis_name', 'value')
        )

        return {
            'screenings_pending_review': pending,
            'screenings_by_disease': [
                {'label': row['dis_id__dis_name'], 'value': row['value']}
                for row in by_disease
            ],
        }

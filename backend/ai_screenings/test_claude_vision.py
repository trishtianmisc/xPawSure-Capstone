import base64
import hashlib
import io
import json
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework import status

from ai_screenings.claude_service import (
    FINDINGS_TOOL,
    SCREENING_MESSAGES,
    TOOL_NAME,
    MalformedClaudeResponse,
    USER_PROMPT,
    ClaudeVisionOutcome,
    ClaudeVisionService,
    _normalize_result,
)
from ai_screenings.claude_token import ClaudeTokenError, issue_claude_token, read_claude_token
from ai_screenings.comparison import compare_analyses
from ai_screenings.image_service import (
    InvalidScreeningImage,
    read_screening_image,
)
from ai_screenings.models import (
    AiScreening, AiScreeningImage, ClaudeAnalysisStatus, CrossAnalysisStatus,
)
from ai_screenings.tests import (
    OWNER_EMAIL, RECEPTIONIST_EMAIL, OwnerScreeningBase,
)


def image_bytes(fmt='JPEG', size=(64, 64), color=(180, 80, 80)):
    buffer = io.BytesIO()
    Image.new('RGB', size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def upload_from_bytes(content, content_type='image/jpeg', name='skin.jpg'):
    return SimpleUploadedFile(name, content, content_type=content_type)


def image_upload(fmt='JPEG', content_type='image/jpeg', name='skin.jpg'):
    return upload_from_bytes(image_bytes(fmt=fmt), content_type=content_type, name=name)


def tool_input(**overrides):
    data = {
        'image_suitability': 'SUITABLE',
        'screening_eligibility': 'ELIGIBLE',
        'dog_present': True,
        'skin_area_visible': True,
        'subject_scale': 'CLOSE_UP',
        'lesion_visibility': 'CLEAR',
        'abnormality_visible': True,
        'visible_features': ['Red patches', 'Thinning hair around the muzzle'],
        'image_quality': {
            'adequate': True,
            'observations': ['The affected area is in focus and well lit'],
        },
        'comparison_label': 'MANGE',
        'other_possibilities': ['ALLERGIC_DERMATITIS'],
        'unclear': False,
        'rationale': 'The visible crusting is closest to the mange pattern.',
        'vet_recommendation': 'Have a veterinarian examine the skin in person.',
    }
    data.update(overrides)
    return data


def outcome(status=ClaudeAnalysisStatus.OK, result=None, model='test-claude-model'):
    return ClaudeVisionOutcome(
        status=status,
        model=model,
        analyzed_at=timezone.now(),
        result=_normalize_result(tool_input()) if result is None and status == ClaudeAnalysisStatus.OK else result,
        latency_ms=250,
        input_tokens=120,
        output_tokens=80,
    )


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {}

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeAnthropicResponse(FakeResponse):
    def __init__(self, tool_data=None, status_code=200, usage=None):
        super().__init__(
            status_code=status_code,
            body={
                'content': [
                    {
                        'type': 'tool_use',
                        'name': TOOL_NAME,
                        'input': tool_data if tool_data is not None else tool_input(),
                    },
                ],
                'usage': usage or {'input_tokens': 321, 'output_tokens': 123},
            },
        )


class ClaudeVisionServiceTests(OwnerScreeningBase):

    def setUp(self):
        super().setUp()
        self.image = read_screening_image(image_upload())

    @override_settings(ANTHROPIC_API_KEY='')
    @patch('ai_screenings.claude_service.requests.post')
    def test_missing_api_key_skips_request(self, mock_post):
        result = ClaudeVisionService.analyze(self.image)
        self.assertEqual(result.status, ClaudeAnalysisStatus.NOT_CONFIGURED)
        self.assertIsNone(result.result)
        mock_post.assert_not_called()

    @override_settings(
        ANTHROPIC_API_KEY='test-key', ANTHROPIC_MODEL='test-model',
        ANTHROPIC_API_VERSION='2023-06-01',
    )
    @patch('ai_screenings.claude_service.requests.post')
    def test_success_parses_structured_findings_and_usage(self, mock_post):
        mock_post.return_value = FakeAnthropicResponse()

        result = ClaudeVisionService.analyze(self.image)

        self.assertEqual(result.status, ClaudeAnalysisStatus.OK)
        self.assertEqual(result.input_tokens, 321)
        self.assertEqual(result.output_tokens, 123)
        self.assertEqual(result.result['image_suitability'], 'SUITABLE')
        self.assertEqual(result.result['screening_eligibility'], 'ELIGIBLE')
        self.assertIn('screening_message', result.result)
        self.assertEqual(
            result.result['condition_assessment']['closest_match'], 'MANGE',
        )
        self.assertEqual(result.result['visible_features'], [
            'Red patches', 'Thinning hair around the muzzle',
        ])
        self.assertNotIn('possible_interpretations', result.result)
        self.assertNotIn('limitations', result.result)
        self.assertNotIn('confidence', result.result)
        self.assertNotIn('combined', result.result)

        properties = FINDINGS_TOOL['input_schema']['properties']
        self.assertNotIn('possible_interpretations', properties)
        self.assertNotIn('limitations', properties)
        self.assertEqual(properties['visible_features']['type'], 'array')
        self.assertEqual(properties['visible_features']['items'], {'type': 'string'})

        call_kwargs = mock_post.call_args.kwargs
        self.assertEqual(call_kwargs['headers']['x-api-key'], 'test-key')
        self.assertEqual(call_kwargs['headers']['anthropic-version'], '2023-06-01')
        payload = call_kwargs['json']
        self.assertEqual(payload['model'], 'test-model')
        self.assertIn(
            'NOT_DOG_SKIN only when no dog is visible', USER_PROMPT,
        )
        self.assertIn('covered by fur', USER_PROMPT)
        self.assertIn(
            'NO_VISIBLE_LESIONS only when canine skin is clearly visible',
            USER_PROMPT,
        )
        suitability_description = payload['tools'][0]['input_schema']['properties'][
            'image_suitability'
        ]['description']
        self.assertIn(
            'NOT_DOG_SKIN only when no dog is visible', suitability_description,
        )
        self.assertIn('obscured by fur', suitability_description)
        image_block = payload['messages'][0]['content'][0]
        self.assertEqual(image_block['type'], 'image')
        self.assertEqual(image_block['source']['media_type'], 'image/jpeg')
        self.assertEqual(
            base64.b64decode(image_block['source']['data']), self.image.content,
        )

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_timeout_returns_timeout_status(self, mock_post):
        import requests

        mock_post.side_effect = requests.Timeout('slow')
        result = ClaudeVisionService.analyze(self.image)
        self.assertEqual(result.status, ClaudeAnalysisStatus.TIMEOUT)

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_provider_429_quota_is_distinguished_from_rate_limit(self, mock_post):
        mock_post.return_value = FakeResponse(
            429, {'error': {'type': 'billing_error', 'message': 'credit balance'}},
        )
        result = ClaudeVisionService.analyze(self.image)
        self.assertEqual(result.status, ClaudeAnalysisStatus.QUOTA_EXHAUSTED)

        mock_post.return_value = FakeResponse(
            429, {'error': {'type': 'rate_limit_error', 'message': 'slow down'}},
        )
        result = ClaudeVisionService.analyze(self.image)
        self.assertEqual(result.status, ClaudeAnalysisStatus.RATE_LIMITED)

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_provider_errors_and_bad_key(self, mock_post):
        mock_post.return_value = FakeResponse(500, {})
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.PROVIDER_ERROR,
        )

        # A key that exists but Anthropic rejects is a provider/credentials
        # failure with an explicit message — never NOT_CONFIGURED.
        for http_status in (401, 403):
            with self.subTest(http_status=http_status):
                mock_post.return_value = FakeResponse(http_status, {})
                outcome = ClaudeVisionService.analyze(self.image)
                self.assertEqual(outcome.status, ClaudeAnalysisStatus.PROVIDER_ERROR)
                self.assertIn("rejected the server's API key", outcome.detail)
                self.assertNotIn('not configured', outcome.detail.lower())
                self.assertEqual(
                    outcome.as_response()['detail'], outcome.detail,
                )

        mock_post.return_value = FakeResponse(529, {})
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.RATE_LIMITED,
        )

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_malformed_json_and_missing_tool_are_rejected(self, mock_post):
        mock_post.return_value = FakeResponse(200, ValueError('not json'))
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.MALFORMED_RESPONSE,
        )

        mock_post.return_value = FakeResponse(200, {'content': []})
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.MALFORMED_RESPONSE,
        )

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_invalid_structured_fields_are_rejected(self, mock_post):
        mock_post.return_value = FakeAnthropicResponse(
            tool_data=tool_input(comparison_label='DIAGNOSIS'),
        )
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.MALFORMED_RESPONSE,
        )

        mock_post.return_value = FakeAnthropicResponse(
            tool_data=tool_input(
                image_suitability='NO_VISIBLE_LESIONS',
                screening_eligibility='ELIGIBLE',
            ),
        )
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.MALFORMED_RESPONSE,
        )

        mock_post.return_value = FakeAnthropicResponse(
            tool_data=tool_input(visible_features=[{'text': 'Red patches'}]),
        )
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.MALFORMED_RESPONSE,
        )

        mock_post.return_value = FakeAnthropicResponse(
            tool_data=tool_input(comparison_label='OTHER'),
        )
        self.assertEqual(
            ClaudeVisionService.analyze(self.image).status,
            ClaudeAnalysisStatus.MALFORMED_RESPONSE,
        )

    def test_non_eligible_gate_statuses_are_normalized(self):
        cases = (
            ('POOR_QUALITY', False, 'UNCLEAR', True, 'too blurry or dark'),
            ('NOT_DOG_SKIN', True, 'UNCLEAR', True, 'No dog is visible'),
            ('SKIN_NOT_VISIBLE', True, 'UNCLEAR', True, 'too far away'),
            ('NO_VISIBLE_LESIONS', True, 'UNCLEAR', True, 'No visible skin concerns'),
            ('WOUND_OR_INJURY', True, 'OTHER', False, 'wound or injury'),
            ('UNCERTAIN', True, 'UNCLEAR', True, 'A dog is visible, but its skin cannot be assessed'),
        )

        for suitability, adequate, label, unclear, phrase in cases:
            with self.subTest(suitability=suitability):
                normalized = _normalize_result(tool_input(
                    image_suitability=suitability,
                    screening_eligibility='NOT_ELIGIBLE',
                    image_quality={
                        'adequate': adequate,
                        'observations': ['Visible features are described.'],
                    },
                    comparison_label=label,
                    unclear=unclear,
                    abnormality_visible=(
                        False if suitability == 'NO_VISIBLE_LESIONS' else True
                    ),
                ))
                self.assertEqual(normalized['image_suitability'], suitability)
                self.assertEqual(normalized['screening_eligibility'], 'NOT_ELIGIBLE')
                self.assertIn(phrase, normalized['screening_message'])
                self.assertNotIn('possible_interpretations', normalized)
                self.assertNotIn('limitations', normalized)
                if suitability == 'NO_VISIBLE_LESIONS':
                    self.assertIn('does not rule out', normalized['screening_message'])
                if suitability == 'WOUND_OR_INJURY':
                    self.assertNotIn('healthy', normalized['screening_message'].lower())
                for feature in normalized['visible_features']:
                    self.assertIsInstance(feature, str)

    def test_suitable_without_dog_is_downgraded_to_not_dog_skin(self):
        # Whatever Claude claims, a photo without a dog can never stay SUITABLE.
        normalized = _normalize_result(tool_input(dog_present=False))
        self.assertEqual(normalized['image_suitability'], 'NOT_DOG_SKIN')
        self.assertEqual(normalized['screening_eligibility'], 'NOT_ELIGIBLE')
        self.assertEqual(
            normalized['condition_assessment']['closest_match'], 'UNCLEAR',
        )
        self.assertTrue(normalized['condition_assessment']['unclear'])
        self.assertEqual(
            normalized['condition_assessment']['other_possibilities'], [],
        )
        self.assertIn('No dog is visible', normalized['screening_message'])

    def test_suitable_without_visible_skin_is_downgraded(self):
        normalized = _normalize_result(tool_input(skin_area_visible=False))
        self.assertEqual(normalized['image_suitability'], 'SKIN_NOT_VISIBLE')
        self.assertEqual(normalized['screening_eligibility'], 'NOT_ELIGIBLE')
        self.assertIn('too far away', normalized['screening_message'])

    def test_suitable_without_visible_abnormality_is_downgraded(self):
        # Normal-looking skin can never stay SUITABLE, even when Claude
        # claimed SUITABLE and ELIGIBLE.
        normalized = _normalize_result(tool_input(abnormality_visible=False))
        self.assertEqual(normalized['image_suitability'], 'NO_VISIBLE_LESIONS')
        self.assertEqual(normalized['screening_eligibility'], 'NOT_ELIGIBLE')
        self.assertFalse(normalized['abnormality_visible'])
        self.assertIn('No visible skin concerns', normalized['screening_message'])

    def test_suitable_with_far_away_subject_is_downgraded(self):
        normalized = _normalize_result(tool_input(subject_scale='FAR_AWAY'))
        self.assertEqual(normalized['image_suitability'], 'SKIN_NOT_VISIBLE')
        self.assertEqual(normalized['screening_eligibility'], 'NOT_ELIGIBLE')
        self.assertEqual(normalized['subject_scale'], 'FAR_AWAY')
        self.assertIn('too far away', normalized['screening_message'])

    def test_no_visible_lesions_with_far_away_subject_is_downgraded(self):
        normalized = _normalize_result(tool_input(
            image_suitability='NO_VISIBLE_LESIONS',
            screening_eligibility='NOT_ELIGIBLE',
            abnormality_visible=False,
            comparison_label='UNCLEAR',
            unclear=True,
            subject_scale='FAR_AWAY',
        ))
        self.assertEqual(normalized['image_suitability'], 'SKIN_NOT_VISIBLE')
        self.assertEqual(normalized['screening_eligibility'], 'NOT_ELIGIBLE')
        self.assertEqual(normalized['subject_scale'], 'FAR_AWAY')

    def test_suitable_with_none_or_subtle_lesion_is_downgraded(self):
        for visibility in ('NONE', 'SUBTLE'):
            with self.subTest(visibility=visibility):
                normalized = _normalize_result(
                    tool_input(lesion_visibility=visibility),
                )
                self.assertEqual(
                    normalized['image_suitability'], 'NO_VISIBLE_LESIONS',
                )
                self.assertEqual(
                    normalized['screening_eligibility'], 'NOT_ELIGIBLE',
                )
                self.assertEqual(
                    normalized['lesion_visibility'], visibility,
                )

    def test_missing_lesion_visibility_fails_closed(self):
        data = tool_input()
        del data['lesion_visibility']
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(data)

    def test_non_enum_lesion_visibility_fails_closed(self):
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(lesion_visibility='MAYBE'))
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(lesion_visibility=None))

    def test_missing_subject_scale_fails_closed(self):
        data = tool_input()
        del data['subject_scale']
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(data)

    def test_non_enum_subject_scale_fails_closed(self):
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(subject_scale='TOO_CLOSE'))
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(subject_scale=None))

    def test_missing_dog_fact_fails_closed(self):
        data = tool_input()
        del data['dog_present']
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(data)

    def test_missing_skin_visibility_fact_fails_closed(self):
        data = tool_input()
        del data['skin_area_visible']
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(data)

    def test_non_boolean_dog_facts_fail_closed(self):
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(dog_present='yes'))
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(skin_area_visible=None))

    def test_missing_abnormality_fact_fails_closed(self):
        data = tool_input()
        del data['abnormality_visible']
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(data)

    def test_non_boolean_abnormality_fact_fails_closed(self):
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(abnormality_visible='false'))
        with self.assertRaises(MalformedClaudeResponse):
            _normalize_result(tool_input(abnormality_visible=1))

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_analyze_with_missing_facts_returns_malformed(self, mock_post):
        data = tool_input()
        del data['dog_present']
        mock_post.return_value = FakeAnthropicResponse(tool_data=data)
        outcome_value = ClaudeVisionService.analyze(self.image)
        self.assertEqual(outcome_value.status, ClaudeAnalysisStatus.MALFORMED_RESPONSE)
        self.assertIsNone(outcome_value.result)

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_analyze_with_missing_abnormality_fact_returns_malformed(self, mock_post):
        data = tool_input()
        del data['abnormality_visible']
        mock_post.return_value = FakeAnthropicResponse(tool_data=data)
        outcome_value = ClaudeVisionService.analyze(self.image)
        self.assertEqual(outcome_value.status, ClaudeAnalysisStatus.MALFORMED_RESPONSE)
        self.assertIsNone(outcome_value.result)

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_analyze_with_missing_subject_scale_returns_malformed(self, mock_post):
        data = tool_input()
        del data['subject_scale']
        mock_post.return_value = FakeAnthropicResponse(tool_data=data)
        outcome_value = ClaudeVisionService.analyze(self.image)
        self.assertEqual(outcome_value.status, ClaudeAnalysisStatus.MALFORMED_RESPONSE)
        self.assertIsNone(outcome_value.result)

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_analyze_with_missing_lesion_visibility_returns_malformed(self, mock_post):
        data = tool_input()
        del data['lesion_visibility']
        mock_post.return_value = FakeAnthropicResponse(tool_data=data)
        outcome_value = ClaudeVisionService.analyze(self.image)
        self.assertEqual(outcome_value.status, ClaudeAnalysisStatus.MALFORMED_RESPONSE)
        self.assertIsNone(outcome_value.result)

    def test_screening_messages_match_the_spec_reasons(self):
        self.assertEqual(
            SCREENING_MESSAGES['SUITABLE'],
            'Dog detected and affected skin area is sufficiently visible.',
        )
        self.assertEqual(
            SCREENING_MESSAGES['NOT_DOG_SKIN'],
            'No dog is visible in this photo. Please upload a photo that clearly '
            'shows your dog.',
        )
        self.assertEqual(
            SCREENING_MESSAGES['SKIN_NOT_VISIBLE'],
            'The dog is too far away or the affected skin area is not clearly '
            'visible. Move closer to capture the affected area.',
        )
        self.assertEqual(
            SCREENING_MESSAGES['POOR_QUALITY'],
            'The image is too blurry or dark. Please take another photo with '
            'better lighting and focus.',
        )

    def test_findings_tool_requires_dog_and_skin_facts(self):
        required = FINDINGS_TOOL['input_schema']['required']
        self.assertIn('dog_present', required)
        self.assertIn('skin_area_visible', required)
        self.assertIn('subject_scale', required)
        self.assertIn('lesion_visibility', required)
        self.assertIn('abnormality_visible', required)
        properties = FINDINGS_TOOL['input_schema']['properties']
        self.assertEqual(properties['dog_present']['type'], 'boolean')
        self.assertEqual(properties['skin_area_visible']['type'], 'boolean')
        self.assertEqual(properties['abnormality_visible']['type'], 'boolean')
        self.assertEqual(properties['subject_scale']['type'], 'string')
        self.assertEqual(
            properties['subject_scale']['enum'],
            ['CLOSE_UP', 'MID_RANGE', 'FAR_AWAY'],
        )
        self.assertEqual(properties['lesion_visibility']['type'], 'string')
        self.assertEqual(
            properties['lesion_visibility']['enum'],
            ['NONE', 'SUBTLE', 'CLEAR'],
        )
        self.assertIn(
            'SKIN_NOT_VISIBLE', properties['image_suitability']['enum'],
        )

    @override_settings(ANTHROPIC_API_KEY='test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_prompt_enforces_ordered_dog_skin_framing_quality_gates(self, mock_post):
        mock_post.return_value = FakeAnthropicResponse()
        ClaudeVisionService.analyze(self.image)
        payload = mock_post.call_args.kwargs['json']
        prompt_text = (
            payload['system'] + ' '
            + payload['messages'][0]['content'][1]['text']
        )
        for phrase in (
            'rooms, floors, furniture',
            'too far away',
            'lighting, focus',
            'dog_present',
            'skin_area_visible',
            'subject_scale',
            'lesion_visibility',
            'FAR_AWAY',
            'NONE',
            'SUBTLE',
            'CLEAR',
            'pinpoint red or brown dot',
            'nipple or areola',
            'yellowish or greenish fur staining',
            'diffuse pink',
            'obvious at a glance',
            'whole uploaded frame',
            'abnormality_visible',
            'healthy-looking',
            'NO_VISIBLE_LESIONS',
            'NOT_DOG_SKIN',
            'SKIN_NOT_VISIBLE',
            'POOR_QUALITY',
        ):
            self.assertIn(phrase, prompt_text)
    def test_no_visible_lesions_requires_adequate_skin_visibility(self):
        with self.assertRaisesRegex(
            MalformedClaudeResponse,
            'NO_VISIBLE_LESIONS requires clearly visible skin',
        ):
            _normalize_result(tool_input(
                image_suitability='NO_VISIBLE_LESIONS',
                screening_eligibility='NOT_ELIGIBLE',
                image_quality={
                    'adequate': False,
                    'observations': ['Fur obscures the skin.'],
                },
                comparison_label='UNCLEAR',
                unclear=True,
            ))

    @override_settings(ANTHROPIC_API_KEY='secret-test-key')
    @patch('ai_screenings.claude_service.requests.post')
    def test_logs_never_contain_key_or_image_payload(self, mock_post):
        mock_post.return_value = FakeAnthropicResponse()
        with self.assertLogs('ai_screenings.claude_service', level='INFO') as captured:
            ClaudeVisionService.analyze(self.image)

        output = '\n'.join(captured.output)
        self.assertIn('status=OK', output)
        self.assertNotIn('secret-test-key', output)
        self.assertNotIn(
            base64.b64encode(self.image.content).decode('ascii'), output,
        )


class ClaudeTokenTests(OwnerScreeningBase):

    def test_round_trip_binds_user_image_and_result(self):
        token = issue_claude_token(
            user_id=self.owner_user.usr_id,
            image_sha256='abc123',
            outcome=outcome(),
        )
        payload = read_claude_token(
            token, user_id=self.owner_user.usr_id, image_sha256='abc123',
        )
        self.assertEqual(payload['status'], ClaudeAnalysisStatus.OK)
        self.assertEqual(
            payload['result']['condition_assessment']['closest_match'], 'MANGE',
        )
        self.assertTrue(payload['result']['abnormality_visible'])
        self.assertEqual(payload['result']['subject_scale'], 'CLOSE_UP')
        self.assertEqual(payload['result']['lesion_visibility'], 'CLEAR')
        self.assertIsNotNone(payload['analyzed_at'].tzinfo)

    def test_wrong_user_or_image_is_rejected(self):
        token = issue_claude_token(
            user_id=self.owner_user.usr_id,
            image_sha256='abc123',
            outcome=outcome(),
        )
        with self.assertRaises(ClaudeTokenError):
            read_claude_token(
                token, user_id=self.other_user.usr_id, image_sha256='abc123',
            )
        with self.assertRaises(ClaudeTokenError):
            read_claude_token(
                token, user_id=self.owner_user.usr_id, image_sha256='different',
            )

    def test_expired_or_garbage_token_is_rejected(self):
        token = issue_claude_token(
            user_id=self.owner_user.usr_id,
            image_sha256='abc123',
            outcome=outcome(),
        )
        with override_settings(SCREENING_CLAUDE_TOKEN_MAX_AGE=-1):
            with self.assertRaises(ClaudeTokenError):
                read_claude_token(
                    token, user_id=self.owner_user.usr_id, image_sha256='abc123',
                )
        with self.assertRaises(ClaudeTokenError):
            read_claude_token(
                'not-a-token', user_id=self.owner_user.usr_id, image_sha256='abc123',
            )

    def test_failure_outcome_has_no_result(self):
        token = issue_claude_token(
            user_id=self.owner_user.usr_id,
            image_sha256='abc123',
            outcome=outcome(status=ClaudeAnalysisStatus.TIMEOUT, result=None),
        )
        payload = read_claude_token(
            token, user_id=self.owner_user.usr_id, image_sha256='abc123',
        )
        self.assertEqual(payload['status'], ClaudeAnalysisStatus.TIMEOUT)
        self.assertIsNone(payload['result'])


class ComparisonTests(OwnerScreeningBase):

    def test_matching_category_is_compatible_but_not_confirmation(self):
        status, summary = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.OK,
            _normalize_result(tool_input()),
        )
        self.assertEqual(status, CrossAnalysisStatus.COMPATIBLE)
        self.assertIn('does not confirm a diagnosis', summary)

    def test_different_category_is_different(self):
        status, summary = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.OK,
            _normalize_result(tool_input(comparison_label='FUNGAL')),
        )
        self.assertEqual(status, CrossAnalysisStatus.DIFFERENT)
        self.assertIn('neither result', summary)

    def test_non_eligible_image_is_insufficient(self):
        status, summary = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.OK,
            _normalize_result(tool_input(
                image_suitability='NO_VISIBLE_LESIONS',
                screening_eligibility='NOT_ELIGIBLE',
                comparison_label='UNCLEAR',
                unclear=True,
            )),
        )
        self.assertEqual(status, CrossAnalysisStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn('did not approve', summary)

    def test_unclear_or_inadequate_image_is_insufficient(self):
        status, _ = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.OK,
            _normalize_result(tool_input(
                image_suitability='UNCERTAIN',
                screening_eligibility='NOT_ELIGIBLE',
                comparison_label='UNCLEAR',
                unclear=True,
            )),
        )
        self.assertEqual(status, CrossAnalysisStatus.INSUFFICIENT_EVIDENCE)

        blurred = tool_input(
            image_suitability='POOR_QUALITY',
            screening_eligibility='NOT_ELIGIBLE',
            image_quality={
                'adequate': False,
                'observations': ['The photograph is blurry'],
            },
            comparison_label='UNCLEAR',
            unclear=True,
        )
        status, summary = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.OK,
            _normalize_result(blurred),
        )
        self.assertEqual(status, CrossAnalysisStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn('did not approve', summary)

    def test_failed_or_missing_analysis_is_insufficient(self):
        status, summary = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.TIMEOUT, None,
        )
        self.assertEqual(status, CrossAnalysisStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn('timed out', summary)

        status, summary = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.NOT_REQUESTED, None,
        )
        self.assertEqual(status, CrossAnalysisStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn('No image review', summary)

    def test_device_label_in_other_possibilities_still_counts_as_different(self):
        data = tool_input(
            comparison_label='FUNGAL',
            other_possibilities=['MANGE', 'BACTERIAL'],
        )
        status, _ = compare_analyses(
            'MANGE', 'Mange', ClaudeAnalysisStatus.OK,
            _normalize_result(data),
        )
        self.assertEqual(status, CrossAnalysisStatus.DIFFERENT)


class ScreeningImageValidationTests(OwnerScreeningBase):

    def test_valid_jpeg_and_png_are_accepted(self):
        jpeg = read_screening_image(image_upload())
        self.assertEqual(jpeg.content_type, 'image/jpeg')
        self.assertEqual(len(jpeg.sha256), 64)

        png = read_screening_image(image_upload(fmt='PNG', content_type='image/png', name='skin.png'))
        self.assertEqual(png.content_type, 'image/png')

    def test_spoofed_content_type_is_rejected(self):
        with self.assertRaises(InvalidScreeningImage):
            read_screening_image(image_upload(
                fmt='PNG', content_type='image/jpeg', name='skin.jpg',
            ))

    def test_unsupported_or_empty_file_is_rejected(self):
        with self.assertRaises(InvalidScreeningImage):
            read_screening_image(SimpleUploadedFile('skin.gif', b'GIF89a', content_type='image/gif'))
        with self.assertRaises(InvalidScreeningImage):
            read_screening_image(SimpleUploadedFile('skin.jpg', b'', content_type='image/jpeg'))
        with self.assertRaises(InvalidScreeningImage):
            read_screening_image(SimpleUploadedFile('skin.jpg', b'not-an-image', content_type='image/jpeg'))

    @override_settings(SCREENING_IMAGE_MAX_BYTES=10)
    def test_oversized_image_is_rejected(self):
        with self.assertRaises(InvalidScreeningImage):
            read_screening_image(image_upload())


class OwnerVisionAnalysisEndpointTests(OwnerScreeningBase):

    def _post_image(self, image=None, data=None):
        return self.client.post(
            '/api/owner/screenings/vision-analysis/',
            data=data if data is not None else {'image': image or image_upload()},
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )

    @patch('ai_screenings.views_owner.ClaudeVisionService.analyze')
    def test_success_returns_result_and_signed_token(self, mock_analyze):
        mock_analyze.return_value = outcome()

        response = self._post_image()

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['status'], ClaudeAnalysisStatus.OK)
        self.assertEqual(response.data['result']['image_suitability'], 'SUITABLE')
        self.assertEqual(response.data['result']['screening_eligibility'], 'ELIGIBLE')
        self.assertTrue(response.data['result']['abnormality_visible'])
        self.assertEqual(response.data['result']['subject_scale'], 'CLOSE_UP')
        self.assertEqual(response.data['result']['lesion_visibility'], 'CLEAR')
        self.assertIn('screening_message', response.data['result'])
        self.assertEqual(
            response.data['result']['condition_assessment']['closest_match'],
            'MANGE',
        )
        self.assertTrue(response.data['token'])
        self.assertNotIn('test-key', str(response.data))

    @patch('ai_screenings.views_owner.ClaudeVisionService.analyze')
    def test_non_eligible_image_returns_gate_decision(self, mock_analyze):
        gate_result = _normalize_result(tool_input(
            image_suitability='POOR_QUALITY',
            screening_eligibility='NOT_ELIGIBLE',
            image_quality={
                'adequate': False,
                'observations': ['The photo is blurred.'],
            },
            comparison_label='UNCLEAR',
            unclear=True,
        ))
        mock_analyze.return_value = outcome(result=gate_result)

        response = self._post_image()

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['result']['image_suitability'], 'POOR_QUALITY')
        self.assertEqual(
            response.data['result']['screening_eligibility'], 'NOT_ELIGIBLE',
        )
        self.assertIn('too blurry or dark', response.data['result']['screening_message'])
        self.assertTrue(response.data['token'])

    @patch('ai_screenings.views_owner.ClaudeVisionService.analyze')
    def test_failure_still_returns_200_with_status_and_token(self, mock_analyze):
        mock_analyze.return_value = outcome(
            status=ClaudeAnalysisStatus.TIMEOUT, result=None,
        )
        response = self._post_image()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], ClaudeAnalysisStatus.TIMEOUT)
        self.assertIsNone(response.data['result'])
        self.assertTrue(response.data['token'])

    def test_image_is_required_and_receptionist_is_forbidden(self):
        response = self.client.post(
            '/api/owner/screenings/vision-analysis/',
            data={},
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        receptionist = self.client.post(
            '/api/owner/screenings/vision-analysis/',
            data={'image': image_upload()},
            format='multipart',
            **self._auth(RECEPTIONIST_EMAIL),
        )
        self.assertEqual(receptionist.status_code, status.HTTP_403_FORBIDDEN)

        anonymous = self.client.post(
            '/api/owner/screenings/vision-analysis/',
            data={'image': image_upload()},
            format='multipart',
        )
        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_multiple_or_unexpected_files_are_rejected(self):
        multiple = self._post_image(data={
            'image': [image_upload(), image_upload(name='second.jpg')],
        })
        self.assertEqual(multiple.status_code, status.HTTP_400_BAD_REQUEST)

        unexpected = self._post_image(data={
            'image': image_upload(),
            'extra': image_upload(name='extra.jpg'),
        })
        self.assertEqual(unexpected.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_image_is_rejected_before_provider_call(self):
        response = self._post_image(data={
            'image': SimpleUploadedFile(
                'skin.jpg', b'not-an-image', content_type='image/jpeg',
            ),
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch('ai_screenings.views_owner.ClaudeVisionService.analyze')
    def test_vision_analysis_is_rate_limited(self, mock_analyze):
        from rest_framework.throttling import ScopedRateThrottle

        mock_analyze.return_value = outcome()
        cache.clear()
        self.addCleanup(cache.clear)

        auth = self._auth(OWNER_EMAIL)
        with patch.dict(
            ScopedRateThrottle.THROTTLE_RATES, {'vision-analysis': '1/hour'},
        ):
            first = self.client.post(
                '/api/owner/screenings/vision-analysis/',
                data={'image': image_upload()},
                format='multipart',
                **auth,
            )
            second = self.client.post(
                '/api/owner/screenings/vision-analysis/',
                data={'image': image_upload()},
                format='multipart',
                **auth,
            )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class CreateScreeningWithImageTests(OwnerScreeningBase):

    def _token_for(self, image, outcome_value=None):
        sha256 = hashlib.sha256(image).hexdigest()
        return issue_claude_token(
            user_id=self.owner_user.usr_id,
            image_sha256=sha256,
            outcome=outcome_value or outcome(),
        )

    def _create(self, image_content=None, token='', extra=None, image_list=False):
        content = image_content or image_bytes()
        upload = upload_from_bytes(content)
        data = {
            'pet_id': str(self.pet.pet_id),
            'source': 'DEVICE',
            'prediction': 'MANGE',
            'confidence': '85.0',
            'model_version': 'test-1.0.0',
        }
        data['claude_token'] = token or self._token_for(content)
        if image_list:
            data['image'] = [upload, upload_from_bytes(image_bytes(), name='second.jpg')]
        else:
            data['image'] = upload
        if extra:
            data.update(extra)
        return self.client.post(
            '/api/owner/screenings/',
            data=data,
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )

    @patch('ai_screenings.image_service.MediaStorageService.upload')
    def test_create_with_image_and_claude_token_persists_both_outputs(self, mock_upload):
        mock_upload.return_value = (
            '/media/screening-images/screenings/abc.jpg'
        )
        image_content = image_bytes()
        image = upload_from_bytes(image_content)
        token = self._token_for(image_content)

        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'claude_token': token,
                'image': image,
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['claude']['status'], ClaudeAnalysisStatus.OK)
        self.assertEqual(
            response.data['cross_analysis']['status'],
            CrossAnalysisStatus.COMPATIBLE,
        )
        self.assertIn('does not confirm a diagnosis', response.data['cross_analysis']['summary'])
        self.assertEqual(response.data['image']['content_type'], 'image/jpeg')
        self.assertEqual(response.data['image']['sha256'], hashlib.sha256(image_content).hexdigest())

        screening = AiScreening.objects.get(ais_id=response.data['ais_id'])
        self.assertEqual(screening.ais_claude_status, ClaudeAnalysisStatus.OK)
        self.assertEqual(
            screening.ais_claude_result['condition_assessment']['closest_match'],
            'MANGE',
        )
        self.assertEqual(screening.ais_claude_model, 'test-claude-model')
        stored = AiScreeningImage.objects.get(ais_id=screening)
        self.assertEqual(stored.asi_content_type, 'image/jpeg')
        mock_upload.assert_called_once()
        self.assertEqual(
            mock_upload.call_args.kwargs['bucket'],
            'screening-images',
        )

    @patch('ai_screenings.image_service.MediaStorageService.upload')
    def test_local_storage_fallback_with_validated_image(self, mock_upload):
        mock_upload.return_value = '/media/screening-images/screenings/local.jpg'

        response = self._create()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['claude']['status'], ClaudeAnalysisStatus.OK)
        self.assertEqual(
            response.data['cross_analysis']['status'],
            CrossAnalysisStatus.COMPATIBLE,
        )
        self.assertTrue(response.data['image']['url'].startswith('http://testserver/media/'))
        mock_upload.assert_called_once()

    def test_failed_claude_validation_cannot_be_saved(self):
        image_content = image_bytes()
        token = self._token_for(
            image_content,
            outcome_value=outcome(status=ClaudeAnalysisStatus.TIMEOUT, result=None),
        )
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'claude_token': token,
                'image': upload_from_bytes(image_content),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('not approved', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_image_without_validation_token_is_rejected(self):
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'image': image_upload(),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Image validation is required', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_non_eligible_gate_token_cannot_be_saved(self):
        cases = (
            ('POOR_QUALITY', False, 'UNCLEAR', True),
            ('NOT_DOG_SKIN', True, 'UNCLEAR', True),
            ('SKIN_NOT_VISIBLE', True, 'UNCLEAR', True),
            ('NO_VISIBLE_LESIONS', True, 'UNCLEAR', True),
            ('WOUND_OR_INJURY', True, 'OTHER', False),
            ('UNCERTAIN', True, 'UNCLEAR', True),
        )
        image_content = image_bytes()

        for suitability, adequate, label, unclear in cases:
            with self.subTest(suitability=suitability):
                gate_result = _normalize_result(tool_input(
                    image_suitability=suitability,
                    screening_eligibility='NOT_ELIGIBLE',
                    image_quality={
                        'adequate': adequate,
                        'observations': ['Visible features are described.'],
                    },
                    comparison_label=label,
                    unclear=unclear,
                    abnormality_visible=(
                        False if suitability == 'NO_VISIBLE_LESIONS' else True
                    ),
                ))
                token = self._token_for(
                    image_content,
                    outcome_value=outcome(result=gate_result),
                )
                response = self.client.post(
                    '/api/owner/screenings/',
                    data={
                        'pet_id': str(self.pet.pet_id),
                        'source': 'DEVICE',
                        'prediction': 'MANGE',
                        'confidence': '85.0',
                        'model_version': 'test-1.0.0',
                        'claude_token': token,
                        'image': upload_from_bytes(image_content),
                    },
                    format='multipart',
                    **self._auth(OWNER_EMAIL),
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('not approved', response.data['detail'])

        self.assertEqual(AiScreening.objects.count(), 0)

    def test_suitable_token_without_visible_abnormality_cannot_be_saved(self):
        image_content = image_bytes()
        base = _normalize_result(tool_input())

        false_result = dict(base)
        false_result['abnormality_visible'] = False
        missing_result = dict(base)
        del missing_result['abnormality_visible']

        for label, result in (('false', false_result), ('missing', missing_result)):
            with self.subTest(fact=label):
                token = self._token_for(
                    image_content,
                    outcome_value=outcome(result=result),
                )
                response = self.client.post(
                    '/api/owner/screenings/',
                    data={
                        'pet_id': str(self.pet.pet_id),
                        'source': 'DEVICE',
                        'prediction': 'MANGE',
                        'confidence': '85.0',
                        'model_version': 'test-1.0.0',
                        'claude_token': token,
                        'image': upload_from_bytes(image_content),
                    },
                    format='multipart',
                    **self._auth(OWNER_EMAIL),
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('not approved', response.data['detail'])

        self.assertEqual(AiScreening.objects.count(), 0)

    def test_suitable_token_with_far_away_subject_cannot_be_saved(self):
        image_content = image_bytes()
        base = _normalize_result(tool_input())
        far_result = dict(base)
        far_result['subject_scale'] = 'FAR_AWAY'
        token = self._token_for(
            image_content,
            outcome_value=outcome(result=far_result),
        )
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'claude_token': token,
                'image': upload_from_bytes(image_content),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('not approved', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_suitable_token_with_subtle_lesion_cannot_be_saved(self):
        image_content = image_bytes()
        base = _normalize_result(tool_input())
        subtle_result = dict(base)
        subtle_result['lesion_visibility'] = 'SUBTLE'
        token = self._token_for(
            image_content,
            outcome_value=outcome(result=subtle_result),
        )
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'claude_token': token,
                'image': upload_from_bytes(image_content),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('not approved', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_token_without_image_is_rejected(self):
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': 85.0,
                'model_version': 'test-1.0.0',
                'claude_token': self._token_for(image_bytes()),
            },
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_token_for_another_image_is_rejected(self):
        token = self._token_for(image_bytes(fmt='PNG'))
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'claude_token': token,
                'image': image_upload(),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_garbage_and_expired_tokens_are_rejected(self):
        garbage = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'claude_token': 'not-a-token',
                'image': image_upload(),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(garbage.status_code, status.HTTP_400_BAD_REQUEST)

        image_content = image_bytes()
        token = self._token_for(image_content)
        with override_settings(SCREENING_CLAUDE_TOKEN_MAX_AGE=-1):
            expired = self.client.post(
                '/api/owner/screenings/',
                data={
                    'pet_id': str(self.pet.pet_id),
                    'source': 'DEVICE',
                    'prediction': 'MANGE',
                    'confidence': '85.0',
                    'model_version': 'test-1.0.0',
                    'claude_token': token,
                    'image': upload_from_bytes(image_content),
                },
                format='multipart',
                **self._auth(OWNER_EMAIL),
            )
        self.assertEqual(expired.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_multiple_or_unexpected_files_are_rejected(self):
        multiple = self._create(image_list=True)
        self.assertEqual(multiple.status_code, status.HTTP_400_BAD_REQUEST)

        unexpected = self._create(extra={'extra': image_upload(name='extra.jpg')})
        self.assertEqual(unexpected.status_code, status.HTTP_400_BAD_REQUEST)

        self.assertEqual(AiScreening.objects.count(), 0)

    def test_spoofed_image_is_rejected_and_nothing_is_saved(self):
        response = self.client.post(
            '/api/owner/screenings/',
            data={
                'pet_id': str(self.pet.pet_id),
                'source': 'DEVICE',
                'prediction': 'MANGE',
                'confidence': '85.0',
                'model_version': 'test-1.0.0',
                'image': image_upload(fmt='PNG', content_type='image/jpeg', name='skin.jpg'),
            },
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_legacy_json_without_image_still_works(self):
        response = self.client.post(
            '/api/owner/screenings/',
            self._device_payload(),
            format='json',
            **self._auth(OWNER_EMAIL),
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertIsNone(response.data['image'])
        self.assertEqual(response.data['claude']['status'], ClaudeAnalysisStatus.NOT_REQUESTED)
        self.assertEqual(
            response.data['cross_analysis']['status'],
            CrossAnalysisStatus.INSUFFICIENT_EVIDENCE,
        )

    @patch('ai_screenings.image_service.MediaStorageService.upload')
    def test_list_exposes_both_outputs_and_image_reference(self, mock_upload):
        mock_upload.return_value = '/media/screening-images/screenings/abc.jpg'
        self._create()

        response = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = response.data['results'][0]
        self.assertEqual(row['claude']['status'], ClaudeAnalysisStatus.OK)
        self.assertEqual(row['cross_analysis']['status'], CrossAnalysisStatus.COMPATIBLE)
        self.assertIn('/media/screening-images/screenings/abc.jpg', row['image']['url'])


class MultiImageScreeningTests(OwnerScreeningBase):
    """The consolidated multi-image create flow (3-5 photos per session)."""

    SCORES_A = [50.0, 26.0, 15.0, 5.0, 4.0]
    SCORES_B = [40.0, 30.0, 20.0, 5.0, 5.0]
    SCORES_C = [60.0, 20.0, 10.0, 5.0, 5.0]
    # Server-recomputed mean of A/B/C (denominator = the actual photo count).
    MEAN = [50.0, 25.33, 15.0, 5.0, 4.67]

    def _contents(self, count=3):
        palette = [(180, 80, 80), (80, 180, 80), (80, 80, 180), (160, 160, 60), (60, 60, 160), (120, 120, 120)]
        return [image_bytes(color=palette[index % len(palette)]) for index in range(count)]

    def _tokens_for(self, contents, outcomes=None):
        tokens = []
        for index, content in enumerate(contents):
            outcome_value = outcomes[index] if outcomes else None
            tokens.append(issue_claude_token(
                user_id=self.owner_user.usr_id,
                image_sha256=hashlib.sha256(content).hexdigest(),
                outcome=outcome_value or outcome(),
            ))
        return tokens

    def _multi_data(self, contents, tokens, scores=None, aggregated=None,
                    image_count=5, valid_count=3, **overrides):
        data = {
            'pet_id': str(self.pet.pet_id),
            'source': 'DEVICE',
            'prediction': 'MANGE',
            'confidence': '85.0',
            'model_version': 'test-1.0.0',
            'claude_tokens': json.dumps(tokens),
            'image_scores': json.dumps(
                scores if scores is not None
                else [self.SCORES_A, self.SCORES_B, self.SCORES_C][:len(contents)]
            ),
            'aggregated_scores': json.dumps(
                aggregated if aggregated is not None else self.MEAN
            ),
            'image_count': str(image_count),
            'valid_image_count': str(valid_count),
            'image': [
                upload_from_bytes(content, name=f'skin{index}.jpg')
                for index, content in enumerate(contents)
            ],
        }
        data.update(overrides)
        return data

    def _post(self, data):
        return self.client.post(
            '/api/owner/screenings/',
            data=data,
            format='multipart',
            **self._auth(OWNER_EMAIL),
        )

    @patch('ai_screenings.image_service.MediaStorageService.upload')
    def test_three_photos_persist_all_images_and_aggregates(self, mock_upload):
        mock_upload.return_value = '/media/screening-images/screenings/multi.jpg'
        contents = self._contents()

        response = self._post(self._multi_data(contents, self._tokens_for(contents)))

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(response.data['images']), 3)
        self.assertEqual(response.data['images'][0]['scores'], self.SCORES_A)
        self.assertEqual(response.data['aggregated_scores'], self.MEAN)
        self.assertEqual(response.data['image_count'], 5)
        self.assertEqual(response.data['valid_image_count'], 3)
        self.assertEqual(response.data['claude']['status'], ClaudeAnalysisStatus.OK)
        self.assertEqual(
            response.data['image']['sha256'],
            hashlib.sha256(contents[0]).hexdigest(),
        )
        self.assertEqual(mock_upload.call_count, 3)

        screening = AiScreening.objects.get(ais_id=response.data['ais_id'])
        stored = list(screening.images.all())
        self.assertEqual(len(stored), 3)
        self.assertEqual([img.asi_order for img in stored], [0, 1, 2])
        self.assertEqual(
            [img.asi_scores for img in stored],
            [self.SCORES_A, self.SCORES_B, self.SCORES_C],
        )
        self.assertIsNotNone(stored[0].asi_claude_result)
        self.assertEqual(screening.ais_aggregated_scores, self.MEAN)
        self.assertEqual(screening.ais_image_count, 5)
        self.assertEqual(screening.ais_valid_image_count, 3)
        # Screening-level Claude fields describe the cover photo only.
        self.assertEqual(screening.ais_claude_result, stored[0].asi_claude_result)

    @patch('ai_screenings.image_service.MediaStorageService.upload')
    def test_list_exposes_every_photo_of_the_session(self, mock_upload):
        mock_upload.return_value = '/media/screening-images/screenings/multi.jpg'
        contents = self._contents()
        self._post(self._multi_data(contents, self._tokens_for(contents)))

        response = self.client.get('/api/owner/screenings/', **self._auth(OWNER_EMAIL))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = response.data['results'][0]
        self.assertEqual(len(row['images']), 3)
        self.assertEqual(row['images'][1]['scores'], self.SCORES_B)
        self.assertEqual(row['aggregated_scores'], self.MEAN)

    def test_two_photos_are_rejected(self):
        contents = self._contents(count=2)
        response = self._post(
            self._multi_data(contents, self._tokens_for(contents), image_count=2, valid_count=2),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_six_photos_are_rejected(self):
        contents = self._contents(count=6)
        response = self._post(
            self._multi_data(contents, self._tokens_for(contents), image_count=5, valid_count=5),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_short_token_list_is_rejected(self):
        contents = self._contents()
        tokens = self._tokens_for(contents)[:2]
        response = self._post(self._multi_data(contents, tokens))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('every uploaded photo', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_token_for_another_photo_is_rejected(self):
        contents = self._contents()
        tokens = self._tokens_for(contents)
        tokens[1] = tokens[0]
        response = self._post(self._multi_data(contents, tokens))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('does not match this image', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_missing_image_scores_is_rejected(self):
        contents = self._contents()
        response = self._post(
            self._multi_data(contents, self._tokens_for(contents), image_scores='null'),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_aggregated_scores_mismatch_is_rejected(self):
        contents = self._contents()
        response = self._post(
            self._multi_data(contents, self._tokens_for(contents), aggregated=[10.0, 10.0, 10.0, 10.0, 10.0]),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('aggregated_scores', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_valid_image_count_must_match_uploads(self):
        contents = self._contents()
        response = self._post(
            self._multi_data(contents, self._tokens_for(contents), valid_count=2),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('valid_image_count', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_image_count_below_upload_count_is_rejected(self):
        contents = self._contents()
        response = self._post(
            self._multi_data(contents, self._tokens_for(contents), image_count=2),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(AiScreening.objects.count(), 0)

    def test_one_unapproved_photo_blocks_the_session(self):
        contents = self._contents()
        outcomes = [
            None,
            outcome(status=ClaudeAnalysisStatus.TIMEOUT, result=None),
            None,
        ]
        response = self._post(self._multi_data(contents, self._tokens_for(contents, outcomes)))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('not approved', response.data['detail'])
        self.assertEqual(AiScreening.objects.count(), 0)

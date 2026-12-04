import base64
import logging
import time
from dataclasses import dataclass
from datetime import datetime

import requests
from django.conf import settings
from django.utils import timezone

from ai_screenings.models import ClaudeAnalysisStatus

logger = logging.getLogger(__name__)

CONDITION_CODES = (
    'ALLERGIC_DERMATITIS',
    'BACTERIAL',
    'FUNGAL',
    'HOTSPOT',
    'MANGE',
    'OTHER',
    'UNCLEAR',
)
SUPPORTED_CONDITION_CODES = CONDITION_CODES[:5]
IMAGE_SUITABILITY_STATUSES = (
    'SUITABLE',
    'POOR_QUALITY',
    'NOT_DOG_SKIN',
    'SKIN_NOT_VISIBLE',
    'NO_VISIBLE_LESIONS',
    'WOUND_OR_INJURY',
    'UNCERTAIN',
)
SCREENING_ELIGIBILITY_STATUSES = ('ELIGIBLE', 'NOT_ELIGIBLE')

SUBJECT_SCALE_CLOSE_UP = 'CLOSE_UP'
SUBJECT_SCALE_MID_RANGE = 'MID_RANGE'
SUBJECT_SCALE_FAR_AWAY = 'FAR_AWAY'
SUBJECT_SCALE_VALUES = (
    SUBJECT_SCALE_CLOSE_UP,
    SUBJECT_SCALE_MID_RANGE,
    SUBJECT_SCALE_FAR_AWAY,
)
SUBJECT_SCALE_APPROVED = (SUBJECT_SCALE_CLOSE_UP, SUBJECT_SCALE_MID_RANGE)

LESION_VISIBILITY_NONE = 'NONE'
LESION_VISIBILITY_SUBTLE = 'SUBTLE'
LESION_VISIBILITY_CLEAR = 'CLEAR'
LESION_VISIBILITY_VALUES = (
    LESION_VISIBILITY_NONE,
    LESION_VISIBILITY_SUBTLE,
    LESION_VISIBILITY_CLEAR,
)

IMAGE_SUITABILITY_SUITABLE = 'SUITABLE'
SCREENING_ELIGIBILITY_ELIGIBLE = 'ELIGIBLE'
SCREENING_ELIGIBILITY_NOT_ELIGIBLE = 'NOT_ELIGIBLE'

SCREENING_MESSAGES = {
    'SUITABLE': (
        'Dog detected and affected skin area is sufficiently visible.'
    ),
    'POOR_QUALITY': (
        'The image is too blurry or dark. Please take another photo with '
        'better lighting and focus.'
    ),
    'NOT_DOG_SKIN': (
        'No dog is visible in this photo. Please upload a photo that clearly '
        'shows your dog.'
    ),
    'SKIN_NOT_VISIBLE': (
        'The dog is too far away or the affected skin area is not clearly '
        'visible. Move closer to capture the affected area.'
    ),
    'NO_VISIBLE_LESIONS': (
        'No visible skin concerns are apparent in this photo. This does not rule '
        'out a skin condition; consult a veterinarian if you are concerned.'
    ),
    'WOUND_OR_INJURY': (
        'This photo appears more consistent with a wound or injury than the skin '
        'conditions this screening can assess. A veterinarian should evaluate it.'
    ),
    'UNCERTAIN': (
        'A dog is visible, but its skin cannot be assessed, such as when fur covers '
        'it. Screening stops. Please try a clear close-up with the fur gently parted.'
    ),
}

STATUS_MESSAGES = {
    ClaudeAnalysisStatus.OK: 'Image review completed.',
    ClaudeAnalysisStatus.NOT_REQUESTED: 'No image review was requested.',
    ClaudeAnalysisStatus.NOT_CONFIGURED: (
        'Image review is not configured on the server, so screening cannot run.'
    ),
    ClaudeAnalysisStatus.TIMEOUT: (
        'The image review timed out. The on-device screening was not run. Please try again.'
    ),
    ClaudeAnalysisStatus.RATE_LIMITED: (
        'The image review service is temporarily busy. The on-device screening '
        'was not run. Please try again later.'
    ),
    ClaudeAnalysisStatus.QUOTA_EXHAUSTED: (
        'The image review quota is exhausted. The on-device screening was not run. '
        'Please try again later.'
    ),
    ClaudeAnalysisStatus.MALFORMED_RESPONSE: (
        'The image review returned an unreadable response, so the on-device '
        'screening was not run. Please try again.'
    ),
    ClaudeAnalysisStatus.PROVIDER_ERROR: (
        'The image review service is unavailable. The on-device screening was not '
        'run. Please try again later.'
    ),
}

# Shown when a key exists but Anthropic rejects it (HTTP 401/403). Keeps the
# missing-key NOT_CONFIGURED message reserved for a genuinely absent key.
API_KEY_REJECTED_DETAIL = (
    "The image review service rejected the server's API key. Screening is "
    'unavailable until an administrator updates the server configuration.'
)

SYSTEM_PROMPT = (
    'You are a veterinary image-triage assistant supporting pet owners. '
    'You are not a veterinarian. Your first task is to decide whether the '
    'photograph is suitable for canine skin disease screening and whether it '
    'may proceed to the on-device classifier. Evaluate every photograph in '
    'this strict order: (1) a dog must be recognizable in the image - photos '
    'of rooms, floors, furniture, people, objects, scenery, or any other '
    'non-dog subject are never suitable; (2) the dog\u2019s skin, fur, or '
    'affected body area must be sufficiently visible and close enough to '
    'evaluate - judge the whole uploaded frame, including any border or '
    'background, and set subject_scale to CLOSE_UP, MID_RANGE, or FAR_AWAY. '
    'A dog that is too far away, occupies a small fraction of the frame, is '
    'surrounded by a large border or background, or whose affected area '
    'cannot be seen is FAR_AWAY and is not suitable; (3) the lighting, focus, '
    'and resolution must be adequate to assess that area; (4) a clearly '
    'demarcated lesion must be present before a photo can be SUITABLE - '
    'if the skin appears normal or healthy, the photo is never SUITABLE '
    '(use NO_VISIBLE_LESIONS when the skin is clearly visible and the image '
    'quality is adequate); (5) only after all four checks pass may you '
    'decide whether the visible pattern could be one of the supported '
    'canine skin conditions. Set dog_present, skin_area_visible, '
    'subject_scale, abnormality_visible, and lesion_visibility honestly from '
    'what is visibly supported by the photograph. Set subject_scale to '
    'CLOSE_UP when the '
    'affected skin area fills most of the frame, MID_RANGE when the dog and '
    'affected area are clearly visible at a reasonable distance, and '
    'FAR_AWAY when the dog or affected area is small in the overall frame or '
    'too distant for reliable fine-detail assessment. FAR_AWAY can never be '
    'SUITABLE: use SKIN_NOT_VISIBLE and NOT_ELIGIBLE. Set '
    'abnormality_visible true only when a visible, clearly demarcated '
    'abnormality (spreading erythema or rash, scaling, crusting, hair loss, '
    'pustules, swelling, ulceration, or an open wound or lesion) is present; '
    'normal or healthy-looking skin is false. Be conservative: normal '
    'ventral skin often looks pink through thin white or light fur. Diffuse '
    'pinkness, nipples and areolae (including a circular or oval raised pink, '
    'tan, or brown structure and its surrounding ring), skin folds, pigment '
    'spots, grooming marks, shadows, a pinpoint red or brown dot, flea dirt, '
    'a small nick, one tiny scab, yellowish or greenish fur staining, or '
    'saliva staining are NONE. Two or more scattered pinpoints without '
    'surrounding change are still NONE. Set SUBTLE for possible mild redness '
    'or one small nonspecific mark without a clear lesion pattern. Set CLEAR '
    'only when a distinct, clearly demarcated lesion is obvious at a glance '
    'and has surrounding change, such as a patch of erythema with scaling or '
    'crusting, a raised plaque, a pustule, an ulcer, or an area of hair '
    'loss. Do not call a nipple or areola, fur staining, scattered pinpoints, '
    'diffuse discoloration, or mild pinkness CLEAR. SUITABLE requires CLEAR; '
    'NONE and SUBTLE can never be '
    'SUITABLE. Do not diagnose or confirm a '
    'disease, do not state a definitive condition, and do not provide '
    'confidence percentages, numeric probabilities, or certainty claims. '
    'Describe only features that are visibly supported by the photograph. Do '
    'not force a disease category. Do not claim that healthy-looking skin is '
    'definitely disease-free. Do not describe wounded or injured skin as '
    'healthy, and do not state with certainty that a wound is an injury. '
    'Recommend professional veterinary evaluation when appropriate. '
    'Never prescribe medication or a treatment plan. Record every finding '
    'through the provided tool.'
    ' Distinguish dog presence from visible skin: fur covering a visible dog is '
    'not evidence that the photo contains no dog.'
)

USER_PROMPT = (
    'Review this single photograph for canine skin disease screening. First '
    'set dog_present: true only when a dog is recognizable in the image; set '
    'it false for rooms, floors, furniture, people, objects, scenery, or any '
    'image without a dog. Use NOT_DOG_SKIN only when no dog is visible. When '
    'dog_present is false the image is never suitable: use NOT_DOG_SKIN. '
    'When a dog is present, set '
    'skin_area_visible: true only when the dog\u2019s skin, fur, or affected '
    'body area is sufficiently visible and close enough to evaluate; set it '
    'false when the dog is too far away, too small in the frame, or the '
    'affected area cannot be seen. When skin_area_visible is false, use '
    'SKIN_NOT_VISIBLE. A visible dog whose skin is covered by fur, out of '
    'frame, or otherwise not assessable must use SKIN_NOT_VISIBLE or '
    'UNCERTAIN, never NOT_DOG_SKIN or NO_VISIBLE_LESIONS. Set subject_scale '
    'from the whole uploaded frame, '
    'including any border or background: CLOSE_UP when the affected skin '
    'area fills most of the frame, MID_RANGE when the dog and affected area '
    'are clearly visible at a reasonable distance, and FAR_AWAY when the dog '
    'or affected area is small in the overall frame or too distant for '
    'reliable fine-detail assessment. FAR_AWAY can never be SUITABLE: use '
    'SKIN_NOT_VISIBLE and NOT_ELIGIBLE. Set abnormality_visible: true only '
    'when a visible, clearly demarcated abnormality (spreading erythema or '
    'rash, scaling, crusting, hair loss, pustules, swelling, ulceration, or '
    'an open wound or lesion) is present in the photographed skin or fur; '
    'set it false when the skin appears normal or healthy. Set '
    'lesion_visibility: NONE when the skin is normal, including diffuse pink '
    'skin under thin white or light fur, nipples and areolae (including a '
    'circular or oval raised pink, tan, or brown structure and its '
    'surrounding ring), skin folds, normal pigment spots, grooming marks, '
    'shadows, a pinpoint red or brown dot, flea dirt, a small nick, one tiny '
    'scab, yellowish or greenish fur staining, or saliva staining; two or '
    'more scattered pinpoints without surrounding change are still NONE. Set '
    'SUBTLE for possible mild redness or one small nonspecific mark without '
    'a clear lesion pattern. Set CLEAR only when a distinct, clearly '
    'demarcated lesion is obvious at a glance and has surrounding change, '
    'such as a patch of erythema with scaling or crusting, a raised plaque, '
    'a pustule, an ulcer, or an area of hair loss; do not call a nipple or '
    'areola, fur staining, scattered pinpoints, diffuse discoloration, or '
    'mild pinkness CLEAR. SUITABLE requires CLEAR; NONE and SUBTLE can never '
    'be SUITABLE. When '
    'abnormality_visible is false, the image can never be SUITABLE; if the '
    'skin is otherwise clearly visible and of adequate quality, use '
    'NO_VISIBLE_LESIONS. Then check image quality: '
    'use POOR_QUALITY for blurry or poorly lit photos. Choose SUITABLE and '
    'ELIGIBLE only when a dog with a sufficiently visible skin or fur area '
    'is shown clearly enough, subject_scale is not FAR_AWAY, '
    'lesion_visibility is CLEAR, a visible '
    'abnormality is present, and the '
    'visible pattern could be one of the supported canine skin conditions. '
    'Use NO_VISIBLE_LESIONS only when canine skin is clearly visible, '
    'the image is adequate, the skin appears normal, and abnormality_visible '
    'is false, with no wound, cut, injury, or visible lesion. A wound, cut, '
    'or injury is not healthy skin and must use WOUND_OR_INJURY. Use '
    'UNCERTAIN when the image cannot be '
    'confidently assessed. All non-SUITABLE '
    'choices must be NOT_ELIGIBLE. For non-eligible photos, set '
    'comparison_label to UNCLEAR, except use OTHER for a wound or injury, and '
    'do not force a disease category. Record only visible features. For '
    'eligible photos, choose the closest visible supported pattern for '
    'structured comparison only. Provide an image-quality assessment, a '
    'condition rationale, and a veterinary recommendation. Do not include '
    'confidence percentages or certainty claims.'
)

TOOL_NAME = 'record_skin_findings'

CONDITION_SCHEMA = {
    'type': 'string',
    'enum': list(CONDITION_CODES),
}

FINDINGS_TOOL = {
    'name': TOOL_NAME,
    'description': (
        'Record structured, non-diagnostic screening triage from one pet skin '
        'photograph. Decide whether the photo is suitable for on-device '
        'screening. Do not include confidence percentages or a definitive '
        'diagnosis.'
    ),
    'input_schema': {
        'type': 'object',
        'additionalProperties': False,
        'required': [
            'image_suitability',
            'screening_eligibility',
            'dog_present',
            'skin_area_visible',
            'subject_scale',
            'lesion_visibility',
            'abnormality_visible',
            'visible_features',
            'image_quality',
            'comparison_label',
            'other_possibilities',
            'unclear',
            'rationale',
            'vet_recommendation',
        ],
        'properties': {
            'image_suitability': {
                'type': 'string',
                'enum': list(IMAGE_SUITABILITY_STATUSES),
                'description': (
                    'Whether the photo is suitable for canine skin disease '
                    'screening. Use SUITABLE only when a dog with a sufficiently '
                    'visible skin or fur area is shown clearly, subject_scale is not '
                    'FAR_AWAY, lesion_visibility is CLEAR, a visible abnormality is '
                    'present, and the image is adequate. Normal or '
                    'healthy-looking skin must use NO_VISIBLE_LESIONS. Use '
                    'NOT_DOG_SKIN only when no dog is visible. If a dog is '
                    'visible but its skin is obscured by fur or otherwise cannot be '
                    'assessed, use SKIN_NOT_VISIBLE or UNCERTAIN. Use '
                    'SKIN_NOT_VISIBLE when the dog is too far away or the affected '
                    'skin area is not clearly visible. Use '
                    'NO_VISIBLE_LESIONS only when canine skin is clearly visible, '
                    'image quality is adequate, and it appears normal, with no wound, '
                    'cut, injury, or lesion. Use '
                    'WOUND_OR_INJURY for a wound, cut, or injury; never describe a '
                    'wound as healthy.'
                ),
            },
            'screening_eligibility': {
                'type': 'string',
                'enum': list(SCREENING_ELIGIBILITY_STATUSES),
                'description': (
                    'ELIGIBLE only when image_suitability is SUITABLE. Every other '
                    'suitability status must be NOT_ELIGIBLE so the on-device '
                    'classifier does not run.'
                ),
            },
            'dog_present': {
                'type': 'boolean',
                'description': (
                    'True only when a dog is recognizable in the photograph. Set '
                    'false for rooms, floors, furniture, people, objects, scenery, '
                    'or any image without a dog.'
                ),
            },
            'skin_area_visible': {
                'type': 'boolean',
                'description': (
                    'True only when the dog\u2019s skin, fur, or affected body area '
                    'is sufficiently visible and close enough to evaluate. Set false '
                    'when the dog is too far away, too small in the frame, or the '
                    'affected area cannot be seen. Ignored when dog_present is false.'
                ),
            },
            'subject_scale': {
                'type': 'string',
                'enum': list(SUBJECT_SCALE_VALUES),
                'description': (
                    'How much of the whole uploaded frame the dog and affected skin '
                    'area occupy. Use CLOSE_UP when the affected area fills most of '
                    'the frame, MID_RANGE when the dog and affected area are clearly '
                    'visible at a reasonable distance, and FAR_AWAY when the dog or '
                    'affected area is small in the overall frame, surrounded by a '
                    'large border or background, or too distant for reliable '
                    'fine-detail assessment. FAR_AWAY can never be SUITABLE; use '
                    'SKIN_NOT_VISIBLE and NOT_ELIGIBLE.'
                ),
            },
            'lesion_visibility': {
                'type': 'string',
                'enum': list(LESION_VISIBILITY_VALUES),
                'description': (
                    'How clearly a disease-like lesion is visible. NONE: normal '
                    'skin/normal anatomy, including diffuse pink skin under thin '
                    'white or light fur, nipples and areolae (a circular or oval '
                    'raised pink, tan, or brown structure and its surrounding '
                    'ring), skin folds, normal pigment spots, grooming marks, '
                    'shadows, a pinpoint red or brown dot, flea dirt, a small '
                    'nick, one tiny scab, yellowish or greenish fur staining, '
                    'saliva staining, or scattered pinpoints without surrounding '
                    'change. SUBTLE: possible mild redness or '
                    'one small nonspecific mark without a clear lesion pattern; '
                    'never screenable. CLEAR: a distinct, clearly demarcated lesion '
                    'that is obvious at a glance and has surrounding change (a patch '
                    'of erythema with scaling or crusting, a raised plaque, a '
                    'pustule, an ulcer, or an area of hair loss). Do not call a '
                    'nipple or areola, fur staining, scattered pinpoints, diffuse '
                    'discoloration, or mild pinkness CLEAR. SUITABLE requires '
                    'CLEAR; NONE and SUBTLE can never be '
                    'SUITABLE.'
                ),
            },
            'abnormality_visible': {
                'type': 'boolean',
                'description': (
                    'True only when a visible abnormality is clearly present in '
                    'the photographed skin or fur (for example redness, rash, '
                    'scaling, crusting, hair loss, pustules, swelling, or an open '
                    'wound or lesion). Normal or healthy-looking skin is false, '
                    'and a normal photo must use NO_VISIBLE_LESIONS, never '
                    'SUITABLE. This records a visible finding only; it is not a '
                    'disease diagnosis. Ignored when no dog or skin area is '
                    'visible.'
                ),
            },
            'visible_features': {
                'type': 'array',
                'items': {'type': 'string'},
                'minItems': 1,
                'maxItems': 12,
                'description': (
                    'Plain-language features visibly supported by the photograph. '
                    'Do not include inferred diagnoses or uncertain interpretations.'
                ),
            },
            'image_quality': {
                'type': 'object',
                'additionalProperties': False,
                'required': ['adequate', 'observations'],
                'properties': {
                    'adequate': {
                        'type': 'boolean',
                        'description': 'Whether the image is usable for visual review.',
                    },
                    'observations': {
                        'type': 'array',
                        'items': {'type': 'string'},
                        'minItems': 1,
                        'maxItems': 6,
                    },
                },
            },
            'comparison_label': {
                **CONDITION_SCHEMA,
                'description': (
                    'Closest visible pattern category for structured comparison '
                    'only, not a diagnosis. Only SUITABLE + ELIGIBLE results may '
                    'use one of the five supported conditions. For non-eligible '
                    'photos use UNCLEAR, or OTHER for a wound or injury.'
                ),
            },
            'other_possibilities': {
                'type': 'array',
                'items': CONDITION_SCHEMA,
                'maxItems': 4,
                'description': 'Other plausible categories, without ranking by certainty.',
            },
            'unclear': {
                'type': 'boolean',
                'description': 'True when the image cannot support a useful comparison.',
            },
            'rationale': {
                'type': 'string',
                'description': 'Why the suitability decision and comparison were chosen, phrased without certainty.',
            },
            'vet_recommendation': {
                'type': 'string',
                'description': 'Why a veterinarian should examine the pet; no treatment plan.',
            },
        },
    },
}


class MalformedClaudeResponse(ValueError):
    pass


@dataclass
class ClaudeVisionOutcome:
    status: str
    model: str
    analyzed_at: datetime
    result: dict | None = None
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    detail_override: str | None = None

    @property
    def detail(self) -> str:
        if self.detail_override:
            return self.detail_override
        return STATUS_MESSAGES.get(self.status, STATUS_MESSAGES[ClaudeAnalysisStatus.PROVIDER_ERROR])

    def as_response(self) -> dict:
        return {
            'status': self.status,
            'model': self.model,
            'analyzed_at': self.analyzed_at,
            'latency_ms': self.latency_ms,
            'usage': {
                'input_tokens': self.input_tokens,
                'output_tokens': self.output_tokens,
            },
            'result': self.result,
            'detail': self.detail,
        }


def _text(value, field: str, max_length: int = 1200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MalformedClaudeResponse(f'{field} must be a non-empty string.')
    return value.strip()[:max_length]


def _text_list(value, field: str, min_items: int = 0, max_items: int = 20) -> list[str]:
    if not isinstance(value, list):
        raise MalformedClaudeResponse(f'{field} must be a list.')
    cleaned = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise MalformedClaudeResponse(f'{field} contains an invalid item.')
        text = item.strip()[:600]
        if text not in cleaned:
            cleaned.append(text)
    if len(cleaned) < min_items:
        raise MalformedClaudeResponse(f'{field} has too few items.')
    return cleaned[:max_items]


def _enum(value, field: str, choices: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise MalformedClaudeResponse(f'{field} is not a supported value.')
    return value


def _code(value, field: str) -> str:
    if not isinstance(value, str) or value not in CONDITION_CODES:
        raise MalformedClaudeResponse(f'{field} is not a supported category.')
    return value


def _code_list(value, field: str, max_items: int = 4) -> list[str]:
    if not isinstance(value, list):
        raise MalformedClaudeResponse(f'{field} must be a list.')
    cleaned = []
    for item in value:
        code = _code(item, field)
        if code not in cleaned:
            cleaned.append(code)
    return cleaned[:max_items]


def _normalize_result(tool_input: dict) -> dict:
    if not isinstance(tool_input, dict):
        raise MalformedClaudeResponse('The tool input is not an object.')

    image_suitability = _enum(
        tool_input.get('image_suitability'), 'image_suitability',
        IMAGE_SUITABILITY_STATUSES,
    )
    screening_eligibility = _enum(
        tool_input.get('screening_eligibility'), 'screening_eligibility',
        SCREENING_ELIGIBILITY_STATUSES,
    )

    dog_present = tool_input.get('dog_present')
    if not isinstance(dog_present, bool):
        raise MalformedClaudeResponse('dog_present must be a boolean.')
    skin_area_visible = tool_input.get('skin_area_visible')
    if not isinstance(skin_area_visible, bool):
        raise MalformedClaudeResponse('skin_area_visible must be a boolean.')
    subject_scale = _enum(
        tool_input.get('subject_scale'), 'subject_scale', SUBJECT_SCALE_VALUES,
    )
    lesion_visibility = _enum(
        tool_input.get('lesion_visibility'), 'lesion_visibility',
        LESION_VISIBILITY_VALUES,
    )
    abnormality_visible = tool_input.get('abnormality_visible')
    if not isinstance(abnormality_visible, bool):
        raise MalformedClaudeResponse('abnormality_visible must be a boolean.')

    # Fail-closed downgrade (only ever downgrades): a photo without a dog,
    # whose skin/fur area is not sufficiently visible, whose subject is too
    # far away, whose lesion is not clearly visible, or whose skin appears
    # normal can never remain SUITABLE no matter what Claude claimed for
    # image_suitability.
    if not dog_present:
        image_suitability = 'NOT_DOG_SKIN'
        screening_eligibility = SCREENING_ELIGIBILITY_NOT_ELIGIBLE
    elif (
        not skin_area_visible
        and image_suitability == IMAGE_SUITABILITY_SUITABLE
    ):
        image_suitability = 'SKIN_NOT_VISIBLE'
        screening_eligibility = SCREENING_ELIGIBILITY_NOT_ELIGIBLE
    elif (
        subject_scale == SUBJECT_SCALE_FAR_AWAY
        and image_suitability in (
            IMAGE_SUITABILITY_SUITABLE,
            'NO_VISIBLE_LESIONS',
        )
    ):
        image_suitability = 'SKIN_NOT_VISIBLE'
        screening_eligibility = SCREENING_ELIGIBILITY_NOT_ELIGIBLE
    elif (
        lesion_visibility != LESION_VISIBILITY_CLEAR
        and image_suitability == IMAGE_SUITABILITY_SUITABLE
    ):
        image_suitability = 'NO_VISIBLE_LESIONS'
        screening_eligibility = SCREENING_ELIGIBILITY_NOT_ELIGIBLE
    elif (
        not abnormality_visible
        and image_suitability == IMAGE_SUITABILITY_SUITABLE
    ):
        image_suitability = 'NO_VISIBLE_LESIONS'
        screening_eligibility = SCREENING_ELIGIBILITY_NOT_ELIGIBLE

    expected_eligibility = (
        SCREENING_ELIGIBILITY_ELIGIBLE
        if image_suitability == IMAGE_SUITABILITY_SUITABLE
        else SCREENING_ELIGIBILITY_NOT_ELIGIBLE
    )
    if screening_eligibility != expected_eligibility:
        raise MalformedClaudeResponse(
            'image_suitability and screening_eligibility are inconsistent.',
        )

    visible_features = _text_list(
        tool_input.get('visible_features'), 'visible_features',
        min_items=1, max_items=12,
    )

    image_quality = tool_input.get('image_quality')
    if not isinstance(image_quality, dict):
        raise MalformedClaudeResponse('image_quality must be an object.')
    adequate = image_quality.get('adequate')
    if not isinstance(adequate, bool):
        raise MalformedClaudeResponse('image_quality.adequate must be a boolean.')
    quality_observations = _text_list(
        image_quality.get('observations'), 'image_quality.observations',
        min_items=1, max_items=6,
    )

    closest_match = _code(tool_input.get('comparison_label'), 'comparison_label')
    other_possibilities = [
        code for code in _code_list(
            tool_input.get('other_possibilities'), 'other_possibilities', max_items=4,
        )
        if code != closest_match
    ]
    unclear = tool_input.get('unclear')
    if not isinstance(unclear, bool):
        raise MalformedClaudeResponse('unclear must be a boolean.')
    if closest_match == 'UNCLEAR':
        unclear = True
    if not dog_present:
        # Nothing can be compared without a dog in the frame.
        closest_match = 'UNCLEAR'
        other_possibilities = []
        unclear = True
    rationale = _text(tool_input.get('rationale'), 'rationale')

    if image_suitability == IMAGE_SUITABILITY_SUITABLE:
        if not dog_present or not skin_area_visible:
            # Unreachable after the downgrade above; guards future refactors
            # so a SUITABLE result can never escape without both facts.
            raise MalformedClaudeResponse(
                'A SUITABLE image must show a dog with a visible skin area.',
            )
        if not abnormality_visible:
            # Unreachable after the downgrade above; a normal-looking photo
            # must never be approved for on-device screening.
            raise MalformedClaudeResponse(
                'A SUITABLE image must show a visible abnormality.',
            )
        if subject_scale == SUBJECT_SCALE_FAR_AWAY:
            # Unreachable after the downgrade above; a far-away subject must
            # never be approved for on-device screening.
            raise MalformedClaudeResponse(
                'A SUITABLE image cannot be FAR_AWAY.',
            )
        if lesion_visibility != LESION_VISIBILITY_CLEAR:
            # Unreachable after the downgrade above; only a clear lesion may
            # be approved for on-device screening.
            raise MalformedClaudeResponse(
                'A SUITABLE image must show a CLEAR lesion.',
            )
        if not adequate:
            raise MalformedClaudeResponse(
                'A SUITABLE image must have adequate image quality.',
            )
        if closest_match not in SUPPORTED_CONDITION_CODES:
            raise MalformedClaudeResponse(
                'A SUITABLE image must have a supported condition pattern.',
            )
        if unclear:
            raise MalformedClaudeResponse(
                'A SUITABLE image cannot be marked unclear.',
            )
    elif image_suitability == 'POOR_QUALITY' and adequate:
        raise MalformedClaudeResponse(
            'A POOR_QUALITY image cannot have adequate image quality.',
        )
    elif image_suitability == 'NO_VISIBLE_LESIONS' and not adequate:
        raise MalformedClaudeResponse(
            'NO_VISIBLE_LESIONS requires clearly visible skin and adequate image quality.',
        )

    vet_recommendation = _text(
        tool_input.get('vet_recommendation'), 'vet_recommendation',
    )

    return {
        'image_suitability': image_suitability,
        'screening_eligibility': screening_eligibility,
        'screening_message': SCREENING_MESSAGES[image_suitability],
        'dog_present': dog_present,
        'skin_area_visible': skin_area_visible,
        'subject_scale': subject_scale,
        'lesion_visibility': lesion_visibility,
        'abnormality_visible': abnormality_visible,
        'visible_features': visible_features,
        'image_quality': {
            'adequate': adequate,
            'observations': quality_observations,
        },
        'condition_assessment': {
            'closest_match': closest_match,
            'other_possibilities': other_possibilities,
            'unclear': unclear,
            'rationale': rationale,
        },
        'vet_recommendation': vet_recommendation,
    }


def _usage_value(usage: dict, key: str) -> int | None:
    value = usage.get(key)
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _provider_error_status(response) -> str:
    if response.status_code in (401, 403):
        # The key is configured but Anthropic rejected it — that is a
        # provider/credentials failure, NOT a missing-key NOT_CONFIGURED.
        return ClaudeAnalysisStatus.PROVIDER_ERROR
    if response.status_code in (408, 504):
        return ClaudeAnalysisStatus.TIMEOUT
    if response.status_code == 529:
        return ClaudeAnalysisStatus.RATE_LIMITED
    if response.status_code == 429:
        try:
            body = response.json()
        except ValueError:
            body = {}
        error = body.get('error') if isinstance(body, dict) else {}
        error_type = str(error.get('type', '')) if isinstance(error, dict) else ''
        message = str(error.get('message', '')).lower() if isinstance(error, dict) else ''
        if (
            error_type in ('billing_error', 'quota_exceeded')
            or 'quota' in message
            or 'credit' in message
        ):
            return ClaudeAnalysisStatus.QUOTA_EXHAUSTED
        return ClaudeAnalysisStatus.RATE_LIMITED
    return ClaudeAnalysisStatus.PROVIDER_ERROR


class ClaudeVisionService:
    """Call the Anthropic Messages API for an image-screening gate.

    This service runs before the on-device classifier. Only a result with
    image_suitability=SUITABLE and screening_eligibility=ELIGIBLE may proceed.
    It never compares its output with the on-device prediction; the
    deterministic comparison happens after both results exist.
    """

    @classmethod
    def analyze(cls, image) -> ClaudeVisionOutcome:
        model = settings.ANTHROPIC_MODEL
        started = time.monotonic()

        if not settings.ANTHROPIC_API_KEY:
            outcome = cls._outcome(
                ClaudeAnalysisStatus.NOT_CONFIGURED, model, started,
            )
            logger.warning(
                'Claude vision skipped status=%s model=%s latency_ms=%s',
                outcome.status, outcome.model, outcome.latency_ms,
            )
            return outcome

        payload = {
            'model': model,
            'max_tokens': settings.ANTHROPIC_MAX_TOKENS,
            'temperature': 0,
            'system': SYSTEM_PROMPT,
            'tools': [FINDINGS_TOOL],
            'tool_choice': {'type': 'tool', 'name': TOOL_NAME},
            'messages': [
                {
                    'role': 'user',
                    'content': [
                        {
                            'type': 'image',
                            'source': {
                                'type': 'base64',
                                'media_type': image.content_type,
                                'data': base64.b64encode(image.content).decode('ascii'),
                            },
                        },
                        {'type': 'text', 'text': USER_PROMPT},
                    ],
                },
            ],
        }
        headers = {
            'x-api-key': settings.ANTHROPIC_API_KEY,
            'anthropic-version': settings.ANTHROPIC_API_VERSION,
            'content-type': 'application/json',
        }

        try:
            response = requests.post(
                settings.ANTHROPIC_API_URL,
                headers=headers,
                json=payload,
                timeout=(5, settings.ANTHROPIC_TIMEOUT_SECONDS),
            )
        except requests.Timeout:
            return cls._log_and_return(
                cls._outcome(ClaudeAnalysisStatus.TIMEOUT, model, started),
            )
        except requests.RequestException as exc:
            logger.warning(
                'Claude vision transport error type=%s model=%s',
                type(exc).__name__, model,
            )
            return cls._log_and_return(
                cls._outcome(ClaudeAnalysisStatus.PROVIDER_ERROR, model, started),
            )

        if response.status_code >= 400:
            status = _provider_error_status(response)
            logger.warning(
                'Claude vision provider status=%s http_status=%s model=%s latency_ms=%s',
                status, response.status_code, model,
                int((time.monotonic() - started) * 1000),
            )
            detail_override = (
                API_KEY_REJECTED_DETAIL
                if response.status_code in (401, 403) else None
            )
            return cls._outcome(
                status, model, started, detail_override=detail_override,
            )

        try:
            body = response.json()
        except ValueError:
            return cls._log_and_return(
                cls._outcome(ClaudeAnalysisStatus.MALFORMED_RESPONSE, model, started),
            )

        usage = body.get('usage') if isinstance(body, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        input_tokens = _usage_value(usage, 'input_tokens')
        output_tokens = _usage_value(usage, 'output_tokens')

        blocks = body.get('content') if isinstance(body, dict) else None
        tool_block = None
        if isinstance(blocks, list):
            for block in blocks:
                if (
                    isinstance(block, dict)
                    and block.get('type') == 'tool_use'
                    and block.get('name') == TOOL_NAME
                ):
                    tool_block = block
                    break

        if tool_block is None:
            return cls._log_and_return(cls._outcome(
                ClaudeAnalysisStatus.MALFORMED_RESPONSE, model, started,
                input_tokens=input_tokens, output_tokens=output_tokens,
            ))

        try:
            result = _normalize_result(tool_block.get('input'))
        except MalformedClaudeResponse:
            return cls._log_and_return(cls._outcome(
                ClaudeAnalysisStatus.MALFORMED_RESPONSE, model, started,
                input_tokens=input_tokens, output_tokens=output_tokens,
            ))

        return cls._log_and_return(cls._outcome(
            ClaudeAnalysisStatus.OK, model, started,
            result=result,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ))

    @staticmethod
    def _outcome(status, model, started, **kwargs) -> ClaudeVisionOutcome:
        return ClaudeVisionOutcome(
            status=status,
            model=model,
            analyzed_at=timezone.now(),
            latency_ms=int((time.monotonic() - started) * 1000),
            **kwargs,
        )

    @staticmethod
    def _log_and_return(outcome: ClaudeVisionOutcome) -> ClaudeVisionOutcome:
        logger.info(
            'Claude vision status=%s model=%s latency_ms=%s input_tokens=%s output_tokens=%s',
            outcome.status, outcome.model, outcome.latency_ms,
            outcome.input_tokens, outcome.output_tokens,
        )
        return outcome

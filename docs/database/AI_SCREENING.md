# ai_screening.md

> Module: AI Screening
> Version: 1.2
> Status: Implemented
> Depends On:
>
> - pet.md
> - consultation.md

---

# Overview

The AI Screening module provides preliminary canine skin disease screening using
an on-device EfficientNetB0 classifier (TensorFlow.js). The backend first runs an
image-validation gate through the Anthropic API; only a suitable, eligible image
with a visible abnormality proceeds to the classifier.

Both outputs are decision support only. They never replace veterinarian
diagnosis, and they are never merged into a combined probability.

Screening may be performed by:

- Pet Owner (Mobile Application)
- Veterinarian (Web Application)

AI Screening records become part of the pet's medical history.

---

# Implementation Status (v1.2)

Implemented in `backend/ai_screenings/` (Django app `ai_screenings`).

Implemented tables: `DISEASE`, `AI_SCREENING`, `AI_SCREENING_IMAGE`.
Seeded diseases: `ALLERGIC_DERMATITIS`, `BACTERIAL`, `FUNGAL`, `HOTSPOT`, `MANGE`
(codes match `mobile/ai/constants/classes.ts`).

Implemented links:

- `APPOINTMENT.APT_SCREENING_ID` → `AI_SCREENING.AIS_ID` (NULL) — the scan result
  attached to an appointment, so veterinarians see it and post-consultation
  verification/training datasets can join both records.
- Owner endpoints: `GET/POST /api/owner/screenings/`.
- Independent image review: `POST /api/owner/screenings/vision-analysis/`.
- Booking gate: owner bookings (`POST /api/owner/appointments/`) require a
  `screening_id` belonging to the booked pet, otherwise `403`.

Deviations from the original specification (deliberate):

| Spec | Implemented | Reason |
|------|-------------|--------|
| — | `DISEASE.DIS_CODE` (unique) added | Stable machine label for on-device predictions |
| — | `AI_SCREENING.AIS_SOURCE` (`DEVICE` only) added | Original spec allowed no source flag; `MOCK` was retired in `ai_screenings.0003` |
| — | `AI_SCREENING.AIS_IS_CORRECT`, `AIS_COMPARED_DIAGNOSIS`, `AIS_COMPARED_AT` added | Post-consultation AI-vs-vet verdict for ML training sets |
| — | Claude review fields added to `AI_SCREENING` | Store the second independent output, usage metadata, and deterministic comparison separately |
| `CON_ID` FK → CONSULTATION | Implemented (`ON DELETE SET NULL`) | Set when the linked consultation is saved with a diagnosis |
| `AI_SCREENING_IMAGE` | One-to-many (1..5 rows per screening, ordered by `ASI_ORDER`; cover = order 0) | Multi-image sessions added by migration `ai_screenings/0009`; legacy single-image screenings keep one row |
| `USR_ID` NOT NULL | nullable (`ON DELETE SET NULL`) | Preserve dataset rows if a user row is hard-deleted |
| — | `APPOINTMENT.APT_SCREENING_ID` added | Booking gate + vet visibility (see above) |

Creation flow:

1. The mobile app prepares one 512 px JPEG per photo (slot grid; up to
   `MAX_SCREENING_IMAGES = 5` photos) and, as each photo is added, sends it to
   the backend image-validation gate. Exactly 2 photos is rejected in both the
   UI and the API.
2. `POST /api/owner/screenings/vision-analysis/` accepts exactly one photo per
   call, validates it, calls Anthropic, and returns a signed result token bound
   to the owner and that photo's SHA-256. Nothing is persisted by this
   endpoint. Each photo has its own status: Pending, Validating, Valid,
   Invalid.
3. A photo whose gate returns `image_suitability = SUITABLE`,
   `screening_eligibility = ELIGIBLE`, a non-`FAR_AWAY` `subject_scale`, and
   `lesion_visibility = CLEAR` is marked Valid, and the mobile app runs
   the on-device classifier on that JPEG — one complete 5-class score vector
   per photo. A run needs at least 3 Valid photos (`MIN_VALID_IMAGES = 3`); a
   photo whose inference fails is marked Invalid and blocks the run until it is
   removed or replaced — it is never silently excluded.
4. The consolidated result is the arithmetic mean of the complete per-photo
   vectors: `S(c) = (1/N) * sum over the N valid photos` (denominator = actual
   number of valid photos). Top-1/Top-3 are ranked from the mean vector; there
   is no majority voting, no averaging of Top-1 labels, and no fusion with
   Claude. One run creates exactly one screening record.
5. The mobile app posts the on-device result to `POST /api/owner/screenings/`
   as multipart form data with the Valid photos (the `image` field repeated
   once per photo), the signed tokens (`claude_tokens`), per-photo score
   vectors (`image_scores`), the mean vector (`aggregated_scores`), and the
   session counts (`image_count`, `valid_image_count`).
6. The backend validates every photo once, stores every Valid photo,
   recomputes the mean from `image_scores` (rejecting a mismatch > 0.5), and
   records both outputs plus the deterministic cross-analysis on exactly one
   screening row.

If the gate rejects the image, the classifier is not run and no prediction is
shown. If the gate fails, the classifier is not run and the owner gets a retry
or error message. A failed or non-eligible token cannot be saved. If the
on-device analysis fails after approval, no prediction is fabricated and the
screening is not saved. Historical image-less screenings remain readable with
`AIS_CLAUDE_STATUS = NOT_REQUESTED`.

Verdict flow: when a consultation linked to the appointment is saved with a
diagnosis, `consultations` signals call `record_comparison()` — a normalized
substring match of the disease name in the diagnosis sets `AIS_IS_CORRECT`
and records `AIS_COMPARED_DIAGNOSIS`/`AIS_COMPARED_AT`, plus the `CON_ID`
link. Receptionist web screens display the verdict next to the AI result.

---

# Entity

## DISEASE

Purpose

Stores all supported canine skin diseases recognized by the AI model.

Using a lookup table standardizes prediction names.

---

## Attributes

| Column | Type | Constraints |
|---------|------|-------------|
| DIS_ID | UUID | PK |
| DIS_NAME | VARCHAR(150) | NOT NULL, UNIQUE |
| DIS_DESCRIPTION | TEXT | NULL |
| DIS_SEVERITY | ENUM | NULL |
| DIS_CREATED_AT | TIMESTAMP | DEFAULT NOW() |

---

# Severity Enum

LOW

MODERATE

HIGH

UNKNOWN

---

# Business Rules

Disease names must be unique.

Only Super Admin may manage diseases.

Diseases represent AI prediction labels only.

---

# Relationships

DISEASE

1

↓

Many

↓

AI_SCREENING

---

# Entity

## AI_SCREENING

Purpose

Stores every AI prediction generated by the mobile application.

AI Screening exists independently of Consultations.

If the owner later visits a clinic, the screening may be linked to a Consultation.

---

## Attributes

| Column | Type | Constraints |
|---------|------|-------------|
| AIS_ID | UUID | PK |
| PET_ID | UUID | FK → PET |
| DIS_ID | UUID | FK → DISEASE |
| CON_ID | UUID | FK → CONSULTATION, NULL |
| USR_ID | UUID | FK → USER |
| AIS_SOURCE | ENUM | DEFAULT `DEVICE` |
| AIS_CONFIDENCE | DECIMAL(5,2) | NOT NULL |
| AIS_MODEL_VERSION | VARCHAR(50) | NOT NULL |
| AIS_INFERENCE_TIME_MS | INTEGER | NULL |
| AIS_DEVICE | VARCHAR(100) | NULL |
| AIS_STATUS | ENUM | NOT NULL |
| AIS_IS_CORRECT | BOOLEAN | NULL (verdict, set post-consultation) |
| AIS_COMPARED_DIAGNOSIS | TEXT | NULL |
| AIS_COMPARED_AT | TIMESTAMP | NULL |
| AIS_CLAUDE_STATUS | ENUM | DEFAULT `NOT_REQUESTED` |
| AIS_CLAUDE_MODEL | VARCHAR(100) | NULL |
| AIS_CLAUDE_RESULT | JSONB | NULL |
| AIS_CLAUDE_ANALYZED_AT | TIMESTAMP | NULL |
| AIS_CLAUDE_LATENCY_MS | INTEGER | NULL |
| AIS_CLAUDE_INPUT_TOKENS | INTEGER | NULL |
| AIS_CLAUDE_OUTPUT_TOKENS | INTEGER | NULL |
| AIS_CROSS_ANALYSIS_STATUS | ENUM | DEFAULT `INSUFFICIENT_EVIDENCE` |
| AIS_CROSS_ANALYSIS_SUMMARY | TEXT | NULL |
| AIS_AGGREGATED_SCORES | JSONB | NULL — consolidated mean score vector (percent, class order); `null` for legacy single-image/image-less screenings (added in migration `ai_screenings/0009`) |
| AIS_IMAGE_COUNT | INTEGER | NULL — photos in the session when the run started; `null` for legacy screenings (added in `0009`) |
| AIS_VALID_IMAGE_COUNT | INTEGER | NULL — photos actually analyzed (equals the uploaded file count in a multi-image request); `null` for legacy screenings (added in `0009`) |
| AIS_CREATED_AT | TIMESTAMP | DEFAULT NOW() |

`AIS_CLAUDE_RESULT` stores the normalized review, including the
`dog_present`, `skin_area_visible`, `subject_scale`, `lesion_visibility`, and
`abnormality_visible` gate facts; the new facts need no schema change. A
`lesion_visibility` of `NONE` or `SUBTLE` on a `SUITABLE` claim is stored as
`NO_VISIBLE_LESIONS` / `NOT_ELIGIBLE`.

---

# Screening Status

PENDING_REVIEW

REVIEWED

CONFIRMED

DISMISSED

---

# Claude Review Status

NOT_REQUESTED

OK

NOT_CONFIGURED

TIMEOUT

RATE_LIMITED

QUOTA_EXHAUSTED

MALFORMED_RESPONSE

PROVIDER_ERROR

---

# Cross-Analysis Status

COMPATIBLE

DIFFERENT

INSUFFICIENT_EVIDENCE

`COMPATIBLE` means the two independent outputs pointed to the same category and
the review considered the image adequate. It does not confirm a diagnosis.
`DIFFERENT` means the closest categories differed. `INSUFFICIENT_EVIDENCE`
covers missing, failed, unclear, or inadequate reviews.

---

# Business Rules

Every AI Screening belongs to one Pet.

AI Screening may exist without a Consultation.

Only the Pet Owner who owns the Pet may create AI Screenings.

Only on-device (`DEVICE`) screenings may be created; mock screenings are rejected.

Veterinarians may review AI results.

AI predictions and both AI outputs are immutable.

Model version must always be recorded.

A new screening has 1-5 images (1 = legacy single-image flow, 3-5 =
multi-image flow; exactly 2 is rejected and more than 5 is rejected). A run
requires at least 3 Valid photos (`MIN_VALID_IMAGES = 3`). Each image is
validated (MIME, file signature, size, pixel count) before it is sent to the
review service or stored.

The signed Claude result token is bound to the owner and the image SHA-256; it
expires after the configured lifetime. A token cannot be reused with a different
image or user. Only an `OK` token with `image_suitability = SUITABLE`,
`screening_eligibility = ELIGIBLE`, `abnormality_visible = true`,
`subject_scale` in `CLOSE_UP`/`MID_RANGE`, and `lesion_visibility = CLEAR`
can be saved; failed or rejected tokens return `400` and do not create a
screening.

The AI-vs-vet verdict (`AIS_IS_CORRECT`) is computed once, when the linked
consultation's diagnosis is saved.

---

# Relationships

PET

1

↓

Many

↓

AI_SCREENING

CONSULTATION

1

↓

Many

↓

AI_SCREENING

USER

1

↓

Many

↓

AI_SCREENING

DISEASE

1

↓

Many

↓

AI_SCREENING

---

# Entity

## AI_SCREENING_IMAGE

Purpose

Stores each photo submitted for a screening (1-5 rows). The same image bytes
are used by the on-device classifier and by the backend review.

Relationship: one-to-many with `AI_SCREENING` (1..5 rows; reverse relation
ordered by `ASI_ORDER`, unique together (`AIS_ID`, `ASI_ORDER`)). Migration
`ai_screenings/0009` changed `AIS_ID` from a one-to-one field (related_name
`image`) to a foreign key (related_name `images`) and added `ASI_ORDER`,
`ASI_SCORES`, and `ASI_CLAUDE_RESULT`. The first valid photo (`ASI_ORDER =
0`) is the cover: its Claude token/result populate the screening-level
`AIS_CLAUDE_*` fields and the deterministic cross-analysis. Every photo keeps
its own review result (`ASI_CLAUDE_RESULT`) and its own score vector
(`ASI_SCORES`).

---

## Attributes

| Column | Type | Constraints |
|---------|------|-------------|
| ASI_ID | UUID | PK |
| AIS_ID | UUID | FK → AI_SCREENING (unique with `ASI_ORDER`) |
| ASI_ORDER | INTEGER | NOT NULL, DEFAULT 0 — slot index within the session (0 = cover); added in migration `ai_screenings/0009` |
| ASI_URL | TEXT | NOT NULL |
| ASI_STORAGE_PATH | VARCHAR(500) | NOT NULL |
| ASI_CONTENT_TYPE | VARCHAR(50) | NOT NULL |
| ASI_SIZE_BYTES | INTEGER | NOT NULL |
| ASI_SHA256 | VARCHAR(64) | NOT NULL, INDEXED |
| ASI_SCORES | JSONB | NULL — complete 5-class score vector for this photo (percent, 0-100, class order); `null` for legacy single-image rows (added in `0009`) |
| ASI_CLAUDE_RESULT | JSONB | NULL — this photo's own independent Claude review result; `null` for legacy single-image rows (added in `0009`) |
| ASI_CREATED_AT | TIMESTAMP | DEFAULT NOW() |

---

# Business Rules

A screening created through the current flow contains 1-5 images: 1 photo
(legacy single-image flow) or 3-5 photos (multi-image flow; exactly 2 photos
is rejected with `400`, and more than 5 is rejected with `400`). A run
requires at least 3 Valid photos (`MIN_VALID_IMAGES = 3`); a photo whose
on-device inference fails is marked Invalid and blocks the run until it is
removed or replaced — it is never silently excluded. One run creates exactly
one `AI_SCREENING` row, not one record per photo. Legacy single-image and
image-less screenings keep `null` in `AIS_AGGREGATED_SCORES`,
`AIS_IMAGE_COUNT`, and `AIS_VALID_IMAGE_COUNT`.

Local Django media storage is used for screening images (`screening-images` bucket directory under `MEDIA_ROOT`).

The image URL and storage path are stored separately so either backend can be
used.

Images are immutable once stored.

Images cannot be deleted once a Consultation references the AI Screening.

---

# Validation Rules

Confidence must be between 0 and 100.

Only active pets may be screened.

Only the Pet Owner may submit images for their own pets.

Only Veterinarians may change AI Screening status.

---

# Indexes

IDX_AI_PET

IDX_AI_DISEASE

IDX_AI_USER

IDX_AI_CONSULTATION

IDX_AI_STATUS

---

# AI Workflow

Pet Owner

↓

Select Pet

↓

Capture 1 or 3-5 Photos

↓

Prepare One 512 px JPEG per Photo

↓

Per-Photo Claude Image Review (one vision-analysis call per photo)

+

On-device EfficientNetB0 Inference on every Valid photo

↓

Mean-Vector Consolidation (one consolidated result)

↓

Display Consolidated Result + Care Guidelines

↓

Save AI Screening (1-5 photos + both outputs, one record per run)

↓

(Optional)

Book Appointment

↓

Veterinarian Reviews AI Screening

↓

Consultation

↓

Medical Record

---

# Summary

Tables

• DISEASE

• AI_SCREENING

• AI_SCREENING_IMAGE

Dependencies

• PET

• USER

• CONSULTATION

• Anthropic API (image-validation gate before on-device screening)

Used By

• Owner Mobile Application

• Veterinarian Dashboard

• Reports

• Medical History
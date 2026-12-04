# AI_MODULE.md

> Version: 1.1
> Project: XPawSure
> AI Module: Canine Skin Disease Screening
> Deployment: TensorFlow.js (on-device) + Anthropic API (backend image-validation gate)
> Last Updated: October 2026

---

# 1. Purpose

This document defines the architecture, responsibilities, implementation guidelines, deployment strategy, and operational workflow of the XPawSure Artificial Intelligence module.

The AI module provides **preliminary screening** of canine skin conditions using
image classification. It has two independent components:

1. A backend image-validation gate produced by Claude through the Anthropic
   Messages API.
2. An on-device EfficientNetB0 classifier served by TensorFlow.js.

The image-validation gate runs first. Only a `SUITABLE` image with
`screening_eligibility: ELIGIBLE` proceeds to the on-device classifier. The
components remain independent, and their outputs are displayed side by side
when both exist. They are never averaged, fused, or converted into a combined
disease probability. Agreement between them is not confirmation.

The AI module is designed to assist pet owners and veterinarians and **must never replace professional veterinary diagnosis**.

---

# 2. Objectives

The AI subsystem aims to:

- Detect common canine skin diseases
- Provide fast preliminary screening
- Keep the classifier fully on-device
- Produce on-device confidence scores
- Validate that a photo is suitable and shows a potentially supported skin
  disease before running the classifier
- Offer a separate, non-diagnostic structured image review
- Keep both outputs independent and auditable
- Reduce consultation time
- Improve record consistency
- Integrate seamlessly with the mobile application

---

# 3. AI Responsibilities

On-device classifier responsibilities:

- Image preprocessing
- Running TensorFlow.js inference
- Returning prediction probabilities
- Returning confidence score
- Returning top predictions
- Recording model metadata
- Applying the existing uncertainty and image-quality thresholds

Backend image-validation responsibilities:

- Validate the single uploaded image
- Call Anthropic with a structured, non-diagnostic tool schema
- Decide `image_suitability` and `screening_eligibility`
- Return an owner-facing screening message, visible features, image-quality
  observations, condition assessment, and a veterinary recommendation
- Record provider status, latency, token usage, and model ID
- Reject malformed or inconsistent gate responses without inventing findings
- Produce a deterministic cross-analysis status only after both outputs exist

The AI module is NOT responsible for:

- Medical diagnosis
- Treatment recommendations
- Prescription generation
- Veterinary decision making
- Cloud training
- Dataset management
- Combining the two outputs into one score

---

# 4. Supported Diseases

Current Version (fixed output index order)

1. Allergic Dermatitis (`ALLERGIC_DERMATITIS`)
2. Bacterial (`BACTERIAL`)
3. Fungal (`FUNGAL`)
4. Hotspot (`HOTSPOT`)
5. Mange (`MANGE`)

The order is defined once in `mobile/ai/constants/classes.ts` and must match the
trained model. Changing it silently changes the meaning of every prediction.

Future versions may include additional classes, but the current five-class
output contract must remain stable until a new model is trained and validated.

---

# 5. AI System Architecture

```
Camera / Gallery

↓

Capture Up to 5 Photos (slot grid)

↓

Prepare One 512 px JPEG per Photo

↓

Claude Vision image-validation gate — one call per photo
(MIME + signature + size check, structured tool call; each call
returns a signed token bound to owner + image SHA-256;
per-photo status: Pending → Validating → Valid / Invalid)

↓

Suitable + eligible + visible abnormality?
        │
   ┌────┴────┐
   │ No      │ Yes
   ↓         ↓
Show gate   EfficientNetB0 (TensorFlow.js) on every Valid photo
result      Preprocessing → softmax → one complete 5-class score
            vector per photo (percent, 0-100, 2 dp)
   │         │
   └────┬────┘
        ↓
Run needs at least 3 Valid photos (MIN_VALID_IMAGES = 3);
exactly 2 photos is never a valid session size (UI and API → 400)
        ↓
Consolidated result = arithmetic mean of the complete vectors:
S(c) = (1/N) * sum over the N valid photos
(denominator = actual number of valid photos; Top-1/Top-3 ranked
 from the mean vector — no majority voting, no averaging of Top-1
 labels, no fusion with Claude)
        ↓
Display one consolidated prediction/confidence, one Care
Guidelines card, and Claude's independent findings
        ↓
Save Valid photos + one screening record per run
(on Save, or before booking)
        ↓
Backend records deterministic cross-analysis for audit
```

If the gate rejects a photo, it is marked Invalid and blocks the run until it
is removed or replaced — it is never silently excluded; the classifier is not
run on it. If the gate fails, the classifier is not run and the owner gets a
retry or error message. If the classifier fails on a photo after approval,
that photo is marked Invalid and blocks the run the same way; no prediction is
fabricated and the Claude findings remain visible. No findings are fabricated
for a failed review.

---

# 6. Image Acquisition

Images are captured using the device camera.

Requirements:

- Clear lighting
- Single affected skin region
- No motion blur
- Focused image
- Visible lesion

The application should warn users if image quality is poor.

---

# 7. Image Validation

Before inference, validate:

- Image format
- Resolution
- File size
- Color channels
- Corrupted files

Invalid images must never reach the inference engine.

---

# 8. Image Preprocessing

The preprocessing pipeline must match the training pipeline exactly.

Typical preprocessing:

1. Resize image
2. Convert RGB
3. Normalize pixel values
4. Convert to tensor
5. Feed into the on-device TensorFlow.js model

Example input size:

224 × 224

Changing preprocessing requires retraining or validating the model.

---

# 9. Model Architecture

Current Production Model

Base Architecture

- EfficientNetB0

Deployment Format

- TensorFlow.js Layers model (bundled `model.json` + `weights.bin`)

Runtime

- Mobile only (`mobile/ai/services/tensorflow.service.ts`)
- No TensorFlow.js classifier inference runs in Django

Future model upgrades may replace EfficientNetB0 provided the input shape,
five-class output order, preprocessing, and uncertainty thresholds remain
compatible.

---

# 10. Model Inputs

Input Type

RGB Image

Input Size

224 × 224

Data Type

Float32

Batch Size

1

Input preprocessing must remain identical across training and inference.

---

# 11. Model Outputs

The model returns:

- Predicted class
- Confidence score
- Probability distribution
- Top predicted classes

Example

```
Prediction

Mange

Confidence

97.84%

Top Predictions

1. Mange

2. Fungal Infection

3. Hot Spot
```

---

# 12. Confidence Threshold

Recommended thresholds

95–100%

Very High Confidence

90–94%

High Confidence

80–89%

Moderate Confidence

Below 80%

Low confidence — reported as-is; does not block screening

Screening decision: similarity ≥ 30% → Possible Condition Detected; 10–<30% → Unable to Determine; < 10% → Not a Skin Image. Similarity is a separate safety score, not disease confidence.

Confidence thresholds may be adjusted after clinical evaluation.

---

# 13. Inference Workflow

```
Capture 1 or 3-5 Photos (slot grid; exactly 2 rejected)

↓

Prepare One 512 px JPEG per Photo

↓

POST /api/owner/screenings/vision-analysis/ once per photo
(Claude gate; one signed token per photo; nothing persisted)

↓

Per photo: SUITABLE + ELIGIBLE + abnormality_visible: true
           + subject_scale in CLOSE_UP/MID_RANGE
           + lesion_visibility CLEAR?
   │
   ├─ No → photo marked Invalid; run blocked until the photo is
   │        removed or replaced (never silently excluded)
   │
   └─ Yes → run TensorFlow.js EfficientNetB0 on every Valid photo
                    ↓
             One complete 5-class score vector per photo
                    ↓
        Consolidated result = arithmetic mean of the vectors:
        S(c) = (1/N) * sum over the N valid photos
        (Top-1/Top-3 from the mean vector — no majority voting,
         no averaging of Top-1 labels, no fusion with Claude)
                    ↓
        Display one consolidated result + Care Guidelines card
                    ↓
        Save Valid photos + one screening record per run
        (on Save, or before booking)
                    ↓
        Backend records deterministic cross-analysis
```

Classifier inference occurs entirely on the mobile device. The backend
image-validation review uses the same JPEG bytes but is an independent external
analysis, not a second run of the classifier. The backend never runs the
classifier.

The review findings are no longer rendered as a separate card on the result or
details screens, and cross-analysis is no longer rendered on any mobile screen.
Both outputs are still requested, gated, saved, and recorded
independently — only the display changed: the former review slot shows the
veterinarian-approved Care Guidelines card (static, display-only content),
selected solely by the primary raw AI predicted class and never able to modify
the prediction, confidence, saved result, questionnaire answers, or booking
eligibility. Gate outcome, eligibility, `claude_token` verification, and the
stored cross-analysis record are unchanged and remain audit data exposed by the
API. Agreement between outputs remains non-confirmation.

After a `DISEASE_DETECTED` result, the app offers the supplementary symptom
questionnaire (adaptive question order, early stopping). The on-device
prediction is the **sole primary result**: questionnaire answers are displayed
only as supplementary context on the result screen and are never merged into,
or allowed to modify, the prediction or confidence. The saved record always
contains the raw classifier output.

---

# 14. Backend Integration

The backend receives:

- On-device prediction
- On-device confidence
- On-device model version
- Inference time
- Every Valid photo of the session (1 or 3-5 images; the first Valid photo is
  the cover and populates the screening-level Claude fields)
- Per-photo score vectors (`ASI_SCORES`) and per-photo Claude review results
  (`ASI_CLAUDE_RESULT`), plus the consolidated mean vector
  (`AIS_AGGREGATED_SCORES`) and session counts (`AIS_IMAGE_COUNT`,
  `AIS_VALID_IMAGE_COUNT`)
- Signed summary of the image-validation gate for each photo (only eligible
  results are saved)
- Consultation ID (when later linked)

`prediction` and `confidence` are the raw on-device classifier output. The
mobile app may also send `symptom_answers` — display-ready questionnaire rows
(a JSON array of `{question, answer}` objects, at most 12 rows, each string at
most 300 characters). They are stored verbatim as supplementary display data
for the result/details screens and are never read by the AI path: they cannot
influence prediction, confidence, ranking, review, or booking, and no
questionnaire content is included in any AI prompt.

Before the final create request, the mobile app must call
`POST /api/owner/screenings/vision-analysis/` once per added photo (up to 5
calls per session). That endpoint:

- accepts exactly one photo per call;
- validates its MIME type, decoded format, size, and pixel count;
- calls Anthropic with a structured tool schema;
- returns `image_suitability` and `screening_eligibility`;
- returns a signed token bound to the owner and image SHA-256;
- persists nothing.

The gate returns these internal statuses; the mobile app shows one universal
owner-facing precaution for every non-`SUITABLE` status and keeps the specific
status/reason for internal processing:

- `NOT_DOG_SKIN` → `Not a Dog Image` (only when no dog is visible)
- `SKIN_NOT_VISIBLE` → `Affected Skin Not Visible` (too far away or the affected
  area is not clearly visible)
- `NO_VISIBLE_LESIONS` → `No Visible Skin Concerns` (only when dog skin is
  clearly visible and no obvious lesions are present; this does not rule out
  disease)
- `WOUND_OR_INJURY` → `Possible Wound or Injury` (never described as healthy)
- `POOR_QUALITY` → `Photo Not Clear Enough`
- `UNCERTAIN` → `Unable to Assess`

The universal owner-facing message is:
`For best results, capture a clear, well-lit photo of your dog's skin. Keep the area centered and close enough to see the details.`

Operational failures (`NOT_CONFIGURED`, timeout, rate limit, provider error,
malformed response) are not suitability outcomes and keep their diagnostic
messages.

The review is fail-closed. The prompts require an ordered check — dog present,
skin area visible, whole-frame framing/scale, lesion clarity, quality, and a
visible abnormality — and the backend independently cross-checks the structured
`dog_present`, `skin_area_visible`, `subject_scale`, `lesion_visibility`, and
`abnormality_visible` facts, downgrading any inconsistent `SUITABLE` claim and
rejecting missing, non-boolean, or non-enum facts as `MALFORMED_RESPONSE`.
Normal-looking skin (`abnormality_visible: false`) is downgraded to
`NO_VISIBLE_LESIONS` / `NOT_ELIGIBLE`; a far-away subject
(`subject_scale: FAR_AWAY`) is downgraded to `SKIN_NOT_VISIBLE` /
`NOT_ELIGIBLE` even when the result claims `NO_VISIBLE_LESIONS`; a
`lesion_visibility` of `NONE` or `SUBTLE` is downgraded to
`NO_VISIBLE_LESIONS` / `NOT_ELIGIBLE`; none can pass the gate. Diffuse pink
skin under thin white/light fur, nipples/areolae, fur or saliva staining,
pinpoint dots, and scattered pinpoints without surrounding change are `NONE`
and never `CLEAR`.
`abnormality_visible` records a visible finding only and is not a diagnosis;
`subject_scale` records framing only; `lesion_visibility` records lesion
clarity only. A photo becomes Valid only on a `SUITABLE` + `ELIGIBLE` +
`abnormality_visible: true` result with `subject_scale` in `CLOSE_UP` or
`MID_RANGE` and `lesion_visibility: CLEAR`; `NOT_CONFIGURED` and every other
failure status reject the photo, so the classifier never runs and nothing is
saved without the gate.

A visible dog whose skin cannot be assessed, for example because fur covers the
skin or the affected area is out of frame or too distant, must receive
`SKIN_NOT_VISIBLE` or `UNCERTAIN` rather than `NOT_DOG_SKIN` or
`NO_VISIBLE_LESIONS`. These non-eligible results do not run the on-device
classifier.

None of these outcomes runs the classifier or displays a disease prediction.

The mobile app runs the on-device classifier only on Valid photos. The final
`POST /api/owner/screenings/` request is multipart with the `image` field
repeated once per Valid photo (1 photo = legacy single-image flow, 3-5 photos
= multi-image flow; exactly 2 photos → 400, more than 5 → 400) plus the session
metadata: `claude_tokens` (array aligned with the files; each must verify
against that photo's SHA-256 and be `SUITABLE` + `ELIGIBLE` +
`abnormality_visible: true` with `subject_scale` in `CLOSE_UP` or `MID_RANGE`
and `lesion_visibility: CLEAR` or the whole request → 400), `image_scores`
(one 5-number percent vector per photo),
`aggregated_scores` (5 numbers; the server recomputes the mean from
`image_scores` and rejects a mismatch > 0.5), `image_count`, and
`valid_image_count` (must equal the uploaded photo count). The backend
validates every photo once, stores every Valid photo, and records both AI
outputs on exactly one screening record. It stores the on-device values
without modification and never runs the EfficientNetB0 model.

Anthropic configuration is environment-only:

- `ANTHROPIC_API_KEY`
- `ANTHROPIC_MODEL`
- `ANTHROPIC_TIMEOUT_SECONDS`
- `ANTHROPIC_MAX_TOKENS`

The API key and image bytes are never logged. If the key is absent, the review
status is `NOT_CONFIGURED`; if Anthropic rejects a key that is present
(HTTP 401/403), the status is `PROVIDER_ERROR` with a detail that names the
rejected-key cause. Either way the classifier is not run and the owner sees a
retry/error message. A failed or non-eligible review token cannot be saved.

---

# 15. Database Storage

Each screening record stores:

- On-device prediction and confidence
- On-device model version and inference time
- 1-5 image references (local media storage under `MEDIA_ROOT`), ordered by
  slot (`ASI_ORDER`; the first Valid photo is the cover at order 0)
- Image content type, size, and SHA-256 for each photo
- Per-photo score vector and per-photo Claude review result
- Consolidated mean score vector and session counts (nullable for legacy
  single-image/image-less screenings)
- Claude review status, model, structured result, timestamp, latency, and usage
- Deterministic cross-analysis status and summary
- Timestamp
- Veterinarian
- Consultation

Historical predictions are preserved permanently. Legacy image-less screenings
remain readable.

---

# 16. Model Versioning

Every deployed model requires:

Model Version

Training Date

Dataset Version

Framework Version

TensorFlow.js Version

Accuracy Metrics

Example

```
Model

2.0.0

Dataset

2026.07

TensorFlow.js

4.22

Architecture

EfficientNetB0
```

---

# 17. Performance Metrics

Track:

Accuracy

Precision

Recall

F1 Score

Confusion Matrix

Inference Time

Memory Usage

Model Size

Performance metrics must be documented for every release.

## Verified held-out evaluation (model 2.0.0)

Verified on 2026-10-27 by re-running the model-conversion repo's read-only
scripts (`verify_5class_s42.py`, `verify_mobile_model.py`) on this machine:

- Dataset: `ProcessedDataset224_Clean_5class` — 641 train / 136 validation /
  **143 held-out test images** (920 total; five classes)
- Shipped model: EfficientNetB0 + classification head, seed 42,
  `fine_tuned_best_effnet_clean_5class_s42.keras`, converted to the bundled
  TF.js `model.json` + `weights.bin`
- Test accuracy: **93.71% (134/143)**, test loss 0.3140
- Per-class F1: Allergic Dermatitis 0.889 · Bacterial 0.906 · Fungal 0.967 ·
  Hotspot 0.952 · Mange 0.942 (macro F1 0.931, weighted F1 0.937)
- Confusion matrix (rows = true, columns = predicted):

  |  | AD | Bact | Fung | Hot | Mange |
  | --- | --- | --- | --- | --- | --- |
  | Allergic Dermatitis | 12 | 0 | 0 | 1 | 0 |
  | Bacterial | 1 | 24 | 0 | 0 | 2 |
  | Fungal | 0 | 0 | 29 | 0 | 1 |
  | Hotspot | 1 | 0 | 0 | 20 | 0 |
  | Mange | 0 | 2 | 1 | 0 | 49 |

- Deployment equivalence: the repo's bundled `weights.bin` (330 tensors,
  17,670,816 bytes) executes layer-by-layer identical to the evaluated Keras
  model (checkpoint MAD < 1e-6, same predicted class), so the deployed weights
  are the evaluated weights
- A stale `confusion_matrix.png` in the model repo shows 88.81%; that figure
  belongs to seed 7's run and must not be cited

Evaluation conditions and limitations:

- Single held-out split of a small, dataset-limited corpus (143 images);
  no cross-validation of this release
- Lab-style conditions (224 × 224 JPEG, desktop CPU); real-world photos vary
  in lighting, framing, and camera quality
- These figures are **not** a guarantee of real-world screening accuracy; the
  system remains a preliminary screening aid, never a diagnosis

---

# 18. Dataset Requirements

Dataset should contain:

High-quality images

Balanced classes

Multiple breeds

Different lighting conditions

Different skin tones

Various camera devices

Representative disease severity

Poor-quality samples should be removed during preprocessing.

---

# 19. Training Pipeline

Training occurs outside the application.

Typical workflow

```
Dataset

↓

Cleaning

↓

Augmentation

↓

Train

↓

Validation

↓

Testing

↓

Evaluation

↓

TensorFlow.js Layers Conversion

↓

Deployment
```

No training code exists inside the mobile application.

---

# 20. Model Conversion

Deployment format

TensorFlow.js Layers model (`model.json` + `weights.bin`)

Conversion occurs after model validation.

Only validated models may be distributed to users.

---

# 21. Limitations

The AI may produce incorrect predictions when:

- Images are blurred
- Lighting is poor
- Lesions are partially hidden
- Diseases are outside the training dataset
- Multiple diseases are present simultaneously

The image-validation review has additional limitations:

- Each review call sees only one photograph and cannot examine the whole
  animal; a session combines at most 5 such views.
- It may describe features without identifying a category.
- It can reject a photo because of blur, poor lighting, a missing dog, a wound,
  or an ambiguous appearance.
- It can fail because of provider timeouts, rate limits, quotas, or malformed
  responses; the classifier is then not run.
- It never provides confidence percentages or a diagnosis.
- Its agreement with the classifier does not prove either result is correct.

Users must always rely on veterinary judgment.

---

# 22. Ethical Considerations

The AI:

- Assists pet owners and veterinarians
- Does not diagnose
- Does not prescribe medication
- Does not replace clinical expertise
- Does not claim that agreement between two AI outputs confirms a diagnosis
- Does not merge the two outputs into one score

The application must clearly communicate these limitations, including on the
result screen and in screening history.

---

# 23. Security

The deployed TensorFlow.js model is read-only.

Users cannot modify:

- Labels
- Weights
- Model structure

The application validates model integrity before loading.

---

# 24. Future Improvements

Possible future enhancements:

- Multi-label classification
- Lesion segmentation
- Explainable AI (Grad-CAM)
- On-device image quality assessment
- Continuous learning pipeline
- Additional disease classes
- Model update mechanism
- Calibrated comparison against veterinary-confirmed outcomes

Any future second analysis must remain independent. It must not be presented as
a combined probability or as confirmation of the on-device result.

---

# 25. Rules for AI Coding Assistants

When working on the AI module:

- Keep EfficientNetB0 inference entirely on-device.
- Never run TensorFlow inference in Django.
- Match preprocessing and the 224 × 224 input to the training pipeline.
- Preserve the class label order in `mobile/ai/constants/classes.ts`.
- Preserve confidence outputs exactly; decision thresholds live in `mobile/ai/constants/screening.ts` and must match §12.
- Do not hardcode disease names outside configuration files.
- Preserve model version information.
- Store prediction metadata with every screening.
- Keep the two AI outputs independent; never average or fuse their scores.
- Never present predictions or review findings as confirmed diagnoses.
- Treat `COMPATIBLE` as agreement only, not confirmation.
- Keep the Anthropic key backend-only and never log it or image bytes.
- Ensure the AI module can be upgraded without changing the public API.
- Maintain compatibility with the mobile application architecture.

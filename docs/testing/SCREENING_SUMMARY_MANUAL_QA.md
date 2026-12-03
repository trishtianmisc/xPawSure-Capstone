# Screening Summary Manual QA

Status: Automated logic checks pass. Manual device verification is PENDING.

Last automated run: November 2026.

Scope (multi-image session, AI-only primary result):

- Multi-image capture: 1 photo (legacy) or 3-5 photos per screening session
  (`MAX_SCREENING_IMAGES = 5`), added via camera or gallery into a slot grid,
  with per-photo validation status (Pending / Validating / Valid / Invalid)
  and on-device quality checks; a run requires at least 3 Valid photos
  (`MIN_VALID_IMAGES = 3`) and exactly 2 photos is never valid
- Claude independent image-validation gate (one review request per photo,
  signed token bound to owner + image SHA-256)
- Adaptive 12-question supplementary questionnaire with early stopping
- Result screen: AI Preliminary Screening Result as the sole primary result,
  Top-3 list, Care Guidelines (veterinarian-approved static care steps),
  Symptom Summary (supplementary). The Independent Review card was
  removed from the active results UI; the gate and stored review data are
  unchanged.
- Save / Save-and-Book with a payload that contains only raw AI values
- Booking gating

This checklist is for the project's normal Expo development setup on an Android or iOS device. Use Expo Go only if the current native dependencies load there; otherwise use the project development build. Automated checks do not replace device testing of camera, gallery, storage, modal presentation, accessibility, or layout.

## Automated Verification

Run from `mobile/`:

| Command | Result |
| --- | --- |
| `npx tsc --noEmit` | PASS — exit 0, no diagnostics |
| `npm test` (test:screening + test:appointment + test:payment + test:records + test:pet + test:datetime) | PASS — 190 tests, 0 failures (screening includes `careGuidelines.test.ts`, `savePayload.test.ts`, `runGate.test.ts`, `frameAnalysis.test.ts`, `cameraGuidance.test.ts`, `comparison.test.ts`, `reviewOutcome.test.ts` — NOT_CONFIGURED aborts, never preview-only) |
| `npm run test:bayesian` | PASS — `Bayesian refinement tests passed` (retained library) |
| `npm run test:adaptive` | PASS — `Adaptive questionnaire tests passed` |
| `npm run test:summary` | PASS — `summary logic tests passed` (retained library) |

From `backend/`:

| Command | Result |
| --- | --- |
| `python manage.py test ai_screenings` | PASS — 106 tests, 0 failures, run 2026-12-02 against a test database built from this working tree (`Ran 106 tests in 156.717s` → `OK`); includes `SymptomAnswersTests` (12 tests), multi-image contract tests, and strict-gate tests (SUITABLE downgraded to `NOT_DOG_SKIN`/`SKIN_NOT_VISIBLE` when the `dog_present`/`skin_area_visible` facts disagree, missing/non-boolean facts → `MALFORMED_RESPONSE`, prompt hard-gate phrases, exact spec screening messages). Note: an earlier run against the team's shared Supabase `test_postgres` showed 61/63 — the 2 `VerdictComparisonTests` failures were schema drift, not code: that database carries migration `consultations/0003_consultation_follow_up` (NOT NULL `CON_FOLLOW_UP_REQUIRED`) which exists in no branch or commit of this repository. The shared database and git history need to be reconciled by the team. |

Jest and React Native Testing Library are not configured, so there are no component tests for the capture screen, result cards, camera flow, or screen layout.

## Prerequisites

1. From `mobile/`, launch the project's normal Expo development setup on a device with camera and photo-library access.
2. Sign in as an owner with at least one pet.
3. Backend access is required for the image-validation review and the save-and-book path. Real review calls need a valid `ANTHROPIC_API_KEY` in the backend `.env`; without it, photos report `NOT_CONFIGURED` and every photo is marked Invalid — there is no preview-only screening, the on-device classifier never runs, and saving and booking stay disabled. Other review failures (timeout, rate limit, malformed response, provider error) also abort the screening.
4. Keep the backend reachable from the device (`EXPO_PUBLIC_API_URL` in `mobile/.env` must point at the machine's current LAN IP).

## Manual Scenarios

### QA-01 — Photo capture slots and review overlay

Priority: High

Steps:

1. Select a pet and open the skin screening screen.
2. Confirm the slot grid shows empty photo slots and the primary button reads `Add a photo to continue` before a photo is chosen.
3. Tap `Take Photo`, capture a well-lit close-up of the affected skin area, and confirm the photo lands in a slot and its status moves `Pending` → `Validating` → `Valid`.
4. Tap `Gallery` to add more photos (up to 5) and confirm the counts row updates (for example `3/5 added · 3 valid`) with each photo validated the moment it is added.
5. With fewer than 3 Valid photos, confirm Run stays disabled and the gate message states the 3-valid-photo minimum; remove or replace a photo to satisfy it.
6. Tap `Run Screening` and watch the overlay.

Expected:

- During validation the overlay reads `Checking photo...` with the hint `Independent image review is checking whether this photo is suitable for screening`.
- After approval it reads `Running screening...` with `Validation passed. The on-device model is analyzing the same photo`.
- One `POST /api/owner/screenings/vision-analysis/` request appears per photo as it is added (one vision-analysis call per photo, signed token bound to owner + image SHA-256).
- Each photo shows its own status: `Pending`, `Validating`, `Valid`, or `Invalid`; an `Invalid` photo blocks the run until it is removed or replaced — it is never silently excluded.
- The grid holds at most 5 photos; exactly 2 photos (or more than 5) is rejected by both UI and API with a minimum/maximum message.
- Only `Valid` photos are uploaded when the run is saved.

Status: NOT TESTED.

### QA-01b — Multi-image session (3-5 photos)

Priority: High

Steps:

1. Add 3 photos that all reach `Valid` and confirm the counts row (for example `3/5 added · 3 valid`).
2. In a separate session, leave only 2 Valid photos and attempt to run.
3. Let a photo fail on-device inference (or simulate the failure) so it is marked `Invalid`.
4. Run a session with at least 3 Valid photos and inspect the result screen.

Expected:

- With 3 Valid photos the `Run Screening` button is enabled.
- A session with 2 Valid photos is blocked with the minimum-3-valid-photos message; exactly 2 photos is never valid.
- A photo marked `Invalid` after an analysis failure blocks the run until it is removed or replaced — never silently excluded.
- The result screen shows the photo strip, `Photos analyzed: N of M`, `Top 3 Average Model Scores`, and the average image similarity row — one consolidated result (arithmetic mean of the Valid photos' complete score vectors), one care-guidelines card, one saved screening record.

Status: NOT TESTED.

### QA-01c — Real-time camera distance/framing guidance

Priority: High

Steps:

1. Open the in-app camera from **Take Photo** (or an empty/replace slot) and point it at a dog's skin area from far away.
2. Move closer until the affected area fills a reasonable part of the frame.
3. Move excessively close so the area fills/overflows the frame.
4. Point the camera away from the area so nothing is centred in frame.
5. Shake the camera or cover focus so the preview is blurry.
6. Hold steady at a good distance with the area centred and in focus.
7. With a warning banner showing, press the shutter and choose **Capture Anyway**.
8. Add a photo from the **Gallery** instead of the camera.
9. Repeat the camera flow while filling several of the five slots.
10. Complete a full session (3+ Valid photos) and run the screening.

Expected:

1. Banner shows red `Move closer to the affected skin area.`
2. Banner switches (after ~2 stable samples, without flickering) to green `Good distance! Keep the affected area in focus.`
3. Banner shows yellow `Move slightly farther away to capture the complete affected area.`
4. Banner shows yellow `Position the affected skin area within the camera frame.`
5. Banner shows orange `Hold your camera steady and focus on the affected area.`
6. Banner stays green; corner-bracket framing guide and centre target are visible and do not cover the subject area.
7. An `Adjust your shot` dialog repeats the current message with **Cancel** / **Capture Anyway**; capture is never blocked, and the captured photo still goes through the existing per-image backend validation.
8. Gallery selection behaves exactly as before (no real-time banner is claimed for gallery images); the existing validation feedback appears after selection.
9. The modal header shows the target slot (`Photo N of 5`); after capture the photo files into the slot and the session counts/validation statuses update as before.
10. Screening runs normally — classifier, Top-3 aggregation, and the consolidated result are unchanged.
11. No noticeable preview lag while sampling runs; guidance stops with `Live guidance unavailable` (shutter still works) if sampling repeatedly fails; denying camera permission shows the permission overlay with **Allow Camera Access** / **Open Settings**.

Status: NOT TESTED.

### QA-01d — Strict dog/skin image validation (Claude gate)

Priority: High

Steps (one photo per slot; the photo must end up Invalid before the session
gate allows screening):

1. Photograph a room: walls, floor, furniture, no dog.
2. Photograph a person or a non-dog animal.
3. Photograph a dog from far away where the affected skin area is not
   discernible.
4. Photograph a dog with visible skin but a blurry image.
5. Photograph a dog in a very dark/underexposed image.
6. Photograph a dog close enough that the affected skin area is clearly
   visible and in focus, well lit.
7. Add photos until the session has at least 3 Valid photos and run the
   screening.

Expected:

1. Photo is Invalid with `No dog detected. Please upload a photo of your dog.`
2. Same as 1 — never Valid, never runs the classifier.
3. Photo is Invalid with `The dog is too far away or the affected skin area is not clearly visible. Move closer to capture the affected area.`
4. Photo is Invalid with `The image is too blurry or dark. Please take another photo with better lighting and focus.`
5. Same as 4.
6. Photo becomes Valid (chip shows Valid and the counter increments); only now
   may the classifier run for this photo.
7. Screening runs on Valid photos only; the create request is accepted because
   every uploaded photo carries a `SUITABLE` + `ELIGIBLE` token.

Also verify fail-closed behavior:

- With `ANTHROPIC_API_KEY` removed (status `NOT_CONFIGURED`), every photo is
  Invalid — there is no preview-only path, the classifier never runs, and
  nothing can be saved or booked.
- A malformed/missing review response (timeout, rate limit, provider error)
  also marks the photo Invalid with a replace-this-photo message.

Status: NOT TESTED.

### QA-02 — Gate rejection shows validation result with no prediction

Priority: High

Steps:

1. Run a screening with a photo the review will reject (for example a plain object or background photo).
2. Wait for the result screen.

Expected:

- The result shows the `IMAGE VALIDATION` card with the owner-facing gate message (for example `No Dog Detected`, `Skin Area Not Visible`, or `Photo Not Clear Enough`).
- No disease prediction, confidence, Top-3 list, or questionnaire appears.
- The screen states that no on-device disease prediction was produced.
- Save and Book are absent; nothing is sent to `POST /api/owner/screenings/`.
- `Scan Again` / `Choose Another Photo` returns to capture.

Status: NOT TESTED.

### QA-03 — AI-only result with supplementary symptom summary

Priority: High

Steps:

1. Run a screening with a clear dog-skin photo that the review approves.
2. Complete the questionnaire using `Next` (multi-select where offered).
3. On the result screen, inspect every section.

Expected:

- Section `AI PRELIMINARY SCREENING RESULT` shows one `Predicted Condition` card with a single percentage labeled `model confidence` and the note that it is raw on-device output.
- The `Top 3 Predictions` list shows exactly three AI predictions (or fewer when the model returned fewer).
- Section `CARE GUIDELINES` appears between the Top-3 list and the symptom summary, shows the `Veterinarian-Approved Guidance` badge, and its condition title matches the primary predicted class (Allergic Dermatitis, Bacterial Infection, Fungal Infection, Hotspot, or Mange) with a `Care Steps` list; a missing/unsupported class shows the general "Consult a Veterinarian" message instead.
- Section `SYMPTOM SUMMARY · SUPPLEMENTARY` lists the answered questions with their selected option labels, headed `Your questionnaire answers (X of 12)`, and states the answers do not change the AI prediction.
- No `QUESTIONNAIRE-ONLY`, `COMBINED`, `Answer-Only`, or `Adjusted` card exists anywhere on the screen.
- No `INDEPENDENT REVIEW` section or Claude findings card exists on the screen.
- The bottom disclaimer says the on-device AI result is the primary prediction and questionnaire answers never modify it.
- The header row reads `N photos analyzed · image validation and on-device model` (for example `3 photos analyzed · image validation and on-device model`).

Status: NOT TESTED.

### QA-04 — Save persists raw AI values only

Priority: High

Steps:

1. Complete an approved screening and questionnaire.
2. Capture the network request (proxy or backend log) when tapping `Save Result`.
3. After `Saved` appears, open the owner's screening history and the stored record.

Expected:

- The multipart create request contains one `image` field per Valid photo (1 field legacy, 3-5 fields multi), the per-photo `claude_tokens`, `image_scores` (5-number percent vectors per photo), server-verified `aggregated_scores`, `image_count`, `valid_image_count`, plus `prediction` equal to the disease shown in the AI card, `confidence` equal to the rounded percentage shown, `model_version`, `inference_time_ms`, `source=DEVICE`, and the optional `symptom_answers` JSON rows.
- No refined, combined, questionnaire-only, or mode fields appear in the request; questionnaire content travels only in the display-only `symptom_answers` field (raw question/answer rows, no personal data).
- The saved history row shows the same disease/confidence as the result screen's AI card.
- Pre-existing historical screenings (including older combined-valued records) remain unchanged and readable.

Status: NOT TESTED.

### QA-05 — Save-and-Book handoff

Priority: High

Steps:

1. From a fresh result, tap `Book an Appointment`.
2. Confirm the booking wizard opens only after the save succeeds.
3. Confirm the wizard carries the pet and the saved screening id (the booking completes and links the screening).
4. In a separate run, block the network and tap `Book an Appointment`.

Expected:

- Save happens once; no duplicate screening is created.
- On save failure the retry message `Couldn't save the screening...` appears and navigation to booking does not happen.

Status: NOT TESTED.

### QA-06 — Questionnaire behavior (adaptive order, back navigation, early stopping)

Priority: Medium

Steps:

1. Complete an approved screening and answer several questions.
2. Tap back from a question and confirm committed answers remain.
3. Finish the questionnaire (early stopping may end it before Q12).

Expected:

- Questions are asked in adaptive order; answers never change what the result screen shows in the AI section.
- Back navigation preserves committed answers.
- Early stopping remains disabled by default (all 12 questions are reachable unless configuration changes).
- The result shows `answeredCount` matching the answers actually given.

Status: NOT TESTED.

### QA-07 — Classifier failure after approval

Priority: Medium

Steps:

1. Simulate an on-device model failure (for example by removing model access in a development build).
2. Run an approved screening.

Expected:

- The result shows `On-device analysis unavailable`; no prediction is fabricated.
- No Care Guidelines card is shown (the device-failed path hides it), and the message states the result is not a diagnosis.
- Save and Book are unavailable.

Status: NOT TESTED.

### QA-08 — Invalid or malformed result route data

Priority: Medium

Steps:

1. In a development build, open the result route with malformed values such as `predictions={}`, `answers=[1,2]`, and `state=not-a-state`.
2. Confirm the screen renders without an exception.

Expected:

- Malformed JSON values are treated as empty data; the symptom summary section is hidden when no answers exist.
- An unknown screening state falls back to the `UNCERTAIN` (Unable to Determine) state card.
- `Scan Again` still navigates.

Status: NOT TESTED.

### QA-09 — Accessibility and layout regression

Priority: Medium

Steps:

1. Enable a large system font size and open the result screen.
2. Navigate with TalkBack or VoiceOver.
3. Rotate the device or use a small-screen device.

Expected:

- Text wraps without clipping; Save/Book/Scan Again remain reachable.
- Sections are announced in order (AI result, care guidelines, symptom summary, disclaimer).

Status: NOT TESTED.

### QA-10 — Details screen shows stored questionnaire answers

Priority: High

Steps:

1. Complete an approved screening with the questionnaire and save it.
2. Open `Screening History`, tap that screening, and scroll past the AI card.
3. Open a pre-existing screening saved before answer storage (or one saved without answers).

Expected:

- The details screen shows `SYMPTOM SUMMARY · SUPPLEMENTARY` with `Your questionnaire answers (X of 12)`, the stored question/answer rows, and the supplementary note — matching the result screen's section.
- The section appears after the Care Guidelines card and before the disclaimers; no Cross-analysis card is rendered anywhere on the details screen.
- A screening without stored answers shows no symptom section at all (no empty card, no placeholder).
- The AI card and Care Guidelines (selected from the saved primary AI prediction, never the questionnaire) are unchanged; stored answers never alter them. The review findings card and cross-analysis card do not appear on this screen.

Status: NOT TESTED.

## Regression Checklist

- 1 or 3-5 photos are captured per session (minimum 3 Valid to run; exactly 2 rejected); quality checks (brightness, variance) and the Claude gate are unchanged per photo.
- One `vision-analysis` request is made per photo as it is added; token verification, hashing, throttling, and timeout handling are unchanged.
- The AI prediction and confidence on screen and in the save payload are byte-identical to the raw classifier output.
- Questionnaire answers never modify the displayed or saved prediction; they reach the backend only as the display-only `symptom_answers` rows.
- Adaptive question ordering and early-stopping evaluation still run (internal only); `test:adaptive` passes.
- The `engine.ts`, `summary.ts`, bayesian refinement code, and their test scripts remain in the repository untouched (cleanup deferred).
- Top-3 AI list, Image Validation card, Care Guidelines card (veterinarian-approved static content, selected only by the primary raw AI predicted class; questionnaire answers cannot select or change it; it can never modify prediction, confidence, saved result, or booking), state cards, Save/Book/`alreadySaved`/`scanAgain` behavior unchanged. The Independent Review card and the Cross-analysis card no longer appear on any active results or details UI; the Claude gate, `claude_token` save wiring, the API's stored review/cross-analysis fields, and backend comparison logic are unchanged.
- Backend contract, migrations, and database history unchanged by this refactor; `ai_screenings` passes 75/75 on a test database built from this working tree (shared-DB drift on the team's Supabase instance noted under Automated Verification).
- No mode-specific results or stopping metadata are sent to the backend; questionnaire answers travel only in the display-only `symptom_answers` field.
- One additive database field was introduced (`symptom_answers` / `AIS_SYMPTOM_ANSWERS`, migration `ai_screenings.0008`, nullable); no other API surface changed and the field stays optional for legacy clients.
- Photos without an approved signed token are never saved.

## Sign-off

Automated logic verification: PASS on November 2026 (tsc clean; 47 mobile tests incl. care-guideline selection/isolation and details-screen cross-analysis/review removal checks; bayesian/adaptive/summary suites all pass; backend `ai_screenings` 75/75 on a test database built from this working tree).

Device-level UI verification: PENDING.

Do not mark this feature UI-complete until the high-priority scenarios QA-01 through QA-05 have been executed on a development build or device.

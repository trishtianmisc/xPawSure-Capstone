# MOBILE_ARCHITECTURE.md

> Version: 2.0
> Project: XPawSure
> Last Updated: July 2026

---

# 1. Overview

The XPawSure mobile application is a React Native (Expo) application serving two user groups:

**Pet Owners** — register accounts, manage pets, perform AI-assisted canine skin screening, book appointments, and view medical records.

**Veterinarians** — view their schedule, check upcoming appointments, and review consultation details.

The application never provides a diagnosis. It provides a preliminary screening result that must be reviewed by a veterinarian.

---

# 2. Target Users

The mobile application serves two user roles:

- **Pet Owners (OWNER)** — register, manage pets, perform AI screening, book appointments, view medical history.
- **Veterinarians (VETERINARIAN)** — view their schedule, check appointments, and review consultation details.

Clinic administrators and receptionists do not use the mobile application. They use the web application.

---

# 3. Platform

React Native (Expo)

Android and iOS

The primary platform is Android (first target). iOS is secondary.

---

# 4. Features

## Owner Registration

The mobile application allows new users to register as pet owners.

Registration requires:

- Full Name
- Email Address
- Phone Number
- Password

On successful registration, the backend creates a User with role=OWNER and an associated OwnerProfile.

The login screen provides **Forgot password?** for owner and veterinarian
accounts. The backend emails a single-use, one-hour reset link that opens the
mobile app's password-reset screen. Resetting the password invalidates existing
sessions; the API response does not reveal whether an email is registered.

The owner may also optionally provide:

- Address
- Profile picture

---

## Owner Profile Management

Owners may view and edit their profile after logging in.

Editable fields:

- Full Name
- Phone Number
- Address
- Profile Picture
- Public pet QR phone-sharing consent (off by default; anyone scanning a pet QR
  can see the number when enabled)

---

## Pet Management

Owners may register multiple pets.

Pet registration requires:

- Name
- Species
- Breed
- Date of Birth
- Sex
- Weight
- Color/Markings
- Profile Picture

Owners may view and edit their pets' information after registration.

---

## AI Skin Screening

The core feature of the mobile application.

The owner adds up to 5 photos of their dog's skin condition in a slot grid
(`MAX_SCREENING_IMAGES = 5`). Each photo is independently validated by the
backend image-validation gate the moment it is added — one
`POST /api/owner/screenings/vision-analysis/` call per photo, each returning a
signed token bound to the owner and the photo's SHA-256. Every photo has its
own status: **Pending**, **Validating**, **Valid**, **Invalid**. Running the
screening requires at least 3 Valid photos (`MIN_VALID_IMAGES = 3`); exactly 2
photos is never a valid session size (both in the UI and the API → 400). A
photo whose on-device inference later fails is marked Invalid and blocks the
run until it is removed or replaced — it is never silently excluded. The app
prepares one 512 px JPEG per photo for the gate.

Every non-`SUITABLE` photo shows one universal owner-facing precaution
(`features/screening/constants.ts`); the backend's specific status and reason
stay internal. Operational failures (timeout, rate limit, provider error,
`NOT_CONFIGURED`, malformed response) keep their diagnostic messages because
they are not suitability outcomes.

Capture guidance (real-time, advisory):

- Tapping **Take Photo** (or a slot's camera action) opens an in-app
  `CameraView` modal (`expo-camera`) instead of the system camera app
  (`features/screening/components/CameraGuidanceModal.tsx`)
- While the preview is open, `useCameraGuidance` targets one tiny snapshot
  every ~0.5 s (`takePictureAsync` at low quality), resizes it to 160 px, and
  analyzes it **on-device only** — no Claude call, no backend request, no
  classifier run. Sampling stays serialized and is paused while the user
  captures, so the two camera operations never race
- `frameAnalysis.ts` computes sharpness (Laplacian variance), lighting
  metrics (mean luminance, dark fraction, clipped-bright fraction), and a
  skin/fur-tone connected-component mask (dominant region coverage, bbox
  centre offset, width/height fractions, edge contact). The mask is an
  **approximate framing heuristic, not a dog detector or skin-lesion
  detector**; thresholds are initial values intended for on-device tuning
- `cameraGuidance.ts` classifies the frame with this priority: poor lighting →
  subject not detected → too far → too close → poor framing → blurry → getting
  closer → good. `TOO_FAR` appears immediately; all other states need 2
  consecutive samples, and leaving `TOO_FAR` also requires 2 non-`TOO_FAR`
  samples (hysteresis without a delayed distance warning). `TOO_CLOSE` uses
  subject coverage and both bbox dimensions, not edge contact alone, so a
  properly framed close-up that naturally touches the frame boundary is not
  warned unnecessarily
- The banner shows the fixed guidance messages — e.g. "Move closer to your
  dog's affected skin area.", "Getting closer...", "Good distance! Keep the
  affected skin area in focus.", "Move slightly farther away.", "Point your
  camera toward your dog's affected skin area.", "Improve the lighting so the
  affected area is visible." — colour-coded, above a subtle corner-bracket
  framing guide
- This is **approximate framing and image-quality guidance, not lesion
  detection** — black/white coats, warm backgrounds, and unusual lighting
  weaken the tone heuristic. A true on-device detector (for example
  `react-native-fast-tflite` with a lightweight SSD/EfficientDet-lite/YOLO
  model) is a future option and is not part of this build. The final captured
  photo still goes through the existing per-image backend validation, which
  remains authoritative
- Capture is never blocked: when the banner shows a warning, the shutter asks
  "Adjust your shot" with **Cancel / Capture Anyway**. `GETTING_CLOSER` is
  progress feedback and does not trigger the confirmation dialog. Gallery
  selection and the 5-image workflow are unchanged
- After 3 consecutive sample failures the loop stops and the banner reports
  "Live guidance unavailable" — the shutter keeps working

The in-app camera shows live, advisory guidance while the owner frames the
photo. A lightweight on-device heuristic analyzes throttled preview stills
(downscaled to 96×96 luma) for lighting, sharpness, and centered detail
coverage, then displays one of: move closer, getting closer, good distance,
move slightly farther away, hold steady, point at the affected area, or improve
lighting. This is not a trained detector and it never uploads frames or calls
the backend. Guidance never blocks the shutter, never marks a photo valid, and
does not change the single-image validation gate. Temporary guidance captures
are deleted after each analysis; only the owner's final photo proceeds through
the existing 512 px preprocessing, Anthropic gate, and TensorFlow.js classifier.

Backend image validation (Anthropic):

- Runs before the on-device classifier, once per added photo
- Returns `image_suitability`, `screening_eligibility`, a screening message,
  the `dog_present` / `skin_area_visible` / `subject_scale` /
  `lesion_visibility` / `abnormality_visible` gate facts, visible features,
  image-quality observations, condition assessment, and a veterinary
  recommendation
- Never returns a confidence percentage or a diagnosis; `abnormality_visible`
  records a visible finding only, `subject_scale` records framing only, and
  `lesion_visibility` records lesion clarity only
- Rejects blurred, non-dog, healthy-looking, far-away/tiny, wound/injury, and
  ambiguous images without forcing a disease category
- The app independently requires the three boolean facts,
  `abnormality_visible === true`, `subject_scale` in `CLOSE_UP` or
  `MID_RANGE`, and `lesion_visibility === 'CLEAR'` for approval; a missing or
  false fact is Invalid even if the backend claimed `SUITABLE`

On-device classifier (TensorFlow.js):

- Runs only on Valid photos (the gate returned `SUITABLE` + `ELIGIBLE` +
  `abnormality_visible: true`, `subject_scale` in `CLOSE_UP` or `MID_RANGE`,
  and `lesion_visibility: CLEAR` for that photo)
- Runs on every Valid photo, producing one complete 5-class score vector per
  photo (percent, 0-100, 2 dp)
- Returns the predicted condition, confidence score, top N predictions, and
  model version
- The consolidated result is the arithmetic mean of the complete per-photo
  vectors: `S(c) = (1/N) * sum over the N valid photos` (the denominator is
  the actual number of valid photos); Top-1/Top-3 are ranked from the mean
  vector. There is no majority voting, no averaging of Top-1 labels, and no
  fusion with Claude — the classifier and the Claude review remain independent
- One run produces one consolidated prediction/confidence, one
  care-guidelines card, and one saved screening session (not one record per
  photo)

Both results are still processed separately. The backend records its
deterministic cross-analysis for audit and history only — it is no longer
displayed on any active mobile screen (neither the fresh result screen nor the
stored screening's details screen). Agreement is not confirmation. The
image-validation gate still runs and its outcome appears in the
image-validation UI, but the review findings card ("Independent Image Review")
is also no longer rendered; that slot now shows the veterinarian-approved Care
Guidelines card.

When the classifier reports `DISEASE_DETECTED`, the owner may answer a
supplementary symptom questionnaire (adaptive question order; answers may
influence which questions are asked next, but never the result). The result
screen presents, in order:

- **AI Preliminary Screening Result** — the raw on-device prediction as the
  sole primary result, with its top-3 confidence list
- **Care Guidelines** — veterinarian-approved care steps selected only by the
  primary raw AI predicted class (never by questionnaire answers), labeled
  "Veterinarian-Approved Guidance"; the content is general guidance, not a
  diagnosis or prescription, and a missing or unsupported predicted class
  shows a general veterinary consultation message instead
- **Symptom Summary · Supplementary** — the plain questionnaire answers,
  labeled as context that does not change the AI prediction

The care-guideline content lives in
`mobile/features/screening/data/careGuidelines.ts` (display-only, separate
from AI model logic) so it can be updated without touching components or AI
code.

Saving persists the raw AI prediction and confidence plus the display-only
`symptom_answers` rows (shown on the result and details screens); the stored
answers are never read back into the AI path.

If the gate rejects a photo, the UI shows the explanation and the photo is
marked Invalid (replace or remove it to continue); no prediction is shown for
it. If the gate fails, the classifier is not run on that photo and a
retry/error message is shown. If the classifier fails after approval, that
photo is marked Invalid and blocks the run until it is removed or replaced —
no prediction is fabricated and the image-validation outcome remains visible.
The user may then book a veterinary appointment; saving uploads the Valid
photos and both outputs (plus the session metadata: per-photo score vectors,
the consolidated mean vector, and the image counts) after consent.

---

## Appointment Booking

Owners may book consultations at a veterinary clinic. Booking is **scan-only**:
the Book Appointment action exists solely on the fresh scan result screen, so a
saved skin screening is always attached (`pet_id` + `screening_id`). Past
screenings are read-only logs — their details screen never starts a booking,
and no other screen offers a booking button.

The wizard runs five steps (the payment step is skipped when the clinic
charges no fee):

1. Choose a clinic
2. Choose a veterinarian (every active vet at the clinic; their profile photo
   is shown when available; availability is resolved per date later)
3. Select a schedule (date strip plus the chosen veterinarian's free slots)
4. Appointment details (summary plus optional reason; owner appointments are
   always `CONSULTATION` — there is no type picker)
5. Down payment (50% of the consultation fee, only when the clinic charges
   one; the balance is due at the clinic)

If the chosen clinic already has a live appointment (pending, confirmed,
checked in, or in progress) for the same pet, the wizard shows a confirm
dialog the owner can override. Other clinics and terminal statuses
(completed, cancelled, no-show) never warn. This guardrail is client-side
only — the booking API itself stays permissive.

Step 1 shows a map of all bookable clinics above the scrollable clinic list.
Coordinates come from `GET /api/owner/clinics/` (`cln_latitude` /
`cln_longitude`), geocoded once by the backend; clinics without a location stay
selectable in the list but have no pin. Tapping a pin runs the same selection
path as tapping the list row. The map is a Leaflet + OpenStreetMap page rendered
inside `react-native-webview`, chosen because it runs in **Expo Go with no
development build and no API key** — `react-native-maps` would require both, so
it is deliberately avoided. The component renders nothing when no clinic has
coordinates, so the list always works even offline or without geocoding.

The booking wizard shows the clinic's `consultation_fee` (from
`GET /api/owner/clinics/`). When it is greater than `0` the final step is
payment:

1. The owner picks GCash or Card and taps **Pay & Book**.
2. `POST /api/payments/checkout/` returns the payment with a `checkout_url`.
3. The app opens `checkout_url` with `Linking.openURL` (external browser — no
   extra dependency) and polls `GET /api/payments/{pay_id}/` every 2 seconds
   while it is `PENDING`.
4. Once it is `PAID`, the app posts `POST /api/owner/appointments/` with the
   same `pay_id`.

A fee of `0` means no payment step exists at all, and the booking posts
exactly as before.

The backend decides payment rules; the app branches on the error `code`, never
on the message text:

| Code | Meaning | App behaviour |
|------|---------|---------------|
| `PAYMENT_NOT_REQUIRED` | Clinic fee is `0` | Book without `pay_id` |
| `PAYMENT_REQUIRED` | No (or unpaid) `pay_id` | Show the payment step |
| `PAYMENT_EXPIRED` | Checkout window closed | Offer "Pay again" (new checkout) |
| `SLOT_UNAVAILABLE` | Slot taken while paying | Re-pick the slot and book **with the same `pay_id`** — a paid payment funds the next slot |
| `METHOD_NOT_ALLOWED` | e.g. cash chosen by an owner | Offer GCash / Card only |
| `PROVIDER_ERROR` | Gateway unreachable | Retry; nothing was stored |
| `SCREENING_REQUIRED` | Missing (or invalid) `screening_id` | Send the owner back to the skin scanner — booking only exists downstream of a scan |

The owner also receives an in-app notification (`PAYMENT_COMPLETED`,
`PAYMENT_EXPIRED`, `PAYMENT_REFUNDED`) when a payment settles, lapses, or is
refunded.

Owners may view upcoming appointments.

The appointment details screen presents the record formally: a status banner
with a per-status explanation, the schedule (date block, time, clinic,
veterinarian, type), the patient, the visit reason, the linked skin scan
(with a shortcut to its full screening log), and the down payment receipt
(amount, consultation fee, remaining balance, method, status, reference). When
a `PAID` payment is refunded, the receipt shows the refund date, reason, and
`RFD-` reference. Cancelling optionally captures an owner-stated reason, which
the record then displays.

Owners may cancel appointments. Cancelling an appointment the clinic had
rescheduled uses the normal cancellation endpoint; the backend automatically
refunds every `PAID` payment for the visit (down payment and any balance) in
the same transaction. The confirmation dialog warns about this before
submission.

### Consultation and screening history links

Consultation details show **View Screening** only when the visit's appointment
links to a screening for that pet. Screening details load by ID through
`GET /api/owner/screenings/{id}/`, not by searching a paginated history list.
They show up to two links, each with its date and veterinarian: **View
Consultation** for the scan's original visit, and **View Follow-up Consultation**
for a follow-up visit that reused the same scan — the follow-up link appears only
once that appointment is completed. No link is shown for a booking without a
recorded consultation. Opening a link back to the source record returns to it
rather than repeatedly stacking copies. Records and Screenings are sibling tab
stacks, so these returns go through `router.navigate`, which crosses tabs and
reuses the existing screen; `router.dismissTo` dispatches `POP_TO`, which only
the focused stack handles and is otherwise dropped. Both screen-header and
Android hardware Back return to the originating record when opened this way.
Predictions remain separate from the veterinarian's diagnosis; these are
read-only navigation links, not a new review or diagnosis workflow.

A completed appointment also shows a **Consultation** card on its detail screen
with the diagnosis, the specific disease when recorded, and the veterinarian,
plus a **View consultation record** link into
`/(owner)/records/consultations/{id}`. The card appears only once the appointment
is `COMPLETED`, so a consultation the veterinarian is still writing is never
surfaced.

The consultation record also shows the linked follow-up appointment summary
when one exists. It links to the appointment once the clinic has scheduled it,
and to the follow-up consultation record only after the appointment is completed
and its consultation has been saved.

Pet-profile **See all** actions open the Records list scoped to that pet for
consultations, medications, and vaccinations. Screening history applies the
same pet filter. The Records screen remains cross-pet when opened without a
`petId`. The public QR profile includes vaccine names, dates given, next due
dates, and record source, but not vaccine batch, dosage, route, or notes; anyone
with the QR link can view those listed fields.

---

## Payments (Receipts)

`GET /api/owner/payments/` lists the owner's own payments with the same
envelope as the staff list: `{ total, page, page_size, total_pages, results }`.

Filters: `status` (including `REFUNDED`), `method`, `reference`, `appointment`,
`date_from`, `date_to`, `page`, `page_size`.

`?status=PENDING` is how an abandoned checkout is found again and resumed.
`?appointment=` also matches pending follow-up attempts tracked in
`pay_metadata.appointment_id`, not only the linked `PAID` record, so the
appointment detail can resume a follow-up checkout before it is paid.

Screen: `app/(owner)/payments/` — reached from the Appointments header
(receipt icon) or from a `PAYMENT_*` notification; it is registered as a hidden
tab (`href: null`).

Refunded receipts remain in the list with a `REFUNDED` badge and show the
refund date, reason, and reference. Refunds are ledger-only and are created
automatically when an owner cancels a rescheduled appointment or a receptionist
cancels a paid appointment; there is no staff- or owner-initiated refund button.

---

## Pay a Follow-Up

A follow-up scheduled by the clinic appears in the owner's appointment list as
`CONFIRMATION` ("Awaiting payment"). Its detail screen shows a Follow-Up Payment
card:

- The amount is the appointment detail's `consultation_fee`; the client never
  sends an amount.
- GCash and card are offered (cash is staff-only).
- Pay calls `POST /api/owner/appointments/{id}/checkout/`, which creates or
  resumes a pending payment for the already-booked slot.
- The screen polls that payment. On `PAID` it refreshes the appointment, which
  is now `CONFIRMED`, and the normal receipt card replaces the pay card.
- A pending checkout can be cancelled without cancelling the appointment.
  Unpaid follow-ups auto-cancel at the scheduled time; the owner cannot cancel
  a `CONFIRMATION` follow-up itself.
- When the clinic's fee is `0`, the appointment is already `CONFIRMED` and no
  pay card is shown.

---

## View Medical History

Owners may view their pets' medical history from the **Records** tab, which has
four sections: **Consults**, **Meds**, **Vaccines**, and **Scans**.

- Consultation records (read-only)
- Prescription records (read-only)
- Vaccination records
- AI screening history (**Scans**), listing every scan with its prediction,
  confidence, date, and a status pill — **Booked** while an appointment is still
  open, **Consulted** once that visit is completed with a consultation; tapping a
  scan opens its details

Owners cannot edit consultation or prescription records.

Consultation details show the veterinarian, consultation date, diagnosis, specific disease when recorded, chief complaint, clinical notes, and follow-up recommendation. When the consultation has a linked prescription, a Prescription card opens that prescription; the prescription detail back action returns to the consultation. Otherwise, the card states that no prescription was issued. Returning from a record detail opened from the Records list opens the matching record-type tab.

Prescription details include a **Save / Share PDF** action. The PDF is generated on-device with `expo-print` from the same A4 document layout as the veterinarian web prescription preview, including the clinic header, owner and pet details, medication table, instructions, and the veterinarian signature/license block. `expo-sharing` opens the device share sheet so the owner can save the PDF or send it to another app. The PDF is never generated or stored on the server.

Prescription details also include a **View as Image** action. It renders the prescription document on-device, captures it as a PNG with `react-native-view-shot`, and opens a full-screen preview. The preview offers **Download Image**, which requests photo-library access and saves the PNG with `expo-media-library`. The image is generated and stored only on the device; no prescription image is uploaded to the server.

Owner data screens support pull-to-refresh, including Home, Pets and pet details,
Appointments and appointment details, Notifications, Records and record details,
Screening history/details, Payments, and Profile. Appointments and Records also
refresh when their screen gains focus; owner appointment/record queries refresh
when the app returns to the foreground. These refreshes fetch current server
data without signing out or clearing the app cache.

Owners may add, edit, and delete their own reported vaccination records (veterinarian-issued records are read-only).

---

## Notifications

The mobile application may receive push notifications for:

- Appointment reminders
- Screening results available
- Vaccination reminders

In-app notifications also surface clinic reschedules. An `APPOINTMENT_RESCHEDULED`
notification shows **Approve** and **Cancel appointment** actions in the owner
notifications list, and the owner appointment detail shows the same approval
card. Approving acknowledges the new time without changing the appointment
status; cancelling uses the normal owner cancellation flow and frees the slot.

---

## Veterinarian Features

Veterinarians have read-only access to:

**Schedule** — view their daily/weekly appointment schedule.

**Appointments** — view appointment list and details (pet, owner, reason, status). Tapping an appointment from Home or Schedule opens its detail.

**Consultations** — view consultation and prescription records associated with completed appointments.

Completed appointment details include read-only consultation and prescription records from the appointment detail response. Appointment details also show the linked AI screening image, result, and the stored questionnaire answers in a card that initially shows five rows with a Show more / Show less toggle.

Veterinarian mobile lists and schedules exclude `PENDING` owner bookings and
the internal `REVIEW`/`CONFIRMATION` follow-up states; clinic staff manage
those through the web receptionist workflow. Owner mobile lists hide `REVIEW`
and show `CONFIRMATION` as "Awaiting payment" with an in-app pay action. A
successful payment confirms the follow-up in place; zero-fee follow-ups are
confirmed by the receptionist's scheduling action and never show the pay card.

Veterinarians cannot register owners, manage pets, perform AI screening, or book appointments through the mobile app.

---

# 5. Architecture

The mobile application follows a standard React Native + Expo architecture.

Presentation layer:

React Native Screens

Components

Navigation (Expo Router)

---

Logic layer:

Custom Hooks

State Management (React Context or Zustand)

---

Service layer:

API Client (Axios or Fetch)

On-device TensorFlow.js Inference

---

Storage:

AsyncStorage for tokens

SecureStore for sensitive data

---

# 6. Navigation

Expo Router for file-based routing.

## Owners

Root

├── Auth Stack

│   ├── Login

│   ├── Register

│   └── ForgotPassword

│
└── Owner Tab Navigator

    ├── Home

    ├── Pets (Stack)

    │   ├── PetList

    │   ├── PetDetail

    │   ├── PetForm

    │   └── PetScreening (Stack)

    │       ├── CaptureImage

    │       └── ScreeningResult

    ├── Screenings (Stack)

    │   ├── ScreeningHistory

    │   └── ScreeningDetails

    ├── Appointments (Stack)

    │   ├── AppointmentList

    │   ├── BookAppointment

    │   └── AppointmentDetail

    ├── Medical Records (Stack)

    │   ├── RecordList

    │   ├── ConsultationDetail

    │   ├── PrescriptionDetail

    │   └── VaccinationDetail

    └── Profile (Stack)

        ├── ProfileView

        └── ProfileEdit

## Veterinarians

Root

├── Auth Stack

│   └── Login

│
└── Vet Tab Navigator

    ├── Schedule

    │   └── TodaySchedule

    ├── Appointments (Stack)

    │   ├── AppointmentList

    │   └── AppointmentDetail

    ├── Consultations (Stack)

    │   ├── ConsultationList

    │   └── ConsultationDetail

    └── Profile (Stack)

        ├── ProfileView

        └── ProfileEdit

---

# 7. AI Integration

TensorFlow.js runs the bundled EfficientNetB0 classifier on the device.

Screening pipeline:

User adds up to 5 photos in a slot grid (1 or 3-5; exactly 2 rejected)

↓

Prepare one 512 px JPEG per photo

↓

Send each JPEG to `POST /api/owner/screenings/vision-analysis/`
(one call per photo; per-photo status: Pending → Validating → Valid / Invalid)

↓

Claude image-validation gate (per photo; signed token per photo)

↓

At least 3 Valid photos? (`MIN_VALID_IMAGES = 3`; a photo whose inference
fails is marked Invalid and blocks the run until removed or replaced)

↓

For each Valid photo: image preprocessing (resize to 224 × 224, normalize)

↓

TensorFlow.js Layers model — one complete 5-class score vector per photo

↓

Post-processing (softmax → one complete percent vector per photo, 0-100, 2 dp)

↓

Consolidated result = arithmetic mean of the per-photo vectors:
S(c) = (1/N) * sum over the N valid photos
(no majority voting, no averaging of Top-1 labels, no fusion with Claude)

↓

Display one consolidated result + Care Guidelines card

↓ (DISEASE_DETECTED only)

Supplementary questionnaire (adaptive order) → answers shown on the result
screen and details screen as a symptom summary, stored only as display rows
(`symptom_answers`); they never modify the displayed or saved prediction

The review findings card is no longer rendered on the mobile result or
details screens — those slots show the veterinarian-approved Care Guidelines
card instead. Cross-analysis is likewise no longer rendered on
any mobile screen. The gate itself, its eligibility outcome, and the stored
review/cross-analysis records are unchanged and remain available through the
API for audit.

The model file is bundled with the application and updated through app store
releases. The classifier itself works offline, but image screening now requires
the backend gate before it runs. The review requires network access and may
return `NOT_CONFIGURED`, `TIMEOUT`, `RATE_LIMITED`, `QUOTA_EXHAUSTED`,
`MALFORMED_RESPONSE`, or `PROVIDER_ERROR`. A review failure or non-eligible
decision stops the classifier on that photo and shows a retry/error or gate
explanation. No combined disease probability is computed across the two AI
outputs, and no averaging happens between the classifier output and
questionnaire answers — only the per-photo classifier vectors of one session
are averaged into the single consolidated result described above.

---

# 8. Backend Communication

The mobile application communicates with the Django REST API via JSON over HTTPS.

Authentication uses JWT tokens obtained during login.

Endpoints consumed by mobile:

POST /api/auth/register/           Owner registration

POST /api/auth/login/              Owner login

POST /api/auth/refresh/            Token refresh

GET  /api/auth/profile/            Get profile

PUT  /api/auth/profile/            Update profile

GET  /api/pets/                    List pets

POST /api/pets/                    Create pet

GET  /api/pets/{id}/               Pet detail

PUT  /api/pets/{id}/               Update pet

DELETE /api/pets/{id}/             Delete pet

GET  /api/owner/screenings/        List screenings

POST /api/owner/screenings/        Save screening (multipart image + classifier output + signed eligible review token)

POST /api/owner/screenings/vision-analysis/  Image-validation gate (multipart image; no persistence)

GET  /api/appointments/            List appointments

POST /api/appointments/            Book appointment

GET  /api/appointments/{id}/       Appointment detail

GET  /api/consultations/           List consultations (read-only)

GET  /api/prescriptions/           List prescriptions (read-only)

GET  /api/vaccinations/            List vaccinations

POST /api/vaccinations/            Create owner-reported vaccination

GET  /api/vaccinations/{id}/       Vaccination detail

PUT  /api/vaccinations/{id}/       Update owner-reported vaccination

DELETE /api/vaccinations/{id}/     Delete owner-reported vaccination

---

# 9. State Management

The mobile application uses:

- React Context for authentication state
- TanStack Query (React Query) for server state
- Local state for UI interactions

Auth token is stored in SecureStore.

---

# 10. Error Handling

The mobile application handles errors gracefully:

- Network errors show a retry prompt
- API errors display user-friendly messages
- AI inference errors log to local storage and show a fallback message
- Form validation is handled by React Hook Form + Zod

---

# 11. Testing

The mobile application is tested with:

- Unit tests for hooks and utilities
- Component tests for screens
- Integration tests for critical flows (registration, login, screening)

Testing framework: Jest + React Native Testing Library

---

# 12. Security

- JWT tokens stored in SecureStore
- API calls use HTTPS
- Images are validated before upload
- No plaintext secrets in the codebase
- Environment variables for API URL and configuration

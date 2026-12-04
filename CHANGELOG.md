# Changelog

## [Unreleased]

### Added
- New required `lesion_visibility` gate fact (`NONE`, `SUBTLE`, `CLEAR`): the vision tool schema and prompts distinguish normal skin/anatomy (`NONE`), nonspecific mild marks (`SUBTLE`), and a clearly demarcated lesion (`CLEAR`), and `_normalize_result` rejects a missing/non-enum value as `MALFORMED_RESPONSE` and downgrades `SUITABLE` + `NONE`/`SUBTLE` to `NO_VISIBLE_LESIONS` / `NOT_ELIGIBLE`. The final create endpoint and mobile approval/structure checks require `lesion_visibility: CLEAR`, so diffuse pink skin under thin white/light fur, nipples/areolae, skin folds, fur/saliva staining, and pinpoint/scattered dots can never be approved. EfficientNetB0, preprocessing, and multi-image aggregation are untouched
- 5 backend tests in `ai_screenings/test_claude_vision.py` (NONE/SUBTLE downgrade, missing/non-enum fact fail-closed, analyze→`MALFORMED_RESPONSE`, forged `SUBTLE` token rejected) and 2 mobile `comparison.test.ts` cases (`NONE`/`SUBTLE` and missing `lesion_visibility` rejected), plus updated schema/prompt/token assertions
- New required whole-frame `subject_scale` gate fact (`CLOSE_UP`, `MID_RANGE`, `FAR_AWAY`): the vision tool schema and prompts require it, `_normalize_result` rejects a missing/non-enum value as `MALFORMED_RESPONSE`, and `FAR_AWAY` downgrades `SUITABLE` and `NO_VISIBLE_LESIONS` to `SKIN_NOT_VISIBLE` / `NOT_ELIGIBLE`. The final create endpoint and mobile approval/structure checks require an approved `CLOSE_UP`/`MID_RANGE` scale, so a tiny/far-away dog with a visible lesion can never be approved. EfficientNetB0, preprocessing, and multi-image aggregation are untouched
- New required `abnormality_visible` gate fact: the vision tool schema and prompts now require a boolean visible-abnormality finding, `_normalize_result` rejects a missing/non-boolean value as `MALFORMED_RESPONSE` and downgrades `SUITABLE` + `abnormality_visible: false` to `NO_VISIBLE_LESIONS` / `NOT_ELIGIBLE`, so normal-looking skin can never be approved. The final create endpoint and the mobile approval/structure checks require `SUITABLE` + `ELIGIBLE` + `abnormality_visible: true`; the fact records a visible finding only and is never treated as a diagnosis. Deploy the backend before the updated mobile app. EfficientNetB0, preprocessing, and the multi-image mean score aggregation are untouched
- Strict dog/skin image validation as a fail-closed Claude gate: the vision prompts now enforce an ordered hard check (dog present → rooms/floors/furniture/people never suitable → affected skin area visible and close enough → lighting/focus/resolution), the tool schema requires structured `dog_present` and `skin_area_visible` facts, and `_normalize_result` cross-checks them against the claimed suitability — a `SUITABLE` claim without a dog is forced to `NOT_DOG_SKIN`, without visible skin to the new `SKIN_NOT_VISIBLE` status (both `NOT_ELIGIBLE`), and missing/non-boolean facts are rejected as `MALFORMED_RESPONSE`. The facts are stored on the review result for audit; the EfficientNetB0 classifier, preprocessing, and 5-class outputs are untouched
- New `SKIN_NOT_VISIBLE` image-suitability status (spec reason: the dog is too far away or the affected skin area is not clearly visible) with owner-facing chips/messages, `GATE_META` entry (`Skin Area Not Visible`), and `NOT_DOG_SKIN` retitled `No Dog Detected`
- 9 backend tests in `ai_screenings/test_claude_vision.py` (both downgrades, missing/non-boolean fact fail-closed paths, analyze→`MALFORMED_RESPONSE`, exact spec screening messages, tool-schema required facts, ordered prompt hard-gate phrases) plus `SKIN_NOT_VISIBLE` cases in the non-eligible normalization and token-rejection matrices; QA-01d strict-gate scenarios (room/non-dog/too-far/blurry/dark/valid-skin photo, `NOT_CONFIGURED` fail-closed) in `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md`
- Real-time camera distance/framing guidance for screening capture: `Take Photo` (and replace-photo) now opens an in-app `expo-camera` modal instead of the system camera app. While the preview is open, `useCameraGuidance` targets one tiny snapshot every ~0.5 s, analyzes it on-device (Laplacian-variance sharpness, mean/dark/clipped-bright lighting fractions, and the largest warm connected region in `features/screening/frameAnalysis.ts`), and drives a stabilized banner via `features/screening/cameraGuidance.ts` — red `Move closer to your dog's affected skin area.`, blue `Getting closer...`, green `Good distance! Keep the affected skin area in focus.`, yellow `Move slightly farther away.` / `Improve the lighting so the affected area is visible.`, orange `Hold your camera steady and focus on the affected area.`, and red `Point your camera toward your dog's affected skin area.` — over a subtle corner-bracket framing guide. `TOO_FAR` appears immediately; other states use 2-sample confirmation, and leaving `TOO_FAR` uses hysteresis. `TOO_CLOSE` uses subject coverage and both bounding-box dimensions, not edge contact alone, so a close-up that naturally touches the frame boundary is not warned unnecessarily. This is an approximate warm-tone framing heuristic, not a dog detector or lesion detector: no Claude call, no backend request, no classifier run per frame, and no new dependencies
- Advisory shutter behavior: a warning banner shows an `Adjust your shot` confirm dialog (Cancel / Capture Anyway) — capture is never blocked, and every captured photo still passes the existing per-image backend validation. `GETTING_CLOSER` is progress feedback and does not trigger the dialog; after 3 consecutive sample failures the banner reports `Live guidance unavailable` while the shutter keeps working. Gallery selection, the 5-image slot workflow, EfficientNetB0, and the mean-score Top-3 aggregation are unchanged
- Camera-guidance tests in `features/screening/__tests__/frameAnalysis.test.ts` (synthetic frames: connected-component subject size and centre bias, noise rejection, lighting fractions, coverage math, Laplacian sharpness, orientation-safe metrics) and `features/screening/__tests__/cameraGuidance.test.ts` (eight states, priority order, immediate TOO_FAR + hysteresis, exact spec messages/colors, capture-confirmation rules); manual device coverage as QA-01c in `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md`
- Multi-image canine skin screening: the owner adds up to 5 photos (`MAX_SCREENING_IMAGES = 5`) in a slot grid; each photo is Claude-validated on add (statuses Pending/Validating/Valid/Invalid) and a run needs at least 3 Valid photos (`MIN_VALID_IMAGES = 3`) — exactly 2 photos is rejected in both the UI and the API. A photo whose on-device inference fails is marked Invalid and blocks the run until removed or replaced; it is never silently excluded
- EfficientNetB0 runs on every Valid photo; the consolidated Top-1/Top-3 comes from the arithmetic mean of the complete 5-class score vectors (`S(c) = (1/N) * Σ P(i,c)`, denominator = actual valid count, percent, 2 dp) — no majority vote, no Top-1 label averaging, and no fusion with the Claude review. One prediction, one care-guidelines card, one saved screening record per run
- Result screen multi-image report: photo thumbnail strip, `Photos analyzed: N of M` counts row, `Top 3 Average Model Scores` labeling, and the average image similarity row; mean feature similarity keeps the existing state thresholds (NOT_SKIN < 0.10, UNCERTAIN [0.10, 0.30), DISEASE_DETECTED ≥ 0.30)
- `POST /api/owner/screenings/` multi-photo contract: repeated multipart `image` files (1 = legacy, 3-5 = multi, 2 or >5 → 400) plus `claude_tokens` (one signed token per photo, each SHA-256-bound and required to be SUITABLE + ELIGIBLE), `image_scores`, `aggregated_scores` (server recomputes the mean and rejects a mismatch > 0.5), `image_count`, and `valid_image_count`; responses add `images` (every stored photo with its scores), `aggregated_scores`, `image_count`, and `valid_image_count`
- Migration `ai_screenings/0009`: `AiScreeningImage` OneToOne → ForeignKey (`related_name='images'`, unique `(AIS_ID, ASI_ORDER)`) with `ASI_ORDER`, `ASI_SCORES`, `ASI_CLAUDE_RESULT`; `AI_SCREENING` gains `AIS_AGGREGATED_SCORES`, `AIS_IMAGE_COUNT`, `AIS_VALID_IMAGE_COUNT` (nullable — legacy single-image and image-less screenings stay readable). Cover photo (order 0) keeps driving the screening-level `AIS_CLAUDE_*` fields and cross-analysis; every photo stores its own review result and score vector
- 11 backend tests in `ai_screenings/test_claude_vision.py::MultiImageScreeningTests` (three-photo happy path, list exposure, 2/6-photo rejection, short token list, cross-photo token mismatch, missing scores, aggregate mismatch, count mismatches, one unapproved photo blocking the session) and 25 mobile tests (`ai/__tests__/aggregation.test.ts`, `features/screening/__tests__/runGate.test.ts`, multi-image `savePayload` cases)
- Mobile forgot-password flow with a generic email response, one-hour single-use deep link, session revocation, and password-reset email through the configured mail service
- Mobile screening now uses a 0.30 feature-similarity cutoff for `DISEASE_DETECTED`; condition-specific care guidance is shown only for a detected result, not for uncertain/rejected scans
- Pull-to-refresh on owner server-backed screens, including Home, Pets, appointment and record details, Notifications, Screening history/details, Payments, and Profile; Appointments and Records retain their existing refresh controls
- Owner reschedule acknowledgement: `APT_RESCHEDULED_AT` and `APT_RESCHEDULE_ACKNOWLEDGED_AT` on `APPOINTMENT` (migration `appointments/0009`), plus `APPOINTMENT_RESCHEDULED` notifications (migration `notifications/0003`)
- `POST /api/owner/appointments/{id}/reschedule/approve/` — records the owner's acknowledgement of the clinic's new time without changing the appointment status; idempotent, owner-scoped, and audit-logged
- `apt_rescheduled_at`, `apt_reschedule_acknowledged_at`, and `reschedule_approval_pending` on owner appointment detail responses; `appointment_status` and `reschedule_approval_pending` on notification responses
- Mobile owner notifications screen now shows **Approve** and **Cancel appointment** actions for rescheduled appointments; the owner appointment detail screen shows a "New time proposed" approval card
- `useApproveReschedule` hook and `appointmentService.approveReschedule()`; owner cancel and approve actions invalidate appointment and notification caches
- 13 backend tests in `appointments/tests/test_owner_reschedule_approval.py` covering approval, idempotency, ownership, invalid states, re-approval after a second reschedule, and cancellation after a reschedule

### Changed
- Owner-facing invalid-photo feedback unified: every non-`SUITABLE` screening photo (including `NOT_DOG_SKIN`, `SKIN_NOT_VISIBLE`, `POOR_QUALITY`, `NO_VISIBLE_LESIONS`, `WOUND_OR_INJURY`, and `UNCERTAIN`) now shows one shared precaution — `For best results, capture a clear, well-lit photo of your dog's skin. Keep the area centered and close enough to see the details.` — in the Photo Tips card, the invalid-slot alert, and the result gate card. Backend statuses, Claude criteria, eligibility, the 3–5 photo rules, and EfficientNetB0 are unchanged; operational failures (timeout, rate limit, provider error, `NOT_CONFIGURED`, malformed response) keep their diagnostic messages
- HTTP 401/403 from Anthropic no longer masquerade as `NOT_CONFIGURED`: a present-but-rejected API key now returns `PROVIDER_ERROR` with an explicit `detail` ("The image review service rejected the server's API key…") via a new `detail_override` on `ClaudeVisionOutcome`, keeping `NOT_CONFIGURED` strictly for a missing `ANTHROPIC_API_KEY` (matching the documented contract)
- `NOT_CONFIGURED` (and every other non-OK review status) now marks a photo Invalid in the capture flow instead of a preview-only Valid: `classifyReviewOutcome` returns only `run-gate` or `abort`, the preview branch and the result-screen preview banner were removed, and the classifier can never run without a `SUITABLE` + `ELIGIBLE` Claude gate
- Vision screening messages aligned to the spec reasons (`Dog detected and affected skin area is sufficiently visible.` / `No dog detected. Please upload a photo of your dog.` / `The dog is too far away or the affected skin area is not clearly visible. Move closer to capture the affected area.` / `The image is too blurry or dark. Please take another photo with better lighting and focus.`); mobile response validation also requires the gate facts (`dog_present`, `skin_area_visible`, `abnormality_visible`, with `abnormality_visible === true`) before a photo can be marked Valid
- The independent Claude vision gate still accepts exactly one photo per `POST /api/owner/screenings/vision-analysis/` call; a 5-photo session therefore issues up to 5 calls — deployments should set `VISION_ANALYSIS_THROTTLE_RATE=50/hour` in `backend/.env` (the `settings.py` default remains 10/hour) so a session is not cut off mid-run
- Owner screening capture screen rebuilt around the 5-slot grid (camera/gallery multi-select, per-slot validation, remove/replace, gate messaging); the pre-picker confirmation dialogs were removed and the gallery permission check now honours `perm.granted`
- Single-photo and image-less legacy create requests keep their exact previous behaviour and messages
- Rescheduling an appointment now sets `APT_RESCHEDULED_AT`, clears the previous acknowledgement, and sends the owner an `APPOINTMENT_RESCHEDULED` notification instead of a generic `SYSTEM` notification
- Cancelling from the owner notification list or appointment detail now refreshes notification caches as well as appointment caches

### Documentation
- Documented the `lesion_visibility` gate fact (normal skin/anatomy vs. subtle mark vs. clearly demarcated lesion, and the `CLEAR` approval requirement) in `docs/api/API_SPEC.md`, `docs/architecture/AI_MODULE.md`, `docs/architecture/MOBILE_ARCHITECTURE.md`, `docs/business/BUSINESS_RULES.md`, `docs/database/AI_SCREENING.md`, and `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md`
- Documented the `subject_scale` whole-frame gate fact and far-away downgrade in `docs/api/API_SPEC.md`, `docs/architecture/AI_MODULE.md`, `docs/architecture/MOBILE_ARCHITECTURE.md`, `docs/business/BUSINESS_RULES.md`, `docs/database/AI_SCREENING.md`, and `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md`
- Documented the `abnormality_visible` gate fact and the universal non-`SUITABLE` owner message in `docs/api/API_SPEC.md`, `docs/architecture/AI_MODULE.md`, `docs/architecture/MOBILE_ARCHITECTURE.md`, and `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md` (QA-01d adds the healthy-skin → Invalid scenario and the fail-closed missing/non-boolean fact behavior)
- Updated `docs/api/API_SPEC.md` (strict gate: new `SKIN_NOT_VISIBLE` value, spec screening messages, `dog_present`/`skin_area_visible` in review examples, fail-closed enforcement note), `docs/architecture/AI_MODULE.md` (owner-facing gate outcomes and fail-closed behavior), and `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md` (new QA-01d strict-gate scenarios, NOT_CONFIGURED abort semantics, updated automated-verification counts)
- Updated `AGENTS.md`, `docs/ai/AI_DEVELOPMENT_RULES.md`, `docs/ai/BAYESIAN_REFINEMENT.md`, `docs/api/API_SPEC.md`, `docs/architecture/AI_MODULE.md`, `docs/architecture/MOBILE_ARCHITECTURE.md`, `docs/architecture/PROJECT_CONTEXT.md`, `docs/architecture/SYSTEM_ARCHITECTURE.md`, `docs/business/BUSINESS_RULES.md`, `docs/database/AI_SCREENING.md`, `docs/engineering/FEATURE_CHECKLIST.md`, `docs/engineering/TESTING_GUIDELINES.md`, and `docs/testing/SCREENING_SUMMARY_MANUAL_QA.md` (new QA-01b multi-image session); `docs/database/DATA_DICTIONARY.md` intentionally untouched per repo convention
- Updated `docs/api/API_SPEC.md`, `docs/business/BUSINESS_RULES.md`, `docs/database/APPOINTMENT.md`, `docs/database/DATA_DICTIONARY.md`, and `docs/database/schema.dbml`

## [0.6.0] — 2026-11-02

### Added
- Cross-clinic Pet Owner management: `GET /api/super-admin/owners/` (clinic/search filters) and `GET/PUT /api/super-admin/owners/{own_id}/` — edit **contact info only** (first/last name, phone, address); email and role are not editable (unknown fields reject with `400`); audit-logged with old/new values via `SuperAdminOwnerService.update_contact`
- Read-only cross-clinic vaccination listing: `GET /api/super-admin/vaccinations/` (clinic/search/date-range filters) — no writes by design; vaccination records are medical history and stay immutable
- Preliminary AI accuracy report: `GET /api/super-admin/analytics/accuracy/` — on-device classifier predictions vs. the veterinarian's confirmed diagnosis (`ais_is_correct`), grouped by model version, disease, clinic, and monthly trend; never fuses classifier and Claude review outputs, agreement is not confirmation, and screenings awaiting comparison are shown separately from accuracy %
- Cross-clinic disease report: `GET /api/super-admin/analytics/diseases/` — structured screening predictions with severity breakdown plus confirmed consultation diagnoses grouped case-insensitively (free text, top 20) and a monthly trend
- `SuperAdminOwnerService`, `VaccinationReadService`, `AccuracyReportService`, `DiseaseReportService` in `backend/super_admin/services.py` — zero new models/migrations (reuses existing tables)
- 32 new backend tests (76 total): permission matrix for the new routes, owner detail/update guards (email/role rejection, audit-log assertions), vaccination scoping/filters, accuracy aggregation and empty-state behavior, disease grouping and severity breakdown
- Frontend `super-admin` features: Pet Owners page (`/super-admin/owners`, searchable/clinic-filtered table + `EditContactModal` with RHF + Zod contact validation), Vaccinations page (`/super-admin/vaccinations`, read-only table with clinic/date filters), Reports page (`/super-admin/reports`, AI Accuracy + Diseases tabs with shared clinic/model/date filters)
- Frontend service unit tests for `ownerService`, `vaccinationService`, and `reportService`

## [0.5.0] — 2026-10-31

### Added
- Backend `super_admin` app (`backend/super_admin/`) — no models, service-layer only (same pattern as `staff`), all endpoints `IsSuperAdmin`-gated and audit-logged
- Platform analytics: `GET /api/super-admin/analytics/overview/` with cross-clinic counts (clinics by status, users by role, owners, pets, appointments by status, consultations, prescriptions, vaccinations, screenings, payments) and 12-month zero-filled growth series
- Per-clinic overview: `GET /api/super-admin/clinics/{id}/overview/` — staff breakdown, owners, pets, appointments by status, revenue
- Clinic Admin account management: `GET/POST /api/super-admin/clinics/{id}/admins/`, cross-clinic `GET /api/super-admin/admins/` (filter by clinic/search/status), and `POST /api/super-admin/admins/{user_id}/{resend-credentials|deactivate|activate}/` — credential resends rotate the password, set `must_change_password`, and revoke sessions via `usr_token_version`; resend is throttled (`admin-credentials`, default `10/hour`)
- Read-only cross-clinic drill-down: `GET /api/super-admin/clinics/{id}/{staff|owners|pets|appointments}/` — strictly read-only; medical records stay unwritable
- Cross-clinic audit trail: `GET /api/super-admin/audit-logs/` with clinic/module/action/search/date-range filters and pagination
- Backend test suite `super_admin/tests.py` (44 tests): per-role permission matrix, analytics aggregates and scoping, admin create/resend/deactivate/activate with token revocation and self-guard, drill-down clinic scoping, audit-log filters and pagination
- Frontend `super-admin` features: Analytics page (`/super-admin/analytics`, recharts growth charts + role/status breakdowns), Admins page (`/super-admin/admins`, cross-clinic table with resend credentials / deactivate / activate), Audit Logs page (`/super-admin/audit-logs`, filter bar + paginated table)
- `CreateAdminModal` (RHF + Zod) and clinic-detail tabs (Overview, Admins, Staff, Owners, Pets, Activity) built on a shared read-only `ReadTab` table component
- Frontend service unit tests for `adminService`, `analyticsService`, `drilldownService`, and `auditLogService`

### Fixed
- Removed the broken `/super-admin/staff` route (reused the clinic-admin-gated `StaffListPage`, which 403'd for Super Admin); staff browsing now lives in the clinic detail Staff tab
- The Super Admin sidebar's dead `Admins` and `Analytics` links now resolve to real pages

## [0.4.0] — 2026-10-26

### Added
- Payments backend app (`backend/payments/`) with `PAYMENT` and `PAYMENT_EVENT` models, migrations, and admin
- `CLINIC_SETTINGS.CLS_CONSULTATION_FEE` (default `0.00`) set from Clinic Settings; a fee of `0` leaves booking unchanged
- Provider adapter (`PAYMENT_MODE=mock` | `paymongo`) with a signed mock checkout page and a PayMongo hosted-checkout + webhook adapter (HMAC `Paymongo-Signature` verification)
- Endpoints: `POST /api/payments/checkout/`, `GET /api/payments/`, `GET/POST cancel`, signed `GET/POST /api/payments/mock/{reference}/[confirm/]`, `POST /api/payments/webhooks/paymongo/`
- Payment gate on both booking paths (`POST /api/appointments/`, `POST /api/owner/appointments/`): payment is created, paid, and attached in one transaction, single-use per appointment
- Frontend `payments` feature: mock checkout page (`/payments/mock/:reference`), payment service/hooks, status badge, receptionist Payments list page
- Receptionist booking flow step 5 (payment method + checkout panel with polling), real payment status on Appointment Detail, `consultation_fee` field in Clinic Settings
- `apiErrorCode()` helper + tests; payment service, error, and clinic settings tests
- Backend payment test suite covering checkout, the booking gate, mock checkout, webhook verification, and access control
- `GET /api/owner/payments/` — owner-scoped receipt list (`status`, `appointment`, date and pagination filters), sharing the staff list envelope
- `consultation_fee` on `GET /api/owner/clinics/` so the booking wizard shows the amount before checkout
- Owner notifications `PAYMENT_COMPLETED` and `PAYMENT_EXPIRED`, fired once per transition (mock confirm, webhook, lazy expiry) with `NTF_REFERENCE_TABLE = PAYMENT`
- Mobile `payment` feature: types, service (`checkout`, detail, owner list, cancel), `usePayment`/`useCreateCheckout`/`useMyPayments`/`useCancelPayment` hooks
- Mobile booking wizard **Payment** step (step 8, only when the clinic charges a fee): GCash/Card choice, checkout opened with `Linking.openURL`, 2-second polling, `pay_id` reused when the slot is taken
- Mobile Payments receipts screen (`/(owner)/payments`) with status filters and resume-checkout for pending payments, linked from the Appointments header
- Mobile `apiErrorCode()` / `apiErrorStatus()` helpers branching on the documented error contract

### Changed
- `POST /api/appointments/` and `POST /api/owner/appointments/` accept an optional `pay_id` and return `{detail, code, amount, currency}` when payment is required

## [0.3.0] — 2026-07-22

### Added
- QR code generation on pet creation (server-side, `qrcode[pil]` + `Pillow`)
- QR image stored under `media/qr_codes/` with UUID filename
- `pet_qr_code` and `pet_qr_code_url` fields to Pet model + migration
- `qr_code` / `qr_code_url` fields in `PetResponseSerializer`
- `GET /api/pets/{id}/` detail endpoint scoped to owner
- `PetService.get_by_id()` with owner + active + not-deleted scoping
- Mobile `usePet(id)` hook with TanStack Query for single pet fetch
- Mobile `petService.getPet(id)` function
- Professional Pet Profile screen with cover banner, avatar, info grid, real QR code, action buttons, loading/error states
- 10 backend tests for QR generation (all passing)
- Header bar with back button and dynamic pet name on mobile profile
- `react-native-qrcode-svg` dependency for mobile QR rendering

### Changed
- Backend `pets/services.py` refactored into `services/pet_service.py` + `services/qr_service.py`
- Backend `pets/tests.py` replaced with `tests/` package
- Mobile `Pet` type updated with `qr_code` / `qr_code_url` fields
- `react-native-svg` pinned to version compatible with Expo SDK 54

### Fixed
- React Native SVG bundling error — misaligned `react-native-svg` version resolved via `expo install --fix`

## [0.2.1] — 2026-07-21

### Added
- Mobile app scaffold with Expo SDK 54, Expo Router, TypeScript
- Login, register, and onboarding UI with validation and navigation
- Mobile auth backend — login with JWT, token refresh, logout, revoke-all tokens
- Owner dashboard mobile UI with navigation tabs
- Dark mode support for both mobile and web
- Pet Registration module (form UI + backend API)
- My Pets list screen with backend integration
- Mobile `ThemeContext` with light/dark theme persistence
- Mobile `AuthContext` with token lifecycle management
- `AppHeader` component for mobile screens
- `http` service with interceptors for auto-refresh on 401
- `storage` utility wrapping `expo-secure-store`
- `react-hook-form` + `Zod` schemas for pet registration form
- `BreedPicker` and `PhotoPicker` components
- Vet and owner route groups with role-based layouts
- Splash, icon, and favicon assets for mobile

### Changed
- `USER` and `OWNERPROFILE` database table attributes cleaned up (redundant fields removed)
- `frontend/src/context/ThemeContext.tsx` updated to support dark mode
- `frontend/src/context/AuthContext.tsx` refactored for shared mobile/web usage
- `frontend/src/services/http.ts` extracted as shared HTTP client
- `frontend/src/services/auth.ts` aligned with mobile auth flow
- Mobile `package.json` configured for Expo SDK 54 + React Native 0.81

### Fixed
- Redundant `USER` and `OWNERPROFILE` database attributes causing schema conflicts
- Mobile login not persisting auth state across app restarts

## [0.2.0] — 2026-07-20

### Added
- Clinic CRUD (list, detail, create, update, soft delete, status change)
- Clinic Admin auto-provisioning on clinic creation with welcome email
- Login endpoint with JWT access + refresh tokens
- Rate limiting on login (30 req/min per IP)
- Database indexes on commonly filtered columns
- Frontend code-splitting with `React.lazy()`

### Changed
- `.env.example` sanitized — no real credentials exposed
- `CreateClinicPage` now uses `react-hook-form` with Zod validation
- Email field required on clinic creation form
- Clinic stats optimized from 5 queries to 1 aggregate query
- Default Vite README replaced with project documentation

### Fixed
- Email not sent when clinic registered without email field
- Global throttle breaking custom `User` model (removed)

## [0.1.0] — 2026-07-17

### Added
- Project scaffold with Django + React + Vite + TypeScript
- Supabase PostgreSQL database connection
- Custom JWT authentication
- User model with role-based access (SUPER_ADMIN, CLINIC_ADMIN, VETERINARIAN, RECEPTIONIST, OWNER)
- StaffProfile model
- Audit logging system
- Super Admin dashboard with clinic stats
- Clinic list page with search, filter, sort, pagination
- Clinic detail page with edit modal and danger zone
- Dashboard layout with sidebar navigation and breadcrumbs
- Session expiry detection with toast notification
- UI component library (Button, Input, Textarea, Card, Alert, Badge, Modal, Toast)

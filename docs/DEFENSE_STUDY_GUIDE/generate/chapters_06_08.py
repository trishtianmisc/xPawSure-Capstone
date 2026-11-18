"""Chapters 6-8: Backend & Database, Mobile Architecture, Technical Decisions."""

from helpers import (h1, h2, h3, h4, body, bullet, numbered, label_para, table,
                     callout, code_block, source_note, figure, page_break)


def build(doc, ctx):
    chapter6(doc, ctx)
    chapter7(doc, ctx)
    chapter8(doc, ctx)


# ==================================================================== CHAPTER 6

def chapter6(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 6 \u2014 Backend and Database")

    h2(doc, "6.1 Django Project Structure")
    table(doc,
          ["Element", "Location / Detail"],
          [
              ["Project package", "backend/config/ \u2014 settings.py (354 lines), urls.py, wsgi.py, asgi.py"],
              ["Environment", "django-environ reads root .env (environ.Env.read_env(BASE_DIR.parent/'.env'), settings L13)"],
              ["Framework versions", "Django 5.2.6, DRF 3.16.1, simplejwt 5.5.1 (backend/requirements.txt)"],
              ["Apps (15)", "users, owners, pets, clinics, staff, appointments, ai_screenings, consultations, prescriptions, vaccinations, notifications, audit_log, reports, payments (+ token_blacklist)"],
              ["URL mounting", "All apps under /api/ (config/urls.py L8-22); admin/ separate"],
              ["Custom middleware", "core.middleware.MustChangePasswordMiddleware (settings L75)"],
              ["Production touches", "WhiteNoise static serving only when DEBUG=False (L80-84); gunicorn in requirements"],
              ["Production guard-rails", "ImproperlyConfigured raised for weak SECRET_KEY, wildcard hosts, sqlite DB, missing webhook secrets (L26-39, L116-120, L175-184)"],
          ],
          widths=[1.4, 5.1],
          caption="Table 6.1 \u2014 Backend skeleton (verified in backend/config/settings.py)")
    body(doc, "Architecture rule in force: thin views, thin serializers, logic in the service "
              "layer. Views validate and delegate (for example, OwnerScreeningListCreateView "
              "handles the HTTP concerns, then calls ScreeningService.create_screening for "
              "business rules).")

    h2(doc, "6.2 Models")
    body(doc, "Conventions across every model: UUIDField(default=uuid.uuid4) primary keys, "
              "uppercase db_table names, uppercase prefixed db_column names (usr_, own_, pet_, "
              "apt_, ais_ \u2026), soft deletes where noted, PROTECT foreign keys on medical "
              "records.")
    table(doc,
          ["Model (table)", "Key Fields & Relationships"],
          [
              ["User (USER)", "usr_id PK; usr_email unique; usr_password_hash; usr_role (SUPER_ADMIN/CLINIC_ADMIN/VETERINARIAN/RECEPTIONIST/OWNER); usr_token_version; usr_must_change_password; usr_deleted_at soft delete"],
              ["StaffProfile (STAFF_PROFILE)", "stf_id PK; usr_id 1:1 User; cln_id FK Clinic; position + license fields"],
              ["RevokedToken (REVOKED_TOKEN)", "rvt_jti unique \u2014 blacklisted refresh JTIs"],
              ["OwnerProfile (OWNER_PROFILE)", "own_id PK; usr_id 1:1 User; address; profile image"],
              ["Clinic / ClinicSettings / ClinicOperatingHours", "clinic identity + unique name/email + lat/long + status; 1:1 settings (consultation fee, owner-booking toggle, timezone); per-day hours"],
              ["Breed / Pet (PET)", "breed catalog; pet_id PK; own_id FK OwnerProfile (pets); brd_id FK; name/sex/birth/weight/color; microchip unique; qr_code fields; pet_is_active + pet_deleted_at"],
              ["Appointment (APPOINTMENT)", "apt_id PK; pet_id FK CASCADE; cln_id FK; stf_id FK; 9 apt_status values; scheduled_at; cancel/reschedule reasons; apt_created_by FK User; apt_screening FK AiScreening; apt_source_consultation 1:1"],
              ["VetSlot (VET_SLOT)", "per-vet date/time slots; unique (stf_id, vsl_date, vsl_start_time); 1:1 Appointment; vsl_status"],
              ["Disease (DISEASE)", "dis_code/dis_name unique; seeded with the 5 classes (migration 0002)"],
              ["AiScreening (AI_SCREENING)", "ais_id PK; pet_id FK CASCADE (screenings); dis_id FK PROTECT; confidence Decimal(5,2); ais_model_version; ais_inference_time_ms; ais_device; ais_source; ais_status; ais_claude_status/model/result/analyzed_at/latency/tokens; cross-analysis fields; ais_symptom_answers JSONField; created_at; indexes on (pet, created), status, claude status"],
              ["AiScreeningImage (AI_SCREENING_IMAGE)", "1:1 screening (image); asi_url; asi_storage_path; content type; size; asi_sha256 indexed"],
              ["Consultation (CONSULTATION)", "1:1 Appointment PROTECT; vet FK PROTECT; SOAP fields; con_diagnosis required; specific disease; follow-up fields"],
              ["Prescription / PrescriptionItem", "1:1 Consultation PROTECT; item rows: medicine, dosage, frequency, duration, route, quantity"],
              ["VaccinationRecord (VACCINATION_RECORD)", "pet/consultation/vet FKs PROTECT; name, brand, batch, dose, route, dates; vac_source VET|OWNER"],
              ["Notification (NOTIFICATION)", "user FK CASCADE; title/message; type (12 values); ntf_is_read; reference table/id"],
              ["AuditLog (AUDIT_LOG)", "usr_id plain UUID; action (22 values); module/table/record; old/new JSON; IP/device"],
              ["Payment / PaymentEvent (PAYMENT)", "pay_reference unique; clinic + owner FKs; 1:1 Appointment SET_NULL; amount/currency/method/status/provider; checkout URL/expiry; event rows unique (pay_id, evt_type)"],
          ],
          widths=[1.6, 4.9],
          font_size=8.5,
          caption="Table 6.2 \u2014 All major models (from models.py files)")

    h2(doc, "6.3 Serializers")
    bullet(doc, "ScreeningSerializer (ai_screenings/serializers.py L21): exposes ids, disease "
                "name/code, confidence, model version, inference ms, device, status, source, "
                "image block (url/content_type/size/sha256/created_at), nested claude block "
                "(L73), cross_analysis block (L86), is_booked annotation (L45), and "
                "symptom_answers (L30).")
    bullet(doc, "CreateScreeningSerializer (L149): pet_id, source (must be DEVICE), "
                "prediction, confidence 0\u2013100, model_version, inference_time_ms, device, "
                "claude_token, symptom_answers validated to \u226412 rows with keys exactly "
                "{question, answer} and \u2264300 chars each (L165-190).")
    bullet(doc, "Role-specific summaries: ScreeningSummarySerializer (vet/receptionist) and "
                "ClinicAdminScreeningSummarySerializer (L96, L127).")
    bullet(doc, "Each module keeps serializers thin \u2014 computed business values come from "
                "services, not serializer methods wherever possible.")

    h2(doc, "6.4 Views and Services")
    body(doc, "Views perform four jobs only: authenticate (already global), authorize "
              "(permission classes), validate input (serializer), delegate to service. The "
              "service layer owns cross-cutting rules \u2014 for example, "
              "ScreeningService.create_screening (services.py L63) re-checks the Claude gate "
              "(L75-89), resolves the Disease row by code/name (L40-46), stores Claude payload "
              "fields separately, runs compare_analyses (L115), inserts the row, stores the "
              "image, and writes the audit log (L144). Appointments services.py is the largest "
              "at 1,347 lines, reflecting slot/booking complexity.")

    h2(doc, "6.5 Complete API Endpoint Reference (verified)")
    h3(doc, "Auth")
    table(doc,
          ["Method", "Path", "Notes"],
          [
              ["POST", "/api/auth/login/", "JWT issue; throttle 30/min"],
              ["POST", "/api/auth/register/", "creates User + role profile"],
              ["POST", "/api/auth/refresh/", "rotating refresh"],
              ["POST", "/api/auth/logout/", "blacklists JTI"],
              ["POST", "/api/auth/change-password/", "requires current password"],
              ["GET, PUT", "/api/auth/profile/", "profile read/update"],
              ["POST", "/api/auth/sessions/revoke-all/", "bumps token_version"],
          ],
          widths=[1, 2.6, 2.9],
          caption="Table 6.3 \u2014 Auth endpoints (users/urls.py)")
    h3(doc, "The five traced flows")
    table(doc,
          ["Flow", "Method & Path", "Request", "Response", "Auth / Errors"],
          [
              ["1. Vision analysis",
               "POST /api/owner/screenings/vision-analysis/",
               "multipart: image (exactly 1 file)",
               "200: outcome {status, image_suitability, screening_eligibility, features, quality, message, rationale, recommendation} + signed token; nothing persisted",
               "Owner only; throttle 10/hr; 400 on multi/zero files; 200-with-failure outcome on provider errors (TIMEOUT/RATE_LIMITED/NOT_CONFIGURED/QUOTA)"],
              ["2. Screening create",
               "POST /api/owner/screenings/",
               "multipart: image, pet_id, source=DEVICE, prediction, confidence 0-100, model_version, inference_time_ms, device, claude_token, symptom_answers (JSON string, optional)",
               "201: ScreeningSerializer (ids, disease, confidence, image block, claude block, is_booked)",
               "Owner only; throttle 30/hr; 400 missing prediction/model_version; 404 foreign pet; 400 invalid/expired/mismatched token or gate not SUITABLE+ELIGIBLE; 502 storage failure"],
              ["3. Screening history",
               "GET /api/owner/screenings/?pet_id=&page=&page_size=20",
               "\u2014",
               "paginated list of ScreeningSerializer with is_booked annotation",
               "Owner only; scope = requesting owner; foreign pet_id \u2192 404; other roles \u2192 403"],
              ["4. Screening detail",
               "(no detail endpoint \u2014 spec-only in API_SPEC L1913-1946)",
               "\u2014",
               "mobile details screen filters the list client-side by id",
               "same owner scoping as history"],
              ["5. Appointment booking",
               "GET /api/owner/clinics/ \u2192 /owner/vets/ \u2192 /owner/slots/ then POST /api/owner/appointments/",
               "JSON: pet_id, slot/appointment fields, optional screening link",
               "created Appointment (status lifecycle) + notification",
               "Owner only; slot uniqueness (stf_id+date+time) enforced; validation errors 400; foreign resources 404"],
          ],
          widths=[1.1, 1.5, 1.6, 1.5, 1.8],
          font_size=8,
          caption="Table 6.4 \u2014 Traced API flows with formats and error contracts")
    h3(doc, "Other endpoint families (summary)")
    bullet(doc, "Pets: GET/POST /api/pets/, GET/PUT/DELETE /api/pets/{id}/, GET /api/breeds/, "
                "public QR: GET /api/pets/public/{qr_code}/ (throttled 60/min), clinic "
                "patients, receptionist pets.")
    bullet(doc, "Clinics: CRUD + /api/clinic/profile|settings|logo|operating-hours + stats; "
                "Super Admin clinic status PATCH.")
    bullet(doc, "Staff: /api/staff/ CRUD-ish + bulk-upload + activate/deactivate actions + "
                "stats.")
    bullet(doc, "Appointments: owner group, veterinarian group (start/reschedule/cancel/"
                "confirm-follow-up), schedule & slot generation, dashboard stats.")
    bullet(doc, "Records: consultations, prescriptions, vaccinations CRUD (vet-oriented; "
                "PROTECT semantics).")
    bullet(doc, "Notifications: list, unread-count, mark-read, read-all. Audit: GET "
                "/api/audit-logs/. Reports: summary/appointments/vet-workload/screenings/"
                "patients. Payments: checkout, list, mock confirm, PayMongo/Xendit webhooks.")

    h2(doc, "6.6 Authentication, Permissions, Validation, Error Handling")
    table(doc,
          ["Concern", "Implementation"],
          [
              ["Token config", "Access 30 min, refresh 7 days, ROTATE_REFRESH_TOKENS=True, Bearer header, USER_ID_CLAIM user_id (settings L347-354)"],
              ["Custom auth", "core.authentication.CustomJWTAuthentication resolves usr_id, rejects soft-deleted/inactive, enforces token_version match (L23-25)"],
              ["Permission classes", "core/permissions.py: IsSuperAdmin, IsClinicAdmin, IsClinicAdminReadOnly, IsVeterinarian, IsReceptionist, IsOwner, IsStaff, HasRole factory; default IsAuthenticated"],
              ["Throttling", "Scoped: login 30/min, public_pet 60/min, vision-analysis 10/hr, screening-create 30/hr (env-overridable)"],
              ["Input validation", "Zod client-side; DRF serializers server-side (confidence range, enum source, symptom_answers schema); image_service MIME/size/pixel/signature checks"],
              ["Error handling", "Provider-error mapping for Claude; storage failure \u2192 502; 404-for-403 scoping pattern; owner-readable detail strings; production settings fail-fast guards"],
              ["Audit", "AuditLog rows written by services for sensitive actions (screening create, etc.)"],
          ],
          widths=[1.4, 5.1],
          caption="Table 6.5 \u2014 Cross-cutting backend concerns")

    h2(doc, "6.7 Database \u2014 ERD and Relationships")
    figure(doc, ctx["diagrams"]["fig_erd"] if "fig_erd" in ctx["diagrams"] else ctx["diagrams"]["diagram_erd"],
           "Entity relationship diagram of the core XPawSure tables (from Django migrations).",
           number=ctx["next_fig"]())
    body(doc, "The backbone chain to memorize: USER \u20141:1\u2192 OWNER_PROFILE \u20141:N\u2192 PET "
              "\u20141:N\u2192 AI_SCREENING \u20141:1\u2192 AI_SCREENING_IMAGE; PET \u20141:N\u2192 APPOINTMENT "
              "\u20141:1\u2192 CONSULTATION \u20141:1\u2192 PRESCRIPTION \u20141:N\u2192 PRESCRIPTION_ITEM. "
              "APPOINTMENT.apt_screening links a booking to its screening; STAFF_PROFILE "
              "connects users to clinics and appointments.")
    h3(doc, "Schema design talking points")
    bullet(doc, "3NF with explicit reference tables (Breed, Disease) instead of free-text "
                "enums for medical categories.")
    bullet(doc, "UUID v4 PKs \u2014 non-guessable public identifiers (safe for QR/public URLs) and "
                "merge-friendly across environments.")
    bullet(doc, "Immutable medical history: PROTECT FKs block deletion cascades; business "
                "rules declare medical records immutable.")
    bullet(doc, "Soft delete (usr_deleted_at, pet_deleted_at) preserves audit continuity.")
    bullet(doc, "Symptom answers as JSONField \u2014 flexible, size-validated, and physically "
                "separate from AI columns so separation is schema-enforced.")
    bullet(doc, "Migration 0007 (137 lines) added all Claude columns + the image table; 0008 "
                "added ais_symptom_answers \u2014 schema evolution visible and reversible.")

    h2(doc, "6.8 Migrations, Image Storage, Ownership Enforcement")
    bullet(doc, "Migrations live per app (users 0001-0007, ai_screenings 0001-0008, "
                "appointments 0001-0007, etc.) and are the authoritative schema history \u2014 "
                "DATABASE_SCHEMA.md has minor stale extras (Appendix A item 7).")
    bullet(doc, "Image storage: image_service.store_screening_image writes to Supabase "
                "Storage when configured, else Django\u2019s local default_storage; DB-failure "
                "cleanup deletes the orphaned blob (L136-144). Size cap 5 MB, MIME "
                "jpeg/png/webp, pixel cap 40M, SHA-256 stored.")
    bullet(doc, "Ownership enforcement lives in the queryset: owner endpoints resolve own_id "
                "from the authenticated user; pet existence checks return 404 for foreign "
                "resources; tests cover cross-owner access (pets tests, screening tests) and "
                "receptionist-forbidden cases.")
    source_note(doc, "backend/config/settings.py, config/urls.py, */models.py, "
                     "*/serializers.py, ai_screenings/{views_owner, services, image_service}.py, "
                     "core/{permissions, authentication}.py, */urls.py, migrations/, "
                     "docs/api/API_SPEC.md, docs/database/DATABASE_SCHEMA.md.")


# ==================================================================== CHAPTER 7

def chapter7(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 7 \u2014 Mobile Application Architecture")

    h2(doc, "7.1 Project Structure")
    table(doc,
          ["Directory", "Contents"],
          [
              ["mobile/app/", "Expo Router routes: (auth)/, (owner)/, (vet)/, root _layout.tsx"],
              ["mobile/features/", "Domain modules \u2014 appointment, notification, payment, pet, profile, records, screening, vet \u2014 each with components/hooks/schemas/screens/types (+ __tests__)"],
              ["mobile/src/services/", "axios http.ts + per-domain API services (auth, pet, appointment, payment, notification, profile, records, vet, screening)"],
              ["mobile/src/context/", "AuthContext (session), ThemeContext (incl. dark mode)"],
              ["mobile/src/", "components/, utils/ (secure storage, errors), lib/queryClient.ts, theme/"],
              ["mobile/ai/", "services (tensorflow, imagePreprocess, customLayers.js), hooks (useAIScreening), decisionTree (knowledge, bayesian, adaptive, engine, summary), constants (classes, diseases), types"],
              ["mobile/assets/model/", "model.json, weights.bin (17,670,816 B), labels.txt, training_reference.json, README.md"],
              ["mobile/package.json", "Expo ~55, React 19.2, RN 0.83.10, @tensorflow/tfjs ^4.22, tfjs-react-native ^1.0, TanStack Query, axios, zod, react-hook-form, expo-secure-store, expo-image-manipulator/picker"],
          ],
          widths=[1.5, 5.0],
          font_size=9,
          caption="Table 7.1 \u2014 Mobile project layout")

    h2(doc, "7.2 Expo Router and Navigation")
    figure(doc, ctx["diagrams"]["diagram_navigation"],
           "Mobile navigation tree \u2014 route groups, tabs, and screening stack (verified from app/).",
           number=ctx["next_fig"]())
    bullet(doc, "File-based routing: each .tsx under app/ becomes a route; [id] segments are "
                "dynamic params; _layout.tsx files define stacks/tabs.")
    bullet(doc, "Role gating: the root layout chooses (auth) / (owner) / (vet) from auth state "
                "and role; (owner)/_layout.tsx redirects unauthenticated users to login and "
                "veterinarians to the vet group.")
    bullet(doc, "Owner tabs: Home, My Pets, Appointments, Records, Profile \u2014 with hidden "
                "routes for notifications, payments, and screenings (reachable via stack "
                "navigation, not shown as tabs).")
    bullet(doc, "Screening stack: pets/screening/index (capture) \u2192 adjust (questionnaire) \u2192 "
                  "result; history under screenings/index and screenings/[id].")
    callout(doc, "Navigation parameter passing (screening)",
            "resultNavigationParams.ts is the typed contract between adjust and result: the "
            "predictions array is forwarded byte-for-byte; answers travel separately with "
            "stopping metadata; blocked images pass state=INVALID_IMAGE and "
            "classifierSkipped='true'. Knowing this file by name answers most \u201Chow does data "
            "flow between screens?\u201D questions.",
            kind="key")

    h2(doc, "7.3 Screens and Components")
    table(doc,
          ["Screen (route)", "File", "Responsibilities"],
          [
              ["Login / Register", "app/(auth)/login.tsx, register.tsx", "credentials form, session creation"],
              ["Home", "app/(owner)/index.tsx", "owner dashboard"],
              ["Pets list/new/detail/edit", "app/(owner)/pets/* + features/pet/screens/*", "NewPetScreen, EditPetScreen, PetProfileScreen"],
              ["Screening capture", "app/(owner)/pets/screening/index.tsx", "pet selector, photo pick, Claude gate, classify, route (logic L152-269)"],
              ["Questionnaire", "app/(owner)/pets/screening/adjust.tsx", "Quick Skin Check \u2014 adaptive questions, finish contract (L118-122)"],
              ["Result", "app/(owner)/pets/screening/result.tsx", "Top-3 bars, CareGuidelinesCard (L428), SymptomSummaryCard, Save/Book (L463-486), save errors (L515-519)"],
              ["Screening history/details", "features/screening/screens/ScreeningHistoryScreen.tsx, ScreeningDetailsScreen.tsx", "list + empty states; details found client-side by id (L45)"],
              ["Appointments", "app/(owner)/appointments/{index,book,[id]}.tsx", "list, booking wizard, detail/cancel"],
              ["Records", "app/(owner)/records/*", "consultations/prescriptions/vaccinations detail views; vaccination create/edit"],
              ["Profile", "app/(owner)/profile/*", "view, edit, change-password"],
              ["Vet group", "app/(vet)/*", "dashboard, consultations (SOAP + diagnosis), schedule, profile"],
          ],
          widths=[1.5, 2.3, 2.7],
          font_size=8.5,
          caption="Table 7.2 \u2014 Key screens")

    h2(doc, "7.4 Hooks, State Management, Forms")
    bullet(doc, "TanStack Query is the state manager for server data: queryKey conventions "
                "(['screenings'], ['screenings','all'], per-pet keys), invalidation after "
                "mutations (useCreateScreening), loading/error states in screens.")
    bullet(doc, "Auth state: AuthContext (React context) exposes login/register/signOut/"
                "refreshUser; tokens persisted in expo-secure-store (native) or localStorage "
                "(web) via utils/storage.ts.")
    bullet(doc, "Feature hooks live beside their feature (features/*/hooks) \u2014 for example "
                "useAIScreening wraps ensureModel + screenImage with loading/error state.")
    bullet(doc, "Forms: React Hook Form + Zod schemas in features/*/schemas (client-side "
                "validation mirroring serializer rules).")
    bullet(doc, "No global Redux/Zustand \u2014 server state via Query, UI state via component "
                "state and context. This keeps the data layer single-sourced from the API.")

    h2(doc, "7.5 Image Handling and Model Inference Integration")
    numbered(doc, "expo-image-picker / camera produce the photo; imagePreprocess.prepareImageForInference "
                  "creates the shared \u2264512 px JPEG URI used for both the Claude upload and "
                  "local inference.")
    numbered(doc, "useAIScreening.ensureModel runs at capture-screen mount (model load + "
                  "warmup) so inference latency is not user-visible.")
    numbered(doc, "Gate approved \u2192 screenImage(path) \u2192 preprocess (224\u00d7224) \u2192 predict \u2192 "
                  "rank \u2192 navigate with params.")
    numbered(doc, "Model files load through expo-asset so they ship inside the binary (no "
                  "post-install download); training_reference.json powers the OOD check.")
    code_block(doc,
               "// tensorflow.service.ts (conceptual)\n"
               "await tf.setBackend('rn-webgl') || await tf.setBackend('cpu');\n"
               "const model = await tf.loadLayersModel(memoryWeights(modelJson, weightsBin));\n"
               "model.predict(zeros([1,224,224,3]));           // warmup\n"
               "const combined = tf.model({ inputs, outputs: [probs, gapFeatures] });",
               caption="Inference initialization essentials (tensorflow.service.ts L20-92, L169-211)")

    h2(doc, "7.6 API Integration and Error Handling")
    bullet(doc, "One axios instance; request interceptor attaches Bearer token; response "
                "interceptor handles 401 \u2192 refresh (queued) \u2192 replay or logout.")
    bullet(doc, "Base URL from EXPO_PUBLIC_API_URL; per-endpoint timeouts (45 s for "
                "vision-analysis).")
    bullet(doc, "Error surface patterns verified: banners (model load, analysis failure), "
                "inline rows (save failure), busy overlay with phase hints, empty states with "
                "CTAs, and backend detail strings shown verbatim to owners.")
    bullet(doc, "Screening-specific failure flags: classifierSkipped (gate blocked) and "
                "deviceFailed (inference failed after gate) \u2014 both preserve whatever Claude "
                "findings exist so the user is never left with a blank screen.")

    h2(doc, "7.7 Most Important Files \u2014 Interaction Map")
    table(doc,
          ["File", "Depends on / Connects to"],
          [
              ["app/(owner)/pets/screening/index.tsx", "comparison.ts (gate), useAIScreening (classify), screening service (vision-analysis), navigation \u2192 adjust/result"],
              ["ai/services/tensorflow.service.ts", "assets/model/*, customLayers.js, training_reference.json, diseases.ts thresholds"],
              ["ai/hooks/useAIScreening.ts", "tensorflow.service; consumed by capture screen"],
              ["ai/decisionTree/*", "knowledge.ts questions \u2192 bayesian engine \u2192 adaptive selector \u2192 summary; consumed by adjust.tsx"],
              ["features/screening/savePayload.ts", "result.tsx \u2192 useCreateScreening \u2192 src/services/screening.ts \u2192 Django"],
              ["features/screening/comparison.ts", "Claude response types; gate check used by capture screen"],
              ["features/screening/data/careGuidelines.ts", "getCareGuideline \u2192 CareGuidelinesCard (result + details screens)"],
              ["src/services/http.ts", "all feature services; token storage keys; refresh orchestration"],
              ["src/context/AuthContext.tsx", "auth service; storage utils; root layout routing"],
          ],
          widths=[2.4, 4.1],
          caption="Table 7.3 \u2014 File interaction map for defense navigation")
    source_note(doc, "Verified by directory listing and file reads under mobile/ on branch "
                     "feat/care-guidelines; tests under mobile/features/*/__tests__ "
                     "(comparison, resultNavigationParams, savePayload, careGuidelines, "
                     "bayesian, adaptive, summary).")


# ==================================================================== CHAPTER 8

def chapter8(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 8 \u2014 Technical Decisions and Justifications")
    callout(doc, "How to use this chapter",
            "Each decision lists: the actual implementation, the engineering rationale, "
            "advantages, limitations, alternatives considered, and a verdict. \u201CDocumented\u201D "
            "marks rationale stated in project documentation; \u201CEngineering interpretation\u201D "
            "marks analysis added by this guide \u2014 be transparent about which you are giving "
            "if pressed.",
            kind="note")

    decisions = [
        ("8.1 Why React Native and Expo?",
         "Cross-platform TypeScript mobile app (mobile/) with Expo Router navigation, built "
         "once for iOS/Android.",
         "Documented + engineering interpretation. One codebase reaches both platforms while "
         "sharing TypeScript types with the React web app; Expo Router\u2019s file-based routes "
         "map cleanly to role groups; the Expo ecosystem supplies camera, picker, secure "
         "store, and asset modules the app needs (engineer interpretation: these modules are "
         "exactly what the screening flow uses).",
         "One team, two platforms; fast iteration; OTA-friendly tooling; strong library "
         "ecosystem for TF.js.",
         "Native modules with heavy custom native code can be awkward under Expo Go / "
         "prebuild; runtime JS bridge overhead vs fully native; app-store review still "
         "required.",
         "Flutter (single Dart codebase), pure native (Kotlin/Swift \u2014 double cost), "
         "PWA (weak camera/offline/store presence).",
         "Right call for a capstone: maximum feature velocity, and TensorFlow.js support "
         "via tfjs-react-native was the deciding factor alongside shared code."),

        ("8.2 Why TensorFlow.js (and not a server-side model or TFLite)?",
         "TF.js Layers model (model.json + weights.bin) bundled in the app; inference via "
         "rn-webgl with CPU fallback (ai/services/tensorflow.service.ts).",
         "Documented architecture (\u201Cno classifier inference in Django\u201D). On-device inference "
         "keeps images private, eliminates per-inference server cost/latency, and works "
         "offline for classification. TF.js specifically was chosen over TFLite because the "
         "app is JavaScript \u2014 same language, same runtime, easier debugging, and the "
         "conversion pipeline (tensorflowjs_converter) is mature.",
         "Privacy, cost, latency, offline capability, single-language stack, no model "
         "server to operate.",
         "Bundle grows ~16.9 MB; WebGL quirks (mitigated by CPU fallback); historically "
         "less optimized than TFLite on some devices; float32 not quantized.",
         "TFLite via react-native-tfjs or custom native module (rejected: breaks the "
         "all-JS stack), server inference (rejected: privacy/cost/offline), ONNX Runtime.",
         "Defensible: state the trade-offs openly \u2014 we chose developer ergonomics and "
         "privacy over squeezing the last MB, and the exact-size loader check plus "
         "verify_mobile_model.py guard the known TF.js risks."),

        ("8.3 Why on-device inference specifically?",
         "All prediction executes in-app; Django never imports TensorFlow.",
         "Documented (AI_MODULE: \u201CNo TensorFlow.js classifier inference runs in Django\u201D). "
         "Pet-skin photos are sensitive personal data \u2014 keeping them on-device unless the "
         "owner explicitly saves is a privacy win worth stating to the panel.",
         "Strong privacy story; no GPU hosting; instant results; simple backend scaling "
         "(only CRUD).",
         "Model updates require app releases; device heterogeneity (CPU fallback for "
         "old phones); no server-side ensembling in real time.",
         "Server inference behind the API (simple centrally, worse privacy/cost/latency), "
         "hybrid (local quick check + server confirm \u2014 explicitly rejected by the "
         "never-fuse rule).",
         "The privacy argument is your strongest answer here: \u201Cthe photo is judged on the "
         "owner\u2019s own phone first.\u201D"),

        ("8.4 Why Django REST Framework?",
         "Django 5.2 + DRF 3.16 with thin views, serializer validation, service layer, 15 "
         "apps (backend/).",
         "Documented architecture rules (thin views, service layer). DRF gives batteries: "
         "serializer validation, permission classes, throttling, pagination, browsable API "
         "\u2014 all used (throttles, pagination, and role permissions verified in settings).",
         "Rapid, consistent APIs; ORM removes raw-SQL bugs; permission framework maps 1:1 "
         "to the five roles; huge ecosystem.",
         "Python\u2019s throughput is fine here but not for heavy compute (irrelevant \u2014 no ML "
         "server-side); verbose compared to FastAPI for pure JSON APIs.",
         "FastAPI (async speed, less batteries-included), Node/Express (stack uniformity), "
         "Rails/Laravel.",
         "Best fit for a team needing structure: the permission/serializer/throttle "
         "triad directly implements the business rules."),

        ("8.5 Why PostgreSQL (Supabase)?",
         "Supabase-hosted PostgreSQL via DATABASE_URL (dj-database-url), 22 tables, UUID "
         "PKs, JSONField for symptom answers.",
         "Documented (DATABASE_SCHEMA: Supabase PostgreSQL, 3NF, UUID v4). Relational "
         "integrity matters \u2014 appointments reference pets, vets, clinics, slots with "
         "uniqueness constraints; PROTECT FKs enforce medical-history immutability "
         "(engineer interpretation: a document store would weaken exactly these "
         "guarantees).",
         "ACID transactions (booking slot races), constraints as safety nets, rich "
         "querying for reports, mature ecosystem, Supabase adds storage/auth/realtime.",
         "Vertical scaling needs care; requires relational modeling discipline; Supabase "
         "is a vendor dependency.",
         "MongoDB (schemaless flexibility, weaker integrity), MySQL (fine but Postgres "
         "JSON + constraint depth wins), Supabase\u2019s Postgres vs raw RDS/Neon.",
         "Constraints are load-bearing: the unique slot constraint is what prevents double "
         "booking \u2014 cite that specific example."),

        ("8.6 Why Claude Vision (and what for exactly)?",
         "Backend Anthropic integration producing suitability, eligibility, visible "
         "features, constrained label, rationale, recommendation via forced tool use "
         "(claude_service.py).",
         "Documented (AI_MODULE two-component design). A vision-language model adds "
         "judgment the CNN cannot express: \u201Cthis is a photo of a human hand\u201D, \u201Cblurry, "
         "no lesion visible\u201D \u2014 semantic triage beyond 5-way classification.",
         "Catches bad inputs before classification; produces owner-readable explanations; "
         "enforces the no-diagnosis posture in natural language; structured tool output is "
         "validatable.",
         "Network dependency, cost per screening, rate limits (10/hr), latency (45 s "
         "timeout), non-determinism mitigated by temperature 0 + schema validation.",
         "A custom CNN quality-filter classifier (labeled data needed), heuristics "
         "(blur/laplacian only \u2014 too weak for \u201Cwrong subject\u201D), no gate at all (worse "
         "UX when the model scores a blurry photo confidently).",
         "Frame Claude as a safety/UX layer, not the brain \u2014 panel confusion here is the "
         "most common AI question."),

        ("8.7 Why image suitability validation first?",
         "Gate-before-classify: vision-analysis runs before any inference; non-eligible "
         "images never reach the model (capture screen flow).",
         "Documented in BUSINESS_RULES \u00A715 (gate mandatory) \u2014 note: one stale workflow "
         "diagram in \u00A719 shows otherwise; \u00A715 and code are authoritative (Appendix A item "
         "3). Garbage-in protection: a confident prediction on a non-skin photo would be "
         "the system\u2019s worst failure mode.",
         "Prevents confident nonsense outputs; better UX (clear explanation instead of a "
         "wrong score); consistent with the not-a-diagnosis positioning.",
         "Adds latency + network dependency to every screening; a Claude outage blocks "
         "screening entirely (documented failure mode).",
         "Classify-first then quality-check (wastes compute, may flash a bad result), "
         "client-only blur checks (already present as a cheap second line, insufficient "
         "alone).",
         "Explain ordering as defense-in-depth: Claude gate (semantic) + brightness/variance "
         "gates (numeric) + SHA-256 token binding (integrity)."),

        ("8.8 Why a questionnaire at all?",
         "Optional 12-question Quick Skin Check after a DISEASE_DETECTED result; Bayesian "
         "answer weighting (decisionTree/*).",
         "Documented (BAYESIAN_REFINEMENT). Images lack history \u2014 itch duration, spread, "
         "recurrence. The questionnaire captures owner-reported context that clinicians "
         "would ask anyway.",
         "Structured symptom capture (vs free text); fast (minutes); produces a summary "
         "card; doubles as an interaction design showcase.",
         "Self-reported data is unreliable; adds flow friction (skippable, so often empty); "
         "early stopping currently disabled (Appendix A item 8).",
         "Free-text notes (unstructured, hard to display), no questionnaire (loses context), "
         "vet-verified intake (defeats the at-home purpose).",
         "Always pair the answer with \u201Cand it cannot change the AI prediction \u2014 see next "
         "decision.\u201D"),

        ("8.9 Why adaptive question ordering?",
         "selectNextQuestion maximizes discrimination between the current leading and "
         "runner-up class (adaptive.ts L132-161); enabled for the "
         "bayesian-provisional-v1 refinement method.",
         "Documented (AI decision tree docs). Classic active-learning idea: ask the question "
         "that best separates the two hypotheses you cannot yet distinguish \u2014 fewer "
         "questions for the same information gain.",
         "Smarter than fixed order; can shorten the questionnaire; explainable scoring "
         "(discrimination is easy to show on slides).",
         "Slightly more complex to explain; usefulness depends on the weight tables being "
         "well-calibrated; without early stopping, time savings are partial.",
         "Fixed random order (simpler, less informative), full decision tree with branches "
         "(harder to maintain, less transparent).",
         "If asked for the formula: it picks argmax over unanswered questions of the "
         "discrimination metric between leader and runner-up posteriors."),

        ("8.10 Why keep questionnaire answers separate from predictions?",
         "Answers stored only in ais_symptom_answers; savePayload passes predictions "
         "byte-for-byte; backend tests assert answers never touch AI fields; care-guideline "
         "lookup ignores answers.",
         "Documented as a hard architectural contract (AI_MODULE \u00A7: questionnaire "
         "supplementary only; BUSINESS_RULES \u00A715). If answers influenced the score, the "
         "system would no longer be measuring the image model \u2014 evaluations become "
         "meaningless and the \u201CAI prediction\u201D label becomes dishonest.",
         "Clean provenance (what came from the image vs the owner); testable invariant; "
         "vets can trust the stored prediction; keeps FDA-style \u201Cinput\u201D claims simple.",
         "Forfeits potential accuracy gains from fusing modalities; two UI blocks to "
         "explain instead of one.",
         "Fusion score (explicitly forbidden by the never-average rule), questionnaire-first "
         "prediction (misrepresents image AI), hiding answers entirely (wastes useful "
         "context).",
         "Verdict line: separation is a correctness and honesty requirement, not a "
         "technical limitation."),

        ("8.11 Why preliminary screening instead of diagnosis?",
         "Wording, UI disclaimers, prompt constraints, forbidden medication content, "
         "recommend-vet behavior everywhere.",
         "Documented business rule (AI never provides a diagnosis). Legal/ethical: a "
         "capstone app must not claim diagnostic capability; also practical \u2014 920 images "
         "cannot support diagnostic claims.",
         "Honest positioning; no regulatory overreach; builds trust by deferring to vets; "
         "protects the project.",
         "Lower perceived wow-factor than \u201Cdiagnosis AI\u201D; must be communicated consistently "
         "everywhere (it is).",
         "Diagnostic framing (unethical + unsupported by data), no AI at all (loses the "
         "project\u2019s purpose).",
         "State the three enforcement layers: prompt constraints, deterministic validation, "
         "and UI wording \u2014 plus dataset-scale honesty."),

        ("8.12 Why Care Guidelines?",
         "Static, class-matched educational card on result + details screens "
         "(careGuidelines.ts), marked sample content pending veterinary review.",
         "Documented (AI_MODULE: guidelines replace review cards). A bare prediction leaves "
         "the owner anxious with nothing actionable \u2014 guidelines convert \u201Cwhat the AI "
         "thinks\u201D into \u201Cwhat to do while booking the vet visit\u201D without prescribing.",
         "Actionable next steps; zero runtime cost (static data); consistent across history "
         "views; content is testable (careGuidelines.test.ts).",
         "Content is mock until vets review it (called out openly); static means app "
         "release to update; five fixed classes only.",
         "Generic first-aid page (less relevant), LLM-generated per-case advice (risk of "
         "treatment-like output), no guidance (poor UX after an alarming result).",
         "Present honestly: \u201Cimplemented structure, pending clinical sign-off \u2014 the "
         "disclaimer ships in the data file itself.\u201D"),

        ("8.13 Why maintain screening history?",
         "GET /api/owner/screenings/ + history/details screens with is_booked annotation "
         "and diagnosis-comparison fields on the model.",
         "Documented (BUSINESS_RULES \u00A715 records screening history; ais_is_correct / "
         "ais_compared_diagnosis store the vet\u2019s later diagnosis). Longitudinal record: "
         "recurrence tracking and model-improvement feedback loops require history.",
         "Continuity of care; enables vet review of progression; feeds future dataset "
         "building via diagnosis comparison; is_booked links screening \u2192 appointment.",
         "Storage cost for images; history quality depends on owner honesty; detail view "
         "currently client-side filtered (no detail endpoint).",
         "Latest-result-only (loses progression), server-side detail endpoint (future "
         "improvement), export/PDF (not implemented).",
         "The diagnosis-comparison fields are your best \u201Cwhat\u2019s next for ML\u201D answer \u2014 they "
         "are already collecting ground truth."),

        ("8.14 Why this authentication and data-protection design?",
         "SimpleJWT (30 min/7 day, rotation), token_version global revocation, "
         "MustChangePassword middleware, role permission classes, owner-scoped querysets, "
         "HMAC-bound screening tokens, throttles, audit log.",
         "Documented (AUTHENTICATION module docs + business rules on roles). Defense in "
         "depth: stolen access token expires in 30 minutes; refresh rotation limits replay; "
         "404-not-403 scoping avoids leaking resource existence; every record belongs to "
         "exactly one clinic/owner.",
         "Industry-standard JWT pattern with extra revocation robustness; permissions map "
         "1:1 to the five roles; audit trail for accountability.",
         "JWT statelessness normally prevents instant logout \u2014 solved here via "
         "token_version (cost: one extra check per request); client must handle refresh "
         "queueing complexity (it does).",
         "Session cookies (poor fit for mobile), long-lived tokens (theft risk), Firebase "
         "Auth (vendor lock-in; project chose self-hosted JWT).",
         "Answer with specifics: 30-minute expiry + token_version + SHA-256 image binding "
         "is a stronger story than \u201Cwe use JWT.\u201D"),
    ]

    for title, impl, rationale, pros, cons, alts, verdict in decisions:
        h2(doc, title)
        label_para(doc, "Actual implementation: ", impl)
        label_para(doc, "Rationale: ", rationale)
        h4(doc, "Advantages")
        for p in pros.split("; "):
            bullet(doc, p)
        h4(doc, "Limitations")
        for c in cons.split("; "):
            bullet(doc, c)
        h4(doc, "Alternatives considered")
        body(doc, alts)
        h4(doc, "Verdict")
        body(doc, verdict)

    source_note(doc, "\u201CDocumented\u201D rationale is drawn from docs/architecture/*, "
                     "docs/business/BUSINESS_RULES.md, docs/ai/* and mobile/README-level "
                     "artifacts; statements marked engineering interpretation are analysis "
                     "added by this study guide and should be presented as your own "
                     "reasoning, not as quotation from project docs.")

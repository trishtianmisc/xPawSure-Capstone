"""Chapters 1-3: Project Overview, System Architecture, User Journeys."""

from docx.enum.text import WD_ALIGN_PARAGRAPH
from helpers import (h1, h2, h3, h4, body, bullet, numbered, label_para, table,
                     callout, code_block, source_note, figure, page_break,
                     rich, panel_q)


def build(doc, ctx):
    chapter1(doc, ctx)
    chapter2(doc, ctx)
    chapter3(doc, ctx)


# ==================================================================== CHAPTER 1

def chapter1(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 1 \u2014 Project Overview")

    h2(doc, "1.1 What XPawSure Is")
    body(doc, "XPawSure is an AI-assisted veterinary management system built as a capstone "
              "project. It connects pet owners with veterinary clinics through two client "
              "applications \u2014 a React Native mobile app for pet owners and veterinarians, and a "
              "React web dashboard for clinic staff \u2014 backed by a Django REST Framework API and "
              "a PostgreSQL database hosted on Supabase. Its flagship feature is a single-photo "
              "canine skin-condition screening that runs a Convolutional Neural Network (CNN) "
              "directly on the owner's phone and pairs the result with an independent Claude "
              "Vision image-triage check, before the owner books a veterinary consultation.")
    body(doc, "XPawSure is a management system first and a screening aid second. It handles "
              "appointments, pet records, consultations, prescriptions, vaccinations, payments, "
              "notifications, and clinic staff administration \u2014 with AI screening embedded as one "
              "workflow inside the appointment journey, never as a standalone diagnostic service.")

    h2(doc, "1.2 The Problem")
    body(doc, "Skin conditions are among the most common reasons pet owners visit a "
              "veterinary clinic, yet owners frequently face these pain points:")
    bullet(doc, "Skin problems are noticed at home but owners cannot judge severity, so they either "
                "delay care or panic-visit the clinic for harmless irritations.", bold_prefix="Delay and uncertainty: ")
    bullet(doc, "Information reaching the vet is anecdotal (\u201Cit looks red, it is spreading\u201D) with "
                "no structured record of when the owner first observed the condition.",
           bold_prefix="Unstructured symptom reporting: ")
    bullet(doc, "Clinics rely on paper or generic systems with no link between an owner\u2019s "
                "at-home observation and the clinic\u2019s appointment and record keeping.",
           bold_prefix="Fragmented records: ")
    bullet(doc, "Owners cannot easily retrieve past consultations, prescriptions, or "
                "vaccination history when switching clinics or traveling.",
           bold_prefix="No continuity of care: ")
    body(doc, "XPawSure addresses these problems with one integrated system: an on-device AI "
              "screening gives the owner an immediate, private preliminary assessment; that "
              "screening then flows directly into an appointment booking; and the clinic receives "
              "a structured record linked to the pet\u2019s full medical history.")

    h2(doc, "1.3 Objectives")
    numbered(doc, "Develop a mobile and web veterinary management system covering appointments, "
                  "pet records, consultations, prescriptions, and vaccinations.")
    numbered(doc, "Implement an on-device CNN classifier that performs single-photo preliminary "
                  "screening of five canine skin conditions without sending the image to a server "
                  "for inference.")
    numbered(doc, "Validate every uploaded image through an independent Claude Vision triage gate "
                  "(image suitability and screening eligibility) before classification.")
    numbered(doc, "Keep AI output strictly preliminary \u2014 the system recommends veterinary "
                  "evaluation and never issues a diagnosis or treatment plan.")
    numbered(doc, "Enforce role-based access so the five user types see only the data and actions "
                  "their role permits, with every record scoped to exactly one clinic or owner.")
    numbered(doc, "Provide owners with a continuous record: screening history, appointments, "
                  "consultations, prescriptions, and vaccinations in one place.")
    numbered(doc, "Deliver clinic staff a web dashboard for daily operations, plus a veterinarian "
                  "mobile workflow for consultations and schedules.")

    h2(doc, "1.4 Intended Users")
    table(doc,
          ["User Type", "Primary Platform", "Main Capabilities"],
          [
              ["Pet Owner", "Mobile app", "Register pets, run AI screening, book appointments, view records, receive notifications"],
              ["Veterinarian", "Mobile app (vet group) + web", "View schedule, start consultations, write SOAP notes, diagnoses, prescriptions, vaccinations"],
              ["Receptionist", "Web dashboard", "Register walk-in pets and owners, manage appointment front-desk operations"],
              ["Clinic Admin", "Web dashboard", "Manage staff, clinic settings, operating hours, screening statistics, oversee operations"],
              ["Super Admin", "Web dashboard", "Cross-clinic oversight: clinic onboarding and status management"],
          ],
          widths=[1.3, 1.4, 3.8],
          caption="Table 1.1 \u2014 The five XPawSure user types")
    body(doc, "Business rules pin these boundaries down: receptionists cannot create "
              "prescriptions, clinics are onboarded manually by the Super Admin, and every record "
              "belongs to exactly one clinic (or one owner) with only the Super Admin holding "
              "cross-clinic access.")

    h2(doc, "1.5 Scope and Limitations")
    h3(doc, "In scope")
    bullet(doc, "Owner-side pet management, AI screening, appointment booking, and record viewing.")
    bullet(doc, "Veterinarian consultation workflow (SOAP notes, diagnosis, prescriptions, "
                "vaccinations) on mobile.")
    bullet(doc, "Clinic administration on web: staff, settings, schedules, reports, payments.")
    bullet(doc, "Five-class canine skin-condition preliminary screening from a single photo.")
    bullet(doc, "Notification and audit-log infrastructure.")
    h3(doc, "Out of scope / current limitations")
    bullet(doc, "The system does not diagnose. AI output is a preliminary risk indicator only.")
    bullet(doc, "Care Guidelines content is mock educational text explicitly marked "
                "\u201Csample content \u2014 pending veterinary review\u201D "
                "(\u00A73.5 explains this in detail).")
    bullet(doc, "Multi-photo screening, lesion segmentation, and breed-specific models are not "
                "implemented.")
    bullet(doc, "Cross-analysis and Independent Image Review results exist in the API data model "
                "but are intentionally not displayed in the user-facing interface.")
    bullet(doc, "The dataset is limited (920 images, \u00A74.2), so the model is a capstone-grade "
                "classifier, not a clinically validated one.")

    h2(doc, "1.6 Supported Canine Skin-Condition Classes")
    body(doc, "The classifier outputs exactly five classes. Class order is fixed by "
              "mobile/ai/constants/classes.ts and must match the training label order:")
    table(doc,
          ["#", "Class Label", "Condition", "Notes"],
          [
              ["0", "ALLERGIC_DERMATITIS", "Allergic dermatitis", "Fewest training samples (54); highest class weight (3.0)"],
              ["1", "BACTERIAL", "Bacterial skin infection", "121 training samples"],
              ["2", "FUNGAL", "Fungal skin infection", "134 training samples; best-performing class"],
              ["3", "HOTSPOT", "Hot spot (acute moist dermatitis)", "93 training samples"],
              ["4", "MANGE", "Mange (parasitic)", "239 training samples; largest class"],
          ],
          widths=[0.5, 1.7, 1.9, 2.6],
          caption="Table 1.2 \u2014 The five output classes (alphabetical order = model output index order)")
    source_note(doc, "mobile/ai/constants/classes.ts; training folder "
                     "models/class_names_clean_5class_s42.json; dataset counts from "
                     "ProcessedDataset224_Clean_5class/Train.")

    h2(doc, "1.7 Main Application Features")
    table(doc,
          ["Feature", "Description", "Key Implementation"],
          [
              ["Authentication", "Register, login, refresh, logout, change password, profile", "SimpleJWT access/refresh tokens, token_version revocation"],
              ["Pet management", "Add/edit pets, QR code, breed list, weight/sex/birth", "Owner-scoped queryset; QR public endpoint"],
              ["AI screening", "Single photo \u2192 Claude gate \u2192 on-device CNN \u2192 Top-3 result", "TF.js EfficientNetB0 + Claude vision-analysis"],
              ["Questionnaire", "Optional 12-question \u201CQuick Skin Check\u201D with adaptive ordering", "Bayesian weights; display-only answers"],
              ["Care Guidelines", "Class-matched educational care tips on the result screen", "Static TS data; primary-prediction lookup only"],
              ["Screening history", "List + detail of past screenings with symptoms", "Owner-scoped GET /owner/screenings/"],
              ["Appointments", "Owner booking, vet schedule, slots, cancel/reschedule", "Appointment + VetSlot models, 9-status lifecycle"],
              ["Consultations", "SOAP notes, diagnosis, follow-up", "Immutable Consultation tied 1:1 to Appointment"],
              ["Prescriptions / Vaccinations", "Medicine items and vaccination records", "PROTECT FKs \u2014 medical history immutable"],
              ["Records view", "Owner view of consultations, prescriptions, vaccinations", "Read-only owner endpoints"],
              ["Notifications", "Appointment, screening, system messages", "Notification model, unread count, mark-read"],
              ["Payments", "Consultation fee checkout (PayMongo/Xendit, mock flow)", "Payment + PaymentEvent; one payment = one appointment"],
              ["Reports", "Summary, appointments, vet workload, screenings, patients", "Aggregation services, clinic-scoped"],
          ],
          widths=[1.4, 2.6, 2.6],
          caption="Table 1.3 \u2014 Major features and where they live")

    h2(doc, "1.8 System Components")
    body(doc, "XPawSure has six major components:")
    numbered(doc, "Mobile app (React Native, Expo, TypeScript, Expo Router) \u2014 owner and "
                  "veterinarian workflows, including the TensorFlow.js classifier.")
    numbered(doc, "Web frontend (React, Vite, TypeScript) \u2014 clinic admin, receptionist, and "
                  "veterinarian dashboards.")
    numbered(doc, "Backend API (Django 5.2, Django REST Framework) \u2014 thin views delegating to a "
                  "service layer, with SimpleJWT authentication and role permissions.")
    numbered(doc, "Database (PostgreSQL on Supabase, 22 tables, UUID primary keys) \u2014 3NF schema "
                  "with prefixed columns and soft deletes.")
    numbered(doc, "Claude Vision service (Anthropic API via Django) \u2014 image suitability and "
                  "screening eligibility gate; never the primary predictor.")
    numbered(doc, "Offline training project (Python, TensorFlow/Keras) \u2014 EfficientNetB0 "
                  "training, evaluation, and TensorFlow.js export; lives outside the app repo.")

    h2(doc, "1.9 Overall Workflow")
    numbered(doc, "Owner registers, logs in, and adds a pet (species, breed, birth date).")
    numbered(doc, "Owner opens Screening, selects the pet, and captures exactly one photo.")
    numbered(doc, "The photo is downsampled to \u2264512 px and sent to the backend vision-analysis "
                  "endpoint; Claude judges image suitability and screening eligibility.")
    numbered(doc, "If SUITABLE + ELIGIBLE, the backend returns an HMAC-signed token bound to "
                  "that user and that exact image (SHA-256).")
    numbered(doc, "The mobile app runs the TensorFlow.js classifier on-device at 224\u00d7224, "
                  "producing the primary prediction with Top-3 probabilities.")
    numbered(doc, "The result screen shows the primary prediction, model score, Top-3 list, "
                  "Care Guidelines, and (optionally) the questionnaire symptom summary.")
    numbered(doc, "Owner saves; the app POSTs the screening with the Claude token, and the "
                  "backend re-validates everything before inserting the row.")
    numbered(doc, "Owner books an appointment, optionally linked to that screening "
                  "(\u00A73.7).")
    numbered(doc, "Veterinarian consults, records the diagnosis; the system later compares the "
                  "diagnosis with the AI prediction for model-improvement tracking.")

    h2(doc, "1.10 Why \u201CAI-Assisted Preliminary Screening\u201D and Not Diagnosis")
    callout(doc, "Core positioning statement",
            "XPawSure\u2019s AI produces a preliminary risk indicator, not a diagnosis. Every "
            "screening result is framed as guidance to seek veterinary evaluation, and no part "
            "of the system ever prescribes medication or declares a confirmed disease.",
            kind="key")
    body(doc, "This is enforced technically, not just by wording:")
    bullet(doc, "The Claude system prompt explicitly forbids diagnosing, giving confidence "
                "percentages, prescribing, or generating treatment plans "
                "(backend/ai_screenings/claude_service.py SYSTEM_PROMPT).")
    bullet(doc, "The mobile UI labels the flow as screening with a disclaimer card; the model "
                "score is presented as a model score, not a probability of disease.")
    bullet(doc, "Care Guidelines are educational and vet-referral oriented, never treatment "
                "plans \u2014 the data file forbids medication and dosage content.")
    bullet(doc, "Business rules state AI never provides a diagnosis; medical history stays "
                "immutable and veterinarian-authored.")
    bullet(doc, "The questionnaire answers can never alter the classifier\u2019s prediction "
                "(\u00A73.4) \u2014 the AI output the vet sees is exactly what the model produced.")

    h2(doc, "1.11 Two-Level Explanation")
    h3(doc, "Simple explanation (for non-technical panel members)")
    body(doc, "XPawSure is an app that helps pet owners take better care of their animals. An "
              "owner can register their dog, take one photo of a skin problem, and get an instant "
              "second opinion about what to do next \u2014 for example, whether the photo is even "
              "good enough to judge and which of five common skin conditions it most resembles. "
              "The app is careful: a cloud AI first checks that the photo is usable, then a small "
              "AI inside the phone studies it, and the app clearly says this is not a diagnosis. "
              "With one tap the owner books a veterinarian, and the vet receives the screening "
              "plus the pet\u2019s full history. The clinic side handles appointments, checkups, "
              "prescriptions, and records so nothing is lost between visits.")
    h3(doc, "Technical explanation (for IT/CS panel members)")
    body(doc, "XPawSure is a three-tier system. The React Native (Expo) client embeds a "
              "TensorFlow.js EfficientNetB0 classifier \u2014 fine-tuned from ImageNet weights on a "
              "920-image five-class canine dataset \u2014 which executes in a WebGL (CPU fallback) "
              "runtime entirely on-device. Inference inputs are single JPEG images resized to "
              "224\u00d7224, with per-channel normalization implemented inside the model graph via "
              "custom Normalization/Rescaling layers. Before inference, the same image is "
              "uploaded to a Django REST Framework backend endpoint that calls the Anthropic "
              "Claude API with a forced-tool structured-output prompt to classify image "
              "suitability and screening eligibility; the response is bound to the user and the "
              "image\u2019s SHA-256 digest in an HMAC-signed token (Django signing, 1-hour expiry). "
              "Screening creation re-validates that token server-side and rejects any request "
              "that does not carry a SUITABLE + ELIGIBLE verdict. Persistence is PostgreSQL "
              "(Supabase) with UUID keys through Django ORM models; authentication is SimpleJWT "
              "with rotating refresh tokens and a token_version claim for global revocation. "
              "Questionnaire answers are stored as a display-only JSON array and structurally "
              "cannot influence the stored prediction or confidence.")
    h2(doc, "1.12 Memorizable Project Overview (60 seconds)")
    callout(doc, "Say this when asked \u201CWhat is XPawSure?\u201D",
            "XPawSure is an AI-assisted veterinary management system with a mobile app for pet "
            "owners and veterinarians and a web dashboard for clinic staff. Its core feature is "
            "single-photo canine skin screening: a Claude Vision gate first verifies the image "
            "is suitable and eligible, then a TensorFlow.js EfficientNetB0 classifier running "
            "entirely on the owner\u2019s phone predicts one of five skin conditions and shows the "
            "Top-3 results with care guidelines. The AI never diagnoses \u2014 it recommends seeing "
            "a veterinarian, and the screening flows straight into appointment booking. Behind "
            "it, a Django REST Framework API with PostgreSQL stores pets, screenings, "
            "appointments, consultations, prescriptions, and vaccinations, all protected by "
            "JWT authentication and role-based permissions. The model was trained offline on 920 "
            "images and reached 93.71% accuracy on a 143-image held-out test set.",
            kind="key")
    source_note(doc, "Verified against repository docs (docs/architecture/AI_MODULE.md, "
                     "docs/business/BUSINESS_RULES.md) and source code as cited throughout "
                     "this guide.")


# ==================================================================== CHAPTER 2

def chapter2(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 2 \u2014 Complete System Architecture")

    h2(doc, "2.1 Technology Stack and Responsibilities")
    table(doc,
          ["Layer / Technology", "Role in XPawSure", "Verified Location"],
          [
              ["React Native 0.83 + Expo ~55", "Cross-platform mobile client (iOS/Android) for owners and vets", "mobile/package.json"],
              ["Expo Router", "File-based navigation with route groups (auth)/(owner)/(vet)", "mobile/app/"],
              ["TypeScript", "Typed code across mobile and web", "mobile/, frontend/React/"],
              ["TensorFlow.js 4.22 (+ tfjs-react-native)", "On-device CNN inference; WebGL backend with CPU fallback", "mobile/ai/services/tensorflow.service.ts"],
              ["TanStack Query", "Server-state cache, invalidation, loading/error UI", "mobile/src/lib/queryClient.ts"],
              ["React Hook Form + Zod", "Forms and schema validation", "mobile/features/*/schemas/"],
              ["axios", "HTTP client with JWT interceptor and refresh queueing", "mobile/src/services/http.ts"],
              ["expo-secure-store", "Token storage in the OS keychain (native)", "mobile/src/utils/storage.ts"],
              ["Django 5.2.6 + DRF 3.16", "REST API, ORM, admin logic, serialization", "backend/config, backend/*"],
              ["SimpleJWT 5.5.1", "Access/refresh tokens, rotation, blacklist", "backend/config/settings.py L347-354"],
              ["PostgreSQL (Supabase)", "Production database, 22 tables, UUID PKs", "DATABASE_URL env; database/"],
              ["Supabase Storage", "Screening and profile image blobs", "backend/core/storage_service.py"],
              ["Anthropic Claude API", "Image suitability/eligibility triage + constrained comparison", "backend/ai_screenings/claude_service.py"],
              ["React + Vite", "Web dashboards (clinic admin, receptionist, vet, super admin)", "frontend/React/src/"],
              ["WhiteNoise + gunicorn", "Static files and WSGI serving when DEBUG=False", "backend/config/settings.py L80-84"],
          ],
          widths=[1.9, 3.0, 1.6],
          font_size=9,
          caption="Table 2.1 \u2014 Verified technology stack")
    callout(doc, "Naming note (important for the panel)",
            "The mobile classifier runs with TensorFlow.js (model.json + weights.bin), not "
            "TensorFlow Lite \u2014 there are no .tflite files anywhere in the application "
            "repository. If a panelist asks about \u201CTFLite conversion,\u201D explain that the "
            "model is exported to TensorFlow.js Layers format and bundled into the app; see "
            "the Discrepancy Register (Appendix A, item 1) and \u00A74.7.",
            kind="disc")

    h2(doc, "2.2 High-Level Architecture")
    figure(doc, ctx["diagrams"]["diagram_high_level"],
           "High-level system architecture \u2014 mobile client, Django backend, Claude API, and data stores.",
           number=ctx["next_fig"]())
    body(doc, "Reading the diagram:")
    bullet(doc, "The mobile app owns the screens, the on-device classifier, and the "
                "questionnaire/care-guideline display. It never talks to the database directly.",
           bold_prefix="Left: ")
    bullet(doc, "Django exposes /api/* REST endpoints. Views are thin; business logic lives in "
                "services. The Claude Vision service plus HMAC token gate sits between the API "
                "and Anthropic.", bold_prefix="Center: ")
    bullet(doc, "Anthropic Claude is only reachable from the backend \u2014 the app never holds the "
                "API key. PostgreSQL (Supabase) is the sole persistence layer; Supabase Storage "
                "holds image blobs.", bold_prefix="Right and below: ")
    body(doc, "Two invariants define this architecture: (1) the classifier on the phone is the "
              "only source of the primary prediction, and (2) Django performs zero classifier "
              "inference \u2014 there are no TensorFlow dependencies in backend/requirements.txt.")

    h2(doc, "2.3 Component Diagram")
    figure(doc, ctx["diagrams"]["diagram_components"],
           "Component diagram \u2014 mobile modules, Django apps, and external services.",
           number=ctx["next_fig"]())
    body(doc, "Each Django app is a bounded module: users/owners for identity, pets for the "
              "patient registry, ai_screenings for the AI workflow (views_owner, services, "
              "claude_service, claude_token, image_service, comparison), appointments for "
              "scheduling, consultations/prescriptions/vaccinations for immutable medical "
              "records, plus notifications, audit_log, reports, and payments. On mobile, "
              "features/* modules bundle components, hooks, schemas, screens, and types per "
              "domain, while ai/* holds everything model-related (inference, preprocessing, "
              "custom layers, decision tree).")

    h2(doc, "2.4 Data-Flow Diagram")
    figure(doc, ctx["diagrams"]["diagram_dataflow"],
           "Data flow for a single-photo screening, from capture to persistence.",
           number=ctx["next_fig"]())
    body(doc, "The flow is strictly ordered: capture \u2192 downsample \u2192 Claude gate \u2192 "
              "classify \u2192 display \u2192 save \u2192 persist. Two branches are side channels that "
              "cannot touch the prediction: the questionnaire (supplementary answers) and the "
              "care-guideline lookup (pure function of the predicted class). The gate decision "
              "is the only hard checkpoint \u2014 a non-eligible image never reaches the "
              "classifier.")

    h2(doc, "2.5 Mobile-to-Backend Communication")
    body(doc, "All mobile traffic goes through a single axios instance "
              "(mobile/src/services/http.ts):")
    numbered(doc, "baseURL comes from the EXPO_PUBLIC_API_URL environment variable "
                  "(fallback http://localhost:8000/api).")
    numbered(doc, "A request interceptor attaches Authorization: Bearer <access token> to every "
                  "request.")
    numbered(doc, "A response interceptor catches 401s, queues concurrent requests, calls "
                  "POST /api/auth/refresh/, saves the rotated token pair, and replays the "
                  "original requests; if refresh fails, tokens are cleared and the user is "
                  "logged out.")
    numbered(doc, "Feature services (screening.ts, pet.ts, appointment.ts \u2026) wrap endpoints "
                  "and are consumed by TanStack Query hooks, which manage caching and "
                  "invalidation (for example, useCreateScreening invalidates the "
                  "['screenings'] key so history refreshes after saving).")
    body(doc, "Payload formats: screening creation and vision analysis are multipart/form-data "
              "(image file + fields); everything else is JSON. The vision-analysis call has a "
              "45-second timeout because it includes a network round trip to Anthropic.")

    h2(doc, "2.6 How Django Handles a Request")
    numbered(doc, "URL routing: config/urls.py mounts every app under /api/ "
                  "(ai_screenings/urls.py \u2192 owner/screenings/ etc.).")
    numbered(doc, "Authentication: CustomJWTAuthentication resolves the user from the Bearer "
                  "token, rejecting revoked, soft-deleted, or token_version-mismatched tokens.")
    numbered(doc, "Permissions: role classes (IsOwner, IsVeterinarian, IsClinicAdmin, "
                  "IsSuperAdmin, IsReceptionist) gate the view; default is IsAuthenticated.")
    numbered(doc, "Throttling: scoped rates \u2014 login 30/min, vision-analysis 10/hour, "
                  "screening-create 30/hour (env-overridable).")
    numbered(doc, "Serializer validation: CreateScreeningSerializer enforces prediction, "
                  "confidence 0\u2013100, model_version, and symptom_answers shape (\u226412 rows, "
                  "exactly {question, answer}, \u2264300 chars each).")
    numbered(doc, "Service layer: ScreeningService.create_screening re-checks the Claude gate, "
                  "resolves the Disease row, writes the screening + image + audit log.")
    numbered(doc, "Response: DRF serializes through ScreeningSerializer (nested image, claude, "
                  "cross_analysis blocks and is_booked annotation).")

    h2(doc, "2.7 How Data Is Stored in PostgreSQL")
    bullet(doc, "22 tables with uppercase names and prefixed columns (usr_, own_, pet_, apt_, "
                "ais_ \u2026); every primary key is a UUID v4 generated by Django.")
    bullet(doc, "Screening rows (AI_SCREENING) hold prediction metadata; the image lives in a "
                "1:1 AI_SCREENING_IMAGE row with the storage path and SHA-256; the blob itself "
                "is in Supabase Storage (local filesystem fallback for development).")
    bullet(doc, "Ownership is enforced in queries, not just UI: owner endpoints filter by the "
                "requesting user\u2019s OwnerProfile, so a foreign pet_id returns 404.")
    bullet(doc, "Medical records use PROTECT foreign keys (Consultation, Prescription, "
                "VaccinationRecord) so historical data cannot cascade-deleted.")
    bullet(doc, "symptom_answers is a JSONField on the screening \u2014 stored, displayed, but "
                "never read by any AI logic.")

    h2(doc, "2.8 How AI Inference Is Performed")
    body(doc, "Inference is 100% on-device (see Chapter 4 for full detail). The short version: "
              "the model is bundled as model.json + weights.bin (17,670,816 bytes), loaded with "
              "tf.loadLayersModel after an expo-asset fetch, warmed up with a [1,224,224,3] "
              "zero tensor, and executed through a combined model that also exposes the "
              "global-average-pooling features for out-of-distribution checks. The Claude Vision "
              "call happens first and only gates; it does not contribute to the scored "
              "prediction.")

    h2(doc, "2.9 Authentication and Authorization")
    figure(doc, ctx["diagrams"]["diagram_auth"],
           "Authentication flow \u2014 token issuance, storage, request handling, and authorization layers.",
           number=ctx["next_fig"]())
    body(doc, "Access tokens last 30 minutes; refresh tokens last 7 days and rotate on use "
              "(ROTATE_REFRESH_TOKENS=True). Logout blacklists the JTI, while usr_token_version "
              "lets the backend revoke every token a user holds at once "
              "(POST /api/auth/sessions/revoke-all/). A custom middleware "
              "(core.middleware.MustChangePasswordMiddleware) enforces the clinic-admin "
              "first-login password change. Authorization is two-layered: role permission "
              "classes control endpoint access, and owner/clinic scoping inside querysets "
              "controls data access.")

    h2(doc, "2.10 How the Major Components Interact \u2014 Summary")
    table(doc,
          ["Interaction", "Protocol", "Invariant"],
          [
              ["Mobile \u2192 Django", "HTTPS JSON/multipart, Bearer JWT", "All data access flows through the API; no direct DB access"],
              ["Django \u2192 Claude", "Anthropic Messages API, forced tool use, temperature 0", "API key stays server-side; structured tool output only"],
              ["Mobile \u2192 Model", "TensorFlow.js in-process call", "Classifier runs only on-device; never in Django"],
              ["Django \u2192 PostgreSQL", "Django ORM (psycopg2)", "UUID PKs, owner/clinic scoping, PROTECT on medical records"],
              ["Django \u2192 Storage", "Supabase Storage / local fallback", "Images addressed by SHA-256-bound rows"],
              ["Web \u2192 Django", "Same REST API, different roles", "Role classes restrict staff endpoints"],
          ],
          widths=[1.5, 2.4, 3.1],
          caption="Table 2.2 \u2014 Component interactions and their invariants")
    source_note(doc, "backend/config/urls.py, settings.py, core/authentication.py, "
                     "core/permissions.py, mobile/src/services/http.ts, "
                     "docs/architecture/AI_MODULE.md.")


# ==================================================================== CHAPTER 3

def chapter3(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 3 \u2014 Complete User Journeys and Application Flows")
    body(doc, "Every flow below was traced through the actual source code. File paths and line "
              "references point to the current branch (feat/care-guidelines). Where a documented "
              "flow differs from the implementation, the difference is called out explicitly.",
         italic=True)

    # ---------------------------------------------------------------- 3.1 auth
    h2(doc, "3.1 Authentication")
    h3(doc, "Registration")
    numbered(doc, "User opens app/(auth)/register.tsx and submits email + password "
                  "(React Hook Form + Zod schema validation client-side).")
    numbered(doc, "POST /api/auth/register/ hits RegisterView (backend/users/views.py); the "
                  "serializer hashes the password (never storing plaintext) and creates the "
                  "User plus role profile (OwnerProfile for owners).")
    numbered(doc, "On success the client stores the returned access/refresh token pair in "
                  "expo-secure-store (native) or localStorage (web) under xpawsure_access_token "
                  "and xpawsure_refresh_token, and the user object under xpawsure_user.")
    numbered(doc, "New users flagged usr_must_change_password (staff accounts provisioned by "
                  "admins) are routed to change-password before other screens.")
    h3(doc, "Login")
    numbered(doc, "POST /api/auth/login/ validates credentials; SimpleJWT issues a 30-minute "
                  "access token and 7-day refresh token.")
    numbered(doc, "Rate limiting: 30 login attempts per minute per scope.")
    numbered(doc, "AuthContext.saveSession persists tokens; the root layout "
                  "app/_layout.tsx routes by role: VETERINARIAN \u2192 (vet) group, others \u2192 "
                  "(owner), unauthenticated \u2192 (auth).")
    h3(doc, "Session management and token handling")
    bullet(doc, "Every API call carries the access token via the axios request interceptor.")
    bullet(doc, "On 401, the response interceptor refreshes once (with request queueing to "
                "avoid refresh stampedes), stores rotated tokens, and replays requests.")
    bullet(doc, "Refresh rotation invalidates old refresh tokens server-side.")
    bullet(doc, "CustomJWTAuthentication additionally verifies usr_token_version, enabling "
                "instant global logout (sessions/revoke-all).")
    h3(doc, "Logout")
    body(doc, "AuthContext.signOut clears the TanStack Query cache and removes all three stored "
              "keys; POST /api/auth/logout/ blacklists the presented JTI via the "
              "token_blacklist app.")
    h3(doc, "Access restrictions")
    bullet(doc, "Route-level: (owner)/_layout.tsx redirects unauthenticated users to login and "
                "veterinarians to the vet group.")
    bullet(doc, "Endpoint-level: permission classes per role; owner data endpoints return 404 "
                "for resources belonging to another owner (verified by tests "
                "test_answers_never_influence_ai_fields and cross-owner pet tests).")

    # ---------------------------------------------------------------- 3.2 pets
    h2(doc, "3.2 Pet Management")
    h3(doc, "Adding a pet")
    numbered(doc, "My Pets tab \u2192 pets/new.tsx (feature screen NewPetScreen) \u2014 fields: name, "
                  "species, breed (from GET /api/breeds/), sex, birth date, weight, color.")
    numbered(doc, "POST /api/pets/ creates the Pet row with own_id = requesting owner\u2019s "
                  "OwnerProfile, generating a unique microchip and QR code fields.")
    numbered(doc, "Validation: Zod schema client-side, serializer rules server-side; duplicate "
                  "microchip rejected.")
    h3(doc, "Updating pet information")
    body(doc, "PUT /api/pets/{pet_id}/ updates editable fields through EditPetScreen. Soft "
              "delete (DELETE) sets pet_deleted_at and pet_is_active=False rather than removing "
              "history, preserving medical-record integrity.")
    h3(doc, "Retrieving pet information")
    body(doc, "GET /api/pets/ returns the owner\u2019s active pets for the list; "
              "GET /api/pets/{pet_id}/ returns the detail profile with image URL. Clinic-side "
              "reads use separate endpoints (/api/clinic/patients/) filtered by clinic staff.")
    h3(doc, "Pet ownership and association")
    bullet(doc, "Pet.own_id is a ForeignKey to OwnerProfile (related_name='pets') \u2014 a pet "
                "belongs to exactly one owner.")
    bullet(doc, "Screenings and appointments reference pet_id, so all downstream data attaches "
                "to the pet and, through it, the owner.")
    bullet(doc, "Enforcement: owner endpoints resolve own_id from the authenticated user, never "
                "from client input; querying another owner\u2019s pet_id yields 404, not 403 "
                "(resource existence is not leaked).")

    # ---------------------------------------------------------------- 3.3 screening
    h2(doc, "3.3 AI Screening \u2014 The Complete Single-Photo Process")
    callout(doc, "The agreed screening contract",
            "One photo per screening. The Claude gate runs first. Only the on-device classifier "
            "produces the primary prediction. Questionnaire answers are supplementary. Care "
            "Guidelines are chosen solely by the classifier\u2019s top class. Cross-analysis and "
            "Independent Image Review are not shown in the user interface.",
            kind="key")

    h3(doc, "Step 1 \u2014 User opens the screening feature")
    label_para(doc, "Source: ", "mobile/app/(owner)/pets/screening/index.tsx")
    body(doc, "The owner selects a pet (pet selector on the capture screen; if no pets exist, "
              "an empty-state card with a \u201CAdd a pet\u201D call-to-action is shown instead). "
              "The screen initializes the AI model through useAIScreening (ensureModel loads and "
              "warms the model while a \u201CPreparing AI model\u201D indicator shows).")
    h3(doc, "Step 2 \u2014 User captures or selects exactly one image")
    label_para(doc, "Source: ", "capture handler in screening/index.tsx; "
                                "backend _single_uploaded_image in ai_screenings/views_owner.py (L40)")
    body(doc, "The UI accepts a single photo from camera or gallery (\u201C1 photo selected\u201D). "
              "The backend independently enforces this: _single_uploaded_image rejects requests "
              "with zero or multiple files under the image field.")
    h3(doc, "Step 3 \u2014 Image quality validation (client preparation)")
    label_para(doc, "Source: ", "mobile/ai/services/imagePreprocess.ts")
    code_block(doc,
               "export const INFERENCE_IMAGE_MAX_SIZE = 512;\n"
               "// prepareImageForInference:\n"
               "//   resize longest edge to <= 512 px\n"
               "//   re-encode JPEG quality 0.8\n"
               "//   same URI is used for the Claude upload AND local inference",
               caption="imagePreprocess.ts \u2014 upload/inference preparation (conceptual excerpt)")
    body(doc, "Server-side, image_service.read_screening_image re-validates: 5 MB size cap, "
              "MIME allowlist (image/jpeg, png, webp), real Pillow decode, format-vs-declared "
              "MIME check, 40-megapixel pixel cap, and computes the SHA-256 digest used for "
              "token binding.")
    h3(doc, "Step 4 \u2014 Claude Vision image suitability validation")
    label_para(doc, "Source: ", "POST /api/owner/screenings/vision-analysis/ \u2192 "
                                "OwnerVisionAnalysisView (views_owner.py L262) \u2192 "
                                "ClaudeVisionService.analyze (claude_service.py L454)")
    body(doc, "The downsampled image is sent to the backend, which calls Anthropic with a "
              "system prompt that forbids diagnosis and a forced tool call "
              "(record_skin_findings). Claude returns a structured object: image_suitability "
              "(SUITABLE, POOR_QUALITY, NOT_DOG_SKIN, NO_VISIBLE_LESIONS, WOUND_OR_INJURY, "
              "UNCERTAIN), screening_eligibility, visible features, image quality observations, "
              "comparison label, rationale, and vet recommendation. Response validation "
              "(_normalize_result L319) enforces consistency: any non-SUITABLE status forces "
              "NOT_ELIGIBLE.")
    h3(doc, "Step 5 \u2014 Screening eligibility validation (the gate)")
    label_para(doc, "Source: ", "mobile/features/screening/comparison.ts "
                                "\u2014 isClaudeValidationApproved (L3-11); capture screen L199")
    code_block(doc,
               "export function isClaudeValidationApproved(r: ClaudeVisionResponse): boolean {\n"
               "  return r.status === 'OK'\n"
               "    && r.image_suitability === 'SUITABLE'\n"
               "    && r.screening_eligibility === 'ELIGIBLE';\n"
               "}",
               caption="comparison.ts \u2014 the client-side gate (this is the file the docs "
                       "sometimes call claudeValidation.ts \u2014 see Discrepancy Register item 2)")
    bullet(doc, "Approved \u2192 backend issues an HMAC-signed token (issue_claude_token) binding "
                "user_id, image SHA-256, status, model, result, latency, and token counts; "
                "1-hour expiry (SCREENING_CLAUDE_TOKEN_MAX_AGE). The app proceeds to inference.")
    bullet(doc, "Rejected \u2192 the classifier is skipped entirely; the app routes to the result "
                "screen with state INVALID_IMAGE and classifierSkipped=true, showing the "
                "owner-facing message and findings without any prediction.")
    h3(doc, "Step 6 \u2014 Claude\u2019s constrained comparison (when eligible)")
    body(doc, "For eligible images Claude selects one comparison_label from the fixed "
              "vocabulary (ALLERGIC_DERMATITIS, BACTERIAL, FUNGAL, HOTSPOT, MANGE, OTHER, "
              "UNCLEAR) as the closest visible pattern \u2014 explicitly not a diagnosis, with no "
              "confidence percentages allowed. This label and its rationale are stored in the "
              "screening\u2019s claude block for provenance; the comparison is never averaged or "
              "fused with the classifier output.")
    h3(doc, "Step 7 \u2014 On-device classifier execution")
    label_para(doc, "Source: ", "mobile/ai/services/tensorflow.service.ts \u2014 runScreening "
                                "(L213-258), runInference (L169-211)")
    numbered(doc, "Pre-checks: mean brightness must be in [15, 240] and variance \u2265 30, "
                  "otherwise INVALID_IMAGE (no inference performed).")
    numbered(doc, "decodeJpeg \u2192 tf.image.resizeBilinear to 224\u00d7224 \u2192 expandDims to "
                  "[1,224,224,3] Float32.")
    numbered(doc, "model.predict executes through the rn-webgl backend (CPU fallback), using "
                  "the combined classifier + GAP-feature model.")
    numbered(doc, "Cosine similarity between GAP features and training_reference.json\u2019s mean "
                  "vector classifies image legitimacy: \u22650.30 high confidence, \u22650.10 low but "
                  "acceptable, below 0.10 \u2192 NOT_SKIN_IMAGE; borderline cases \u2192 UNCERTAIN.")
    h3(doc, "Step 8 \u2014 Result generation")
    body(doc, "The 5-element softmax vector becomes Prediction[] entries with confidence = "
              "round(p \u00d7 10000) / 100, sorted descending. The top entry is the primary "
              "prediction; the ScreeningResult carries state (DISEASE_DETECTED, UNCERTAIN, "
              "NOT_SKIN_IMAGE, INVALID_IMAGE), inference time, and model version 2.0.0.")
    h3(doc, "Steps 9\u201311 \u2014 Navigation and display")
    body(doc, "The capture screen routes to adjust (questionnaire) when state is "
              "DISEASE_DETECTED with predictions, otherwise straight to result. The result "
              "screen (pets/screening/result.tsx) displays:")
    bullet(doc, "Primary prediction and model score, plus the full sorted list (Top-3 visible).")
    bullet(doc, "CareGuidelinesCard \u2014 looked up by getCareGuideline(primaryClass) (L428).")
    bullet(doc, "SymptomSummaryCard \u2014 questionnaire answers if provided, labeled as "
                "owner-reported.")
    bullet(doc, "For blocked images: the Claude suitability findings and owner-facing message "
                "instead of any prediction.")
    h3(doc, "Step 12 \u2014 Saving the screening")
    label_para(doc, "Source: ", "mobile/features/screening/savePayload.ts "
                                "\u2014 buildScreeningSavePayload (L23-40)")
    code_block(doc,
               "export function buildScreeningSavePayload(input) {\n"
               "  return {\n"
               "    pet_id, source: 'DEVICE',\n"
               "    prediction: top.disease,          // classifier only\n"
               "    confidence: Math.round(top.confidence),\n"
               "    model_version, inference_time_ms, device,\n"
               "    image_uri, claude_token,           // gate proof\n"
               "    symptom_answers,                  // optional, display-only\n"
               "  };\n"
               "}",
               caption="savePayload.ts \u2014 the contract comment in-file states prediction and "
                       "confidence come exclusively from the classifier")
    body(doc, "POST /api/owner/screenings/ (multipart) is processed by "
              "OwnerScreeningListCreateView.post (L122-248): requires a valid prediction and "
              "model_version; verifies the Claude token against the requesting user and the "
              "uploaded image\u2019s SHA-256; rejects unless status OK + SUITABLE + ELIGIBLE "
              "(double-checked again inside ScreeningService.create_screening L75-89); stores "
              "the image; writes an audit entry; returns 201. Storage failure maps to 502.")
    h3(doc, "Step 13 \u2014 Retrieving the saved record")
    body(doc, "The create success invalidates the ['screenings'] query key; history and details "
              "screens refetch through GET /api/owner/screenings/ (owner-scoped, paginated, "
              "optional pet_id filter that 404s on foreign pets).")

    figure(doc, ctx["diagrams"]["diagram_sequence"],
           "End-to-end AI screening sequence \u2014 owner, mobile app, Django, Claude, and PostgreSQL.",
           number=ctx["next_fig"]())

    h3(doc, "Error handling along the flow")
    table(doc,
          ["Failure", "Where handled", "User experience"],
          [
              ["Model not loaded", "useAIScreening / capture screen banner", "\u201CModel failed to load\u201D banner; classification blocked"],
              ["Claude timeout/provider error", "claude_service error mapping (408/504\u2192TIMEOUT, 529\u2192RATE_LIMITED, 429\u2192QUOTA)", "Owner-readable message; screening not created"],
              ["Claude not configured (missing key)", "_provider_error_status \u2192 NOT_CONFIGURED", "Message that analysis is unavailable"],
              ["Gate rejected", "capture screen routes to result", "INVALID_IMAGE state, classifierSkipped=true, no prediction shown"],
              ["Classifier failed after gate", "runScreening catch", "deviceFailed=true; Claude findings retained, save allowed without prediction state"],
              ["Brightness/variance fail", "pre-inference gates", "INVALID_IMAGE without wasting inference"],
              ["Save failure", "useCreateScreening error", "\u201CCouldn\u2019t save the screening\u2026\u201D row on result screen, retry available"],
              ["Token/image mismatch on backend", "views_owner.py L190-217", "400 rejection \u2014 token must match user and SHA-256"],
          ],
          widths=[1.7, 2.6, 2.7],
          font_size=9,
          caption="Table 3.1 \u2014 Screening error paths")

    # ---------------------------------------------------------------- 3.4 questionnaire
    h2(doc, "3.4 Questionnaire (\u201CQuick Skin Check\u201D)")
    label_para(doc, "Sources: ", "mobile/ai/decisionTree/{knowledge, bayesian, adaptive, "
                                 "engine, summary}.ts; app/(owner)/pets/screening/adjust.tsx")
    h3(doc, "How questions are selected")
    body(doc, "knowledge.ts defines 12 questions (ear_reflex, circular, spread, symmetric, "
              "hot_touch, pustules, scaly, oozing, thickened, allergy_trigger, location, "
              "onset). Each option carries Bayesian vote weights over the five classes; "
              "location is multi-select. The engine starts from uniform class priors and "
              "updates a posterior after each answer.")
    h3(doc, "Adaptive question ordering")
    body(doc, "adaptive.selectNextQuestion (L132-161) chooses the unanswered question that "
              "maximizes discrimination between the current leader and runner-up class "
              "(questionDiscrimination L115-130) \u2014 i.e., it asks the question most able to "
              "separate the two currently most-confused conditions. Adaptive ordering is active "
              "when the refinement method is 'bayesian-provisional-v1'.")
    h3(doc, "Early stopping")
    body(doc, "evaluateStopping (L178-255) implements criteria of leading posterior \u2265 0.85, "
              "top-2 margin \u2265 0.30, \u2265 2 informative groups, and \u2265 2 stable informative "
              "updates \u2014 but adaptive.config.ts sets EARLY_STOPPING_ENABLED = false, so in "
              "practice the questionnaire runs until all questions are answered "
              "(reason 'all-questions-answered'). This is Discrepancy Register item 8: docs "
              "describe early stopping as a feature; the switch is currently off.")
    callout(doc, "Critical invariant \u2014 questionnaire cannot change the AI result",
            "resultNavigationParams.ts forwards the classifier predictions byte-for-byte and "
            "passes answers only as a separate answers JSON with stopping metadata. Backend "
            "tests (test_answers_never_influence_ai_fields) assert that saving different "
            "symptom_answers never modifies prediction, confidence, or model fields. The care-"
            "guideline lookup receives only the primary predicted class. Answers are stored as "
            "display-only rows (max 12, 300 chars each) on ais_symptom_answers.",
            kind="key")
    h3(doc, "Answer persistence and symptom summary")
    body(doc, "Answers ride along in the save payload as symptom_answers. The result and "
              "details screens render them through SymptomSummaryCard as owner-reported context "
              "\u2014 visually distinct from the model output.")

    # ---------------------------------------------------------------- 3.5 care guidelines
    h2(doc, "3.5 Care Guidelines")
    label_para(doc, "Source: ", "mobile/features/screening/data/careGuidelines.ts; "
                                "components/CareGuidelinesCard.tsx")
    bullet(doc, "Stored as a static TypeScript module in the app bundle \u2014 no network fetch, "
                "no database table.", bold_prefix="Where stored: ")
    bullet(doc, "getCareGuideline(prediction) is a pure Record<DiseaseType, CareGuideline> "
                "lookup for the five classes; unknown/missing classes return null and the card "
                "is simply not rendered.", bold_prefix="Mapping: ")
    bullet(doc, "Each entry has title, overview, precautions, avoid, consultVet, and "
                "warningSigns fields; a global disclaimer and consult message are shared.",
           bold_prefix="Content: ")
    bullet(doc, "Selection depends ONLY on the primary raw AI predicted class \u2014 the file\u2019s "
                "own header states questionnaire answers cannot reach this function.",
           bold_prefix="Isolation: ")
    callout(doc, "Be explicit with the panel about this limitation",
            "Care Guidelines currently display mock educational content. The file header reads "
            "\u201CSAMPLE CONTENT \u2014 PENDING VETERINARY REVIEW\u201D and the rules forbid "
            "medication, dosage, or treatment-plan language. Presented as: structure is "
            "implemented and tested; content awaits veterinary sign-off.",
            kind="warn")
    body(doc, "The card appears on the result screen (result.tsx L428) and on the screening "
              "details screen (ScreeningDetailsScreen L17), so history views re-derive "
              "guidelines from the stored prediction identically.")

    # ---------------------------------------------------------------- 3.6 history
    h2(doc, "3.6 Screening History")
    numbered(doc, "Retrieval: useAllScreenings (queryKey ['screenings','all']) or "
                  "useScreenings(petId) call GET /api/owner/screenings/ with page_size=100; "
                  "the backend scopes rows to the authenticated owner and supports pet_id "
                  "filtering (foreign pet \u2192 404).")
    numbered(doc, "Display: ScreeningHistoryScreen shows loading spinner, an empty state with "
                  "\u201CStart a skin screening\u201D button, or cards with date, pet, predicted "
                  "class, and confidence.")
    numbered(doc, "Details: the [id] route opens ScreeningDetailsScreen, which reads the "
                  "fetched list and finds the record client-side by id (there is no detail "
                  "endpoint \u2014 API_SPEC documents it as spec-only; Discrepancy Register "
                  "item 4).")
    numbered(doc, "Old records: predictions display with their stored model_version; care "
                  "guidelines re-derive from the stored class, so historical entries render the "
                  "same way as new ones. is_booked is annotated server-side so booked "
                  "screenings are marked.")
    numbered(doc, "Optional symptom answers render only when present; screens handle rows "
                  "without answers gracefully.")
    numbered(doc, "Duplicate prevention: saving is a single explicit user action per result "
                  "visit; the create endpoint is not idempotent by design, but the UI prevents "
                  "double-submits via in-progress button states (save-in-progress disabled "
                  "button) and query invalidation refreshes the list once.")

    # ---------------------------------------------------------------- 3.7 booking
    h2(doc, "3.7 Veterinary Appointment Booking")
    label_para(doc, "Sources: ", "app/(owner)/appointments/{index,book,[id]}.tsx; "
                                 "backend/appointments/{views_owner, services}.py "
                                 "(test_owner_booking.py covers the flow)")
    numbered(doc, "Start: Appointments tab \u2192 book.tsx. Discovery in order: "
                  "GET /api/owner/clinics/ \u2192 GET /api/owner/vets/ \u2192 "
                  "GET /api/owner/slots/ (available VetSlot rows).")
    numbered(doc, "Pet selection: the booking form requires a pet (from the owner\u2019s pets).")
    numbered(doc, "Screening association: a screening may be linked to the booking \u2014 the "
                  "result screen offers \u201CBook\u201D directly after saving, populating "
                  "Appointment.apt_screening (FK added in migration 0004). Business rules: "
                  "owner bookings require a screening (per BUSINESS_RULES \u00A715).")
    numbered(doc, "Submit: POST /api/owner/appointments/ creates the Appointment against a "
                  "specific VetSlot, clinic, and staff member, with apt_created_by = the owner.")
    numbered(doc, "Backend processing (appointments/services.py): validates slot availability "
                  "(unique constraint on stf_id + vsl_date + vsl_start_time), reserves the slot, "
                  "creates the appointment with an initial status, and emits a notification.")
    numbered(doc, "Status lifecycle: 9 statuses including pending/confirmed/completed/"
                  "cancelled with owner cancel (POST /api/owner/appointments/{id}/cancel/) "
                  "and vet-side reschedule/cancel requests carrying reasons.")
    numbered(doc, "Veterinary side: GET /api/veterinarian/appointments/, start-consultation "
                  "action, confirm-follow-up; starting a consultation creates the 1:1 "
                  "Consultation record.")
    callout(doc, "Only documented, existing functionality is described",
            "If a flow step could not be located in code (for example, an owner-visible "
            "cancel-request reason screen), it is omitted rather than assumed. The booking "
            "tests referenced above are the authoritative behavior spec.",
            kind="note")

    # ---------------------------------------------------------------- 3.8 other
    h2(doc, "3.8 Other Functionality")
    h3(doc, "Profile management")
    bullet(doc, "Profile tab: view/edit (PUT /api/auth/profile/, /api/owner/profile/), "
                "change password (POST /api/auth/change-password/ with old-password check).")
    h3(doc, "Notifications")
    bullet(doc, "GET /api/notifications/, unread-count, PATCH mark-read and read-all; the "
                "owner tab layout includes a hidden notifications route; Notification model "
                "supports 12 message types referencing tables by name/id.")
    h3(doc, "Veterinary dashboard (mobile)")
    bullet(doc, "(vet) group: dashboard with stats, appointments list with start/reschedule/"
                "cancel actions, consultation detail with SOAP + diagnosis form, schedule view.")
    h3(doc, "Admin functionality (web)")
    bullet(doc, "Clinic Admin: staff management (create, activate/deactivate, bulk upload), "
                "clinic profile/settings/operating hours, screening statistics "
                "(GET /api/screenings/stats/), reports.")
    bullet(doc, "Super Admin: clinic CRUD and status changes (onboarding is manual per "
                "business rules).")
    bullet(doc, "Receptionist: walk-in pet/owner registration (/api/receptionist/pets/), "
                "history viewing; explicitly forbidden from creating prescriptions.")
    h3(doc, "Scan Again")
    body(doc, "From the result or history screens the owner can start a new screening "
              "(navigating back to the capture flow with the model already warm). The same "
              "gate-first, single-photo rules apply to every scan.")
    h3(doc, "Empty and error states (verified)")
    bullet(doc, "No pets \u2192 empty card with add-pet CTA on the capture screen.")
    bullet(doc, "No screenings \u2192 empty state with \u201CStart a skin screening\u201D.")
    bullet(doc, "Model loading \u2192 \u201CPreparing AI model\u2026\u201D with phase hints in a busy overlay.")
    bullet(doc, "Questionnaire opened without a result \u2192 \u201CNo screening result\u201D.")
    bullet(doc, "Save error \u2192 inline error row with retry.")
    source_note(doc, "All Chapter 3 flows verified against mobile/app/, mobile/features/, "
                     "mobile/ai/, backend/ai_screenings/, backend/appointments/, "
                     "backend/users/ and their tests.")

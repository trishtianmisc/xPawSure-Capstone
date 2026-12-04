"""Chapter 9 (Panel Q&A, 80+) and Chapter 10 (Code Walkthrough)."""

from helpers import (h1, h2, h3, h4, body, bullet, numbered, label_para, table,
                     callout, code_block, source_note, figure, page_break, panel_q)


def build(doc, ctx):
    chapter9(doc, ctx)
    chapter10(doc, ctx)


# ==================================================================== CHAPTER 9

def chapter9(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 9 \u2014 Panel Defense Questions and Answers")
    body(doc, "Ninety-eight likely panel questions in 17 categories. Each has a short answer "
              "to memorize, a detailed technical answer, and \u2014 where useful \u2014 a probable "
              "follow-up with its answer. All answers are grounded in the actual "
              "implementation; where the code cannot answer something, the response says so.",
         italic=True)
    n = [0]

    def q(question, short, detail, followup=None, fa=None):
        n[0] += 1
        panel_q(doc, n[0], question, short, detail, followup, fa)

    # -------------------------------------------------- 1. general
    h2(doc, "9.1 General Project Questions")
    q("What is XPawSure?",
      "An AI-assisted veterinary management system: mobile app for owners/vets, web dashboard "
      "for clinics, with on-device AI screening of five canine skin conditions from one photo.",
      "Two clients (React Native/Expo mobile, React web) over a Django REST Framework API with "
      "PostgreSQL on Supabase. Features: pets, appointments, consultations, prescriptions, "
      "vaccinations, payments, notifications \u2014 and a screening pipeline where a Claude Vision "
      "gate validates the photo, a TensorFlow.js EfficientNetB0 classifier predicts one of five "
      "classes on-device, and the owner can book a vet straight from the result.",
      "Is it a diagnosis tool?",
      "No. It is a preliminary screening aid. Every layer \u2014 prompts, validation, UI wording \u2014 "
      "forbids diagnosis and medication advice; the output recommends veterinary evaluation.")
    q("Who are the users?",
      "Five roles: pet owner, veterinarian, receptionist, clinic admin, super admin \u2014 each "
      "with distinct permissions.",
      "Owners use mobile for pets/screening/booking/records; vets use the mobile vet group for "
      "schedule and consultations (SOAP, diagnosis, prescriptions, vaccinations); receptionists "
      "register walk-ins on web; clinic admins manage staff/settings/reports; super admin alone "
      "has cross-clinic access and performs manual clinic onboarding.",
      "Which role has the most privileges?",
      "Super admin for cross-clinic scope; but within clinical data, the veterinarian is the "
      "only role that can author diagnoses and prescriptions \u2014 receptionists explicitly cannot "
      "create prescriptions.")
    q("What was your main contribution / what does the system actually do end-to-end?",
      "Owner registers pets, screens a skin photo, books an appointment from the result, and "
      "the clinic completes the consultation loop with records the owner keeps.",
      "The full loop: register \u2192 add pet \u2192 capture photo \u2192 Claude gate \u2192 on-device prediction "
      "with Top-3 and care guidelines \u2192 optional symptom questionnaire \u2192 save screening \u2192 book "
      "appointment linked to the screening \u2192 vet consults and records diagnosis \u2192 system "
      "compares diagnosis with AI prediction for future model improvement.")
    q("Is the system deployed? What is the deployment architecture?",
      "Web frontend is a static build (GitHub Pages-style hosting), backend is a Django WSGI "
      "service with PostgreSQL (Supabase) and Supabase Storage; mobile ships as an installed "
      "app with the model bundled.",
      "Backend production settings enable WhiteNoise static serving, gunicorn WSGI, fail-fast "
      "guards for secrets/hosts/DB, and CORS configuration for the web origin. The mobile app "
      "bundles model.json/weights.bin so no model server exists anywhere \u2014 only the REST API "
      "and the Anthropic call need network.",
      "Where is the Anthropic API key stored?",
      "Only server-side as an environment variable (ANTHROPIC_API_KEY read via Django settings). "
      "The mobile app never holds it; the app calls Django, Django calls Anthropic.")
    q("What makes this project original?",
      "Two independent AI systems deliberately kept un-fused \u2014 an on-device CNN that owns the "
      "prediction and a cloud VLM that owns image triage \u2014 with strict, tested separation.",
      "Most student projects either call a cloud API for everything or train a model and stop. "
      "XPawSure combines both with architectural discipline: HMAC image-bound tokens gate the "
      "classifier, questionnaire answers structurally cannot alter predictions, and care "
      "guidelines derive only from the primary class \u2014 all enforced by backend tests.",
      "What was the hardest part?",
      "Making the separation guarantees airtight \u2014 the token binding (user + SHA-256), keeping "
      "questionnaire data out of AI fields (test-enforced), and the TF.js conversion pipeline "
      "with exact-size and BatchNorm-variance verification.")

    # -------------------------------------------------- 2. problem
    h2(doc, "9.2 Problem and Objectives")
    q("What problem does XPawSure solve?",
      "Owners cannot judge skin problems at home and clinics lose the at-home context \u2014 so "
      "care is either delayed or uninformed.",
      "The system gives an immediate, private preliminary assessment from a photo, structures "
      "owner-reported symptoms, links the screening directly to booking, and hands the vet a "
      "record embedded in the pet\u2019s full history \u2014 closing the gap between home observation "
      "and clinical consultation.")
    q("Why is AI needed here? Couldn\u2019t the app just book appointments?",
      "The booking/records part alone is a clinic system; the AI screening is what makes it a "
      "capstone \u2014 it changes owner behavior before the visit.",
      "Without screening, owners still arrive uncertain and vets still get anecdotal histories. "
      "The screening gives the owner a reason to open the app early, produces structured data "
      "(prediction, confidence, symptoms), and triages obviously unusable photos before any "
      "clinic time is spent.",
      "Isn\u2019t a booking app enough?",
      "It would solve administration but not the stated problem \u2014 decision support for "
      "concerned owners. Objectives 1 and 2 in the charter are explicitly the management "
      "system plus on-device screening.")
    q("What are your objectives and are they all met?",
      "Six objectives; all implemented, with care-guideline content as the one explicitly "
      "pending item.",
      "Management system \u2713; on-device 5-class CNN \u2713; Claude suitability gate \u2713; preliminary-"
      "not-diagnostic positioning \u2713; role-based access with per-record scoping \u2713; unified owner "
      "records \u2713. Limitation flagged in scope: care guidelines are sample content pending "
      "veterinary review \u2014 structure implemented, clinical sign-off outstanding.")
    q("What is the scope limitation?",
      "Five canine conditions from single images, preliminary output only, capstone-grade "
      "dataset \u2014 not a clinical product.",
      "No multi-photo or breed-specific models, no diagnosis or treatment plans, no external "
      "clinical validation, cross-analysis display intentionally removed from user UI. The "
      "dataset is 920 curated images \u2014 sufficient for a capstone demonstration, explicitly "
      "insufficient for medical claims.")
    q("How is this different from Googling a dog rash?",
      "Structured, pet-specific, five-class comparison with provenance and a booking path \u2014 "
      "not generic articles.",
      "The answer is bound to the owner\u2019s own pet record, validated image-by-image, ranked "
      "with a model score and Top-3 alternatives, followed by care guidance and a one-tap "
      "appointment with the pet\u2019s clinic \u2014 an integrated workflow, not information retrieval.")

    # -------------------------------------------------- 3. architecture
    h2(doc, "9.3 System Architecture")
    q("Describe your system architecture in one sentence.",
      "Three-tier: React/React Native clients \u2192 Django REST API with JWT and a service layer "
      "\u2192 PostgreSQL/Supabase, plus an on-device TF.js classifier and a backend-only Claude "
      "Vision gate.",
      "The mobile app embeds the model; all persistence and both external integrations "
      "(Anthropic, storage) flow through Django. The web app shares the same API with different "
      "role permissions. Nothing touches the database except Django.")
    q("How do the mobile app and backend communicate?",
      "HTTPS REST with multipart or JSON bodies; Bearer JWT on every request; axios "
      "interceptor handles 401 refresh with queueing.",
      "Endpoint families: auth (login/refresh/logout), pets, owner screenings (multipart for "
      "images), appointments, records, notifications. TanStack Query wraps calls for caching "
      "and invalidation \u2014 e.g., saving a screening invalidates ['screenings'] so history "
      "refreshes automatically.")
    q("What happens if the backend is down?",
      "Query hooks surface error states; the classifier itself still runs (it is local), but "
      "the Claude gate blocks new screenings because the gate endpoint is on the server.",
      "The app shows load-failure banners and retries on next focus. Important nuance to "
      "state: inference is offline-capable but screening as a whole is online-first by design "
      "\u2014 the gate is a mandatory server step, so there is no bypass path.")
    q("Why is there a service layer? Why not logic in views?",
      "Enforcement of the thin-views rule: views handle HTTP concerns, services hold business "
      "rules, making rules testable without HTTP.",
      "Example: OwnerScreeningListCreateView validates the request, then "
      "ScreeningService.create_screening re-checks the Claude gate, resolves the Disease row, "
      "runs comparison, writes audit \u2014 all unit-testable. The same pattern appears in "
      "appointments/services.py (1,347 lines of booking logic separate from its views).")
    q("Explain the request lifecycle of saving a screening.",
      "Multipart POST \u2192 auth \u2192 throttle \u2192 serializer validation \u2192 token + SHA-256 check \u2192 "
      "gate enforcement \u2192 service insert + image storage \u2192 201 with serializer.",
      "Order matters: image is re-read and hashed (image_service), the claude_token is "
      "verified against both the requesting user and that hash, and the service double-checks "
      "status OK + SUITABLE + ELIGIBLE before any row is written. Storage failure after DB "
      "insertion triggers cleanup and a 502 \u2014 no orphaned rows.")
    q("How do you handle concurrent users / multiple clinics?",
      "Every row carries clinic or owner foreign keys; queries are scoped per request; "
      "Postgres handles concurrency with unique slot constraints.",
      "Double-booking is prevented by the unique (stf_id, vsl_date, vsl_start_time) "
      "constraint on VET_SLOT \u2014 if two owners race for the same slot, one insert fails at "
      "the database level regardless of application logic.")

    # -------------------------------------------------- 4. mobile
    h2(doc, "9.4 Mobile Development")
    q("Why React Native and Expo instead of native Android?",
      "One TypeScript codebase for both platforms, and Expo supplies the camera, picker, "
      "secure-store, and asset APIs the app needs.",
      "Native would double implementation effort and separate the ML integration from the web "
      "team\u2019s language. Expo Router\u2019s file-based routes gave clean role grouping "
      "((auth)/(owner)/(vet)) and the Expo asset system ships the 16.9 MB model inside the "
      "binary for offline loading.",
      "What about performance?",
      "Sufficient \u2014 the heavy work (CNN inference) runs in the TF.js native-backed runtime, "
      "not the JS bridge; UI work is ordinary list/form rendering.")
    q("How is navigation structured?",
      "Expo Router file-based routes with three groups chosen by auth state and role.",
      "Root _layout decides between (auth), (owner), (vet); owner tabs are Home/Pets/"
      "Appointments/Records/Profile with hidden stack routes for screenings, notifications, "
      "and payments. Screening is a three-step stack: index (capture) \u2192 adjust "
      "(questionnaire) \u2192 result.")
    q("How does the app store credentials securely?",
      "expo-secure-store (OS keychain/keystore) on native; localStorage fallback on web.",
      "Keys: xpawsure_access_token, xpawsure_refresh_token, xpawsure_user. Access tokens are "
      "short-lived (30 min) so exposure risk is bounded; refresh tokens rotate on use.")
    q("Where is the AI model file and how big is it?",
      "mobile/assets/model/ \u2014 model.json (100,357 B) + weights.bin (17,670,816 B) + "
      "training_reference.json + labels.txt.",
      "The loader refuses any weights.bin size other than exactly 17,670,816 bytes, and the "
      "model must be BatchNorm-variance-clean (all moving_variance \u2265 0) \u2014 both verified "
      "offline by verify_mobile_model.py before shipping, because a runtime clamp previously "
      "froze the JS thread.")
    q("What state management do you use?",
      "TanStack Query for server state, React context for auth/theme, local component state "
      "for forms \u2014 deliberately no Redux.",
      "Server data has one source of truth (the API) and Query\u2019s key/invalidation model "
      "matches it (e.g., useCreateScreening invalidates screening keys). AuthContext exposes "
      "login/register/signOut/refreshUser and the root layout routes on its state.")
    q("How do you handle errors in the mobile app?",
      "Typed failure flags plus surface-specific UI: banners, inline rows, empty states, and "
      "busy overlays with phase hints.",
      "Screening-specific flags: classifierSkipped (Claude gate blocked) and deviceFailed "
      "(inference failed post-gate). Both preserve available Claude findings so the user sees "
      "an explanation rather than a blank screen; save failures show an inline retry row.")

    # -------------------------------------------------- 5. backend
    h2(doc, "9.5 Backend")
    q("Why Django and not Node.js for the backend?",
      "DRF gives us serializers, permissions, throttles, and ORM integrity out of the box \u2014 "
      "exactly the guardrails the business rules need.",
      "Five roles, owner/clinic scoping, PROTECT semantics on medical records, and strict "
      "input validation map directly to DRF primitives. The team\u2019s ML side is Python anyway, "
      "keeping one language across backend and training scripts.",
      "Your prompt mentioned Node.js somewhere \u2014 is Node used?",
      "No. The actual backend is Django throughout (verified in backend/config and "
      "requirements.txt). Any doc mentioning Node is stale \u2014 we go by the code.")
    q("What are your API design principles?",
      "RESTful resources under /api/, plural nouns, HTTP verbs for actions, multipart only "
      "for images, UUID path identifiers.",
      "Examples: GET/POST /api/owner/screenings/, POST /api/owner/screenings/vision-analysis/, "
      "GET /api/owner/appointments/{id}/. Status semantics are consistent (400 validation, 403 "
      "role, 404 not-owned-or-missing, 502 storage). Responses use DRF serializers with "
      "nested blocks (image, claude, cross_analysis).")
    q("How do permissions work?",
      "Two layers: role permission classes on endpoints, data scoping inside querysets.",
      "IsOwner/IsVeterinarian/IsClinicAdmin/IsSuperAdmin/IsReceptionist gate route access; "
      "then owner endpoints resolve own_id from the token (not from the request), so even a "
      "correctly-privileged user can only see their own rows \u2014 foreign pets return 404 to "
      "avoid leaking existence.")
    q("How do you validate input?",
      "Client-side Zod schemas mirroring server-side DRF serializer rules \u2014 server is "
      "authoritative.",
      "Example chain for symptom_answers: Zod validates shape in the form; "
      "CreateScreeningSerializer enforces \u226412 rows, exact keys {question, answer}, strings, "
      "\u2264300 chars. Images get MIME allowlist, size cap (5 MB), pixel cap (40 MP), real "
      "decode, and declared-vs-actual format matching.")
    q("How are errors handled and reported?",
      "Consistent status codes, provider-error mapping for Claude, owner-readable message "
      "catalog, and production fail-fast guards.",
      "Claude errors map 401/403 \u2192 NOT_CONFIGURED, 408/504 \u2192 TIMEOUT, 529 \u2192 RATE_LIMITED, "
      "429 \u2192 QUOTA_EXHAUSTED/RATE_LIMITED with a STATUS_MESSAGES table feeding owner-facing "
      "text. Settings raise ImproperlyConfigured in production for weak secrets, wildcard "
      "hosts, sqlite, or missing webhook secrets.")

    # -------------------------------------------------- 6. database
    h2(doc, "9.6 Database")
    q("Describe your database schema.",
      "22 tables in 3NF on PostgreSQL, UUID v4 keys, prefixed uppercase columns, core chain "
      "User \u2192 Owner \u2192 Pet \u2192 Screening/Appointment \u2192 Consultation \u2192 Prescription.",
      "Reference tables (Breed, Disease), operational tables (Appointment, VetSlot, Payment, "
      "Notification, AuditLog), and medical records protected by PROTECT foreign keys. Images "
      "live in a 1:1 AI_SCREENING_IMAGE row with SHA-256; blobs are in Supabase Storage.")
    q("Why UUID primary keys instead of auto-increment integers?",
      "Non-guessable identifiers (safe in public QR URLs) and merge-safe across environments.",
      "A sequential /pets/42 reveals competitor record counts and collides across dev/prod "
      "seeds. Cost is larger indexes \u2014 acceptable at this scale. Public endpoints like "
      "/api/pets/public/{qr_code}/ rely on unguessable identifiers.")
    q("How do you enforce that one owner cannot read another\u2019s data?",
      "Queryset scoping from the authenticated user, plus tests asserting 404 on foreign "
      "resources.",
      "Own_id is derived from the token\u2019s user \u2192 OwnerProfile, never trusted from the "
      "request body. If pet_id belongs to someone else, the filtered queryset is empty and we "
      "return 404 (not 403, so existence isn\u2019t revealed). Screening list tests and pet tests "
      "cover exactly this.")
    q("Why is medical history immutable?",
      "Business rule: PROTECT foreign keys and no delete endpoints on consultations/"
      "prescriptions/vaccinations \u2014 history is a legal-style record.",
      "PROTECT blocks cascade deletion: deleting a consultation would otherwise wipe "
      "prescription history. Corrections are new records (follow-ups), never edits of past "
      "diagnoses. This also keeps the audit log meaningful.")
    q("Show me a relationship in your ERD and explain it.",
      "AI_SCREENING pet_id \u2192 PET (CASCADE): every screening belongs to one pet; deleting a "
      "pet removes its screenings.",
      "Chosen cascade: screenings are meaningless without their pet, unlike consultations "
      "(PROTECT). The 1:1 AI_SCREENING_IMAGE holds the hash/url; DISEASE is PROTECT so a "
      "referenced class row can never vanish. Appointment.apt_screening (N:1) links bookings "
      "to the screening that motivated them.")

    # -------------------------------------------------- 7. ML
    h2(doc, "9.7 Machine Learning")
    q("Why did you choose your model architecture?",
      "EfficientNetB0 with transfer learning \u2014 right-sized for 920 images, ImageNet "
      "features, and mobile inference cost.",
      "Two-stage: frozen backbone with a custom head (GAP + BN + dropout 0.5/0.4/0.3 + dense "
      "256/128 with L2), then fine-tuning the top 35 layers at lr 1e-5 with BatchNorm kept "
      "frozen. Alternatives: MobileNetV2 was tried (4-class era) but B0 won the final "
      "comparison; larger EfficientNets would overfit 641 training images.",
      "Why not train from scratch?",
      "641 images cannot teach a CNN from random init \u2014 it would memorize. ImageNet weights "
      "provide edge/texture features; we only re-learn the task-specific head.")
    q("What is transfer learning and where exactly do you use it?",
      "Reusing ImageNet-pretrained weights; the backbone starts pre-trained and only the head "
      "(then top 35 layers) trains.",
      "Phase 1 trains only our dense head over a frozen EfficientNetB0. Phase 2 unfreezes the "
      "top 35 backbone layers with a tiny learning rate while keeping BatchNorm frozen "
      "(BN running statistics must not be updated from small batches \u2014 it would degrade "
      "inference).")
    q("How did you prevent overfitting?",
      "Five mechanisms: data augmentation, dropout, L2 regularization, early stopping, and "
      "fine-tune-stage lighter augmentation.",
      "Augmentation (flip/rotate/zoom/contrast/brightness/translation/hue/saturation) expands "
      "the effective dataset; dropout 0.5\u21920.4\u21920.3 and L2 1e-4 constrain the head; "
      "EarlyStopping(patience 15/10, restore_best_weights) on val_loss halts before divergence; "
      "SWA averaged weights in phase 1. Evidence: frozen 0.9118 \u2192 fine-tuned 0.9412 best "
      "val_accuracy \u2014 improvement, not gap-widening.")
    q("What is the difference between the training, validation, and test sets?",
      "Train fits weights (641); validation guides early stopping/checkpoints (136); test is "
      "touched once for the final report (143).",
      "The test set never influences gradients or model selection \u2014 ModelCheckpoint monitors "
      "val_accuracy and EarlyStopping monitors val_loss, both validation-only. Test is only "
      "evaluated after training completes.")
    q("How do you know your test set was independent?",
      "Deduplication by MD5 hash before splitting, then a held-out split never used in "
      "training or tuning.",
      "build_clean_dataset.py removes exact-duplicate images first, then splits each class "
      "70/15/15 with seed 42 \u2014 so duplicates cannot straddle the train/test boundary. The "
      "test directory is loaded only by evaluate paths; there is also a documented earlier "
      "\u201Cleaked\u201D dataset that was replaced by this clean pipeline (we show the improvement "
      "honestly: 4-class clean reached 92.31% vs leaked-era runs in the 60\u201370s).",
      "What about near-duplicates (same lesion, different crop)?",
      "MD5 catches exact copies only \u2014 near-duplicate leakage is a real residual risk we "
      "acknowledge as a limitation; perceptual hashing would be the next hardening step.")
    q("Is 93.71% good? What does it actually tell you?",
      "It is the fraction correct on this specific 143-image held-out set for the seed-42 "
      "model \u2014 a useful benchmark, not a guarantee.",
      "Per-class F1 ranges 0.89\u20130.97 with macro 0.931, so performance is fairly balanced; "
      "weakest is Allergic Dermatitis (13 test images). With 143 samples the estimate carries "
      "roughly \u00B12.4 points of 95% confidence uncertainty \u2014 we report it with that humility "
      "rather than as a headline number.")
    q("What does your confusion matrix show?",
      "Strong diagonal across all five classes; residual confusion clusters among visually "
      "similar inflammatory conditions.",
      "Documented per-class recalls 0.89\u20130.97. The error story: allergic dermatitis vs "
      "bacterial/fungal overlap (both diffuse redness), some hotspot/mange confusions. "
      "Caution: the fine-tuned confusion-matrix PNG in the training folder is a known stale "
      "artifact (88.81% from an aborted/earlier run) \u2014 its own AGENTS.md flags it; the "
      "authoritative numbers come from the verification script.",
      "Which class do you miss most?",
      "Allergic dermatitis \u2014 fewest training samples (54), hence highest class weight 3.0 "
      "and lowest F1 (0.89).")

    # -------------------------------------------------- 8. dataset
    h2(doc, "9.8 Dataset")
    q("How was your dataset divided?",
      "70/15/15 per class with seed 42 after MD5 dedup: 641 train, 136 valid, 143 test (920 "
      "total).",
      "build_clean_dataset.py sets random.seed(42), shuffles each class, and splits 0.70/"
      "0.15/0.15 \u2014 stratified by construction. Verified counts match the training log "
      "(\u201CFound 641/136/143 files belonging to 5 classes\u201D) and an independent directory scan.")
    q("Where did the dataset come from?",
      "Assembled from collected canine dermatology image sources in the project, pre-resized "
      "to 224\u00d7224.",
      "Raw sources live in the training project (Datasets224, Datasets224new, allergic "
      "dermatitis folders); preprocess_dataset.py resizes with LANCZOS to 224\u00d7224, converts "
      "RGB, quality 95. Honest statement: images are curated web-sourced photographs, not a "
      "veterinary institution\u2019s clinical archive \u2014 a key generalization limitation.",
      "Do you have licenses/consent for the images?",
      "As a training-only academic dataset of publicly available veterinary imagery, this is "
      "an area to improve \u2014 a production system would require licensed clinical data with "
      "consent. Flag it as future work rather than overclaiming.")
    q("How did you handle class imbalance?",
      "Weighted focal loss \u2014 alpha weights inversely scaled to class frequency (AD 3.0, "
      "Mange 1.0), plus focal loss\u2019s down-weighting of easy examples.",
      "Mange has 239 train images vs AD\u2019s 54 (4.4\u00d7). We deliberately did not oversample AD "
      "\u2014 duplicating 54 images breeds memorization; loss-level weighting generalizes better. "
      "Result: AD recall 0.92 despite the smallest support.")
    q("How many images per class do you have?",
      "Train: AD 54, Bacterial 121, Fungal 134, Hotspot 93, Mange 239 \u2014 totals 641/136/143.",
      "These counts were independently verified by directory scan and match AGENTS.md and the "
      "run log exactly. Note the test supports are small (13 AD, 27 Bacterial, 30 Fungal, 21 "
      "Hotspot, 52 Mange) \u2014 a single AD error moves its recall by ~7.7 points.",
      "Isn\u2019t 920 images too small?",
      "Yes \u2014 for production it absolutely would be. For a capstone with transfer learning it "
      "is workable, which is why we lean on pretrained weights, strong regularization, and "
      "strict preliminary positioning.")
    q("Did you perform data cleaning?",
      "Yes \u2014 MD5-hash deduplication, format normalization, and consistent resizing.",
      "build_clean_dataset.py removes duplicates before splitting (preventing leakage), "
      "preprocess_dataset.py normalizes format/size/colorspace. Additional manual review "
      "excluded unusable sources (e.g., an empty mange folder was rebuilt from better "
      "sources).")
    q("What image formats and sizes are in the dataset?",
      "903 jpg, 11 png, 6 jpeg \u2014 all 224\u00d7224 RGB.",
      "Resizing happens once at preprocessing (LANCZOS, quality 95) so training loads are "
      "cheap and consistent. At inference the app resizes the capture to 224\u00d7224 as well \u2014 "
      "same geometry, same value range.")

    # -------------------------------------------------- 9. preprocessing
    h2(doc, "9.9 Preprocessing")
    q("How are images preprocessed before training?",
      "Resize to 224\u00d7224 (done once at dataset build), augmentation at train time, "
      "normalization inside the model graph.",
      "augment() applies the augmentation stack, clips to [0,255], and does hue/saturation in "
      "[0,1] before scaling back \u2014 so the model consistently sees 0\u2013255 RGB floats; "
      "EfficientNet\u2019s internal rescaling then normalizes (verified: "
      "efficientnet.preprocess_input is a no-op placeholder in Keras 3).")
    q("Is your training preprocessing the same as mobile inference?",
      "Yes \u2014 both feed 0\u2013255 RGB 224\u00d7224 and normalize inside the model graph.",
      "The app only decodes, resizes bilinearly, and expands dims \u2014 no manual pixel scaling. "
      "Normalization lives in the deployed graph as custom Normalization/Rescaling layers "
      "(customLayers.js registered for TF.js deserialization). This kills the classic "
      "train/serve skew failure mode.")
    q("Why does preprocessing consistency matter?",
      "If train and inference scale pixels differently, every prediction is systematically "
      "wrong even with perfect weights.",
      "Concrete example: training on 0\u20131 while serving 0\u2013255 makes activations saturate and "
      "confidence collapse. We verified equality three ways: training code feeding 0\u2013255, "
      "EfficientNet\u2019s internal Rescaling, and the mobile graph\u2019s embedded normalization "
      "layers \u2014 plus the model\u2019s internal normalization layers survive conversion (that is "
      "exactly why customLayers.js exists).")
    q("What augmentation did you use and when?",
      "Train only: horizontal flip, rotation 0.15, zoom 0.1, contrast 0.15, brightness 0.1, "
      "translation 0.05, hue \u00B10.05, saturation 0.7\u20131.3 \u2014 lighter in fine-tuning.",
      "Augmentation is a regularizer; applying it at inference would just add noise. Fine-"
      "tuning uses gentler values (rotation 0.1, zoom 0.05, etc.) because unfrozen pretrained "
      "weights are sensitive to heavy distortion.")

    # -------------------------------------------------- 10. training
    h2(doc, "9.10 Training")
    q("Explain your training process step by step.",
      "Two stages: (1) frozen EfficientNetB0 + custom head, Adam/CosineDecay 1e-3, 100 epochs "
      "max; (2) unfreeze top 35 layers at lr 1e-5 for 80 max epochs \u2014 best checkpoints kept.",
      "Both stages use focal loss \u03b3=2.0 with class weights, batch 16, seed 42, "
      "EarlyStopping on val_loss (patience 15 then 10, restore_best_weights), "
      "ModelCheckpoint on val_accuracy, CSVLogger; SWA averaging ran in phase 1. Logs: phase 1 "
      "best val_acc 0.9118 (80 epochs), phase 2 best 0.9412 (40 epochs).")
    q("What loss function and optimizer did you use and why?",
      "Custom weighted focal loss (\u03b3=2.0) + Adam with CosineDecay (1e-3\u21921e-5); fine-tune "
      "step uses fixed Adam 1e-5.",
      "Cross-entropy treats all errors equally; focal loss down-weights easy examples "
      "(1\u2212p_t)^\u03b3 so hard/rare cases dominate the gradient \u2014 combined with alpha class "
      "weights it addresses imbalance two ways. Cosine decay anneals smoothly avoiding late "
      "oscillation; 1e-5 in fine-tuning is deliberately conservative to preserve pretrained "
      "features.",
      "Why not SGD?",
      "Adam\u2019s adaptive rates converge faster on small datasets with mixed-scale gradients; "
      "SGD+momentum often needs longer schedules than our epoch budget allowed.")
    q("What is an epoch and batch size, and what did you use?",
      "Epoch = one full pass over training data; batch = 16 images per gradient step; we used "
      "100/80 max epochs with early stopping.",
      "641 images / 16 \u2248 40 steps per epoch. Small batches add noise that regularizes (good "
      "for small data) but slow convergence vs large batches \u2014 16 balanced memory and noise. "
      "Early stopping meant actual runs ended at 80 (phase 1) and 40 (phase 2) epochs.")
    q("Why did you fine-tune in two stages?",
      "Random head first on frozen features, then gently adapt the top of the backbone \u2014 "
      "standard, stable transfer-learning practice.",
      "Training everything at 1e-3 immediately would destroy pretrained weights with random "
      "gradients. Stage 1 learns the task head against stable features; stage 2 at 1e-5 lets "
      "high-level features specialize while BN statistics stay frozen.")
    q("How reproducible is your training?",
      "Fully seeded (tf/python/numpy via --seed, default 42) and multi-seed validated "
      "(42, 7, 123 compared).",
      "All scripts accept --seed and set every RNG; run_multi_seed.py orchestrates cross-seed "
      "runs writing JSON results. Reported spread 88.81\u201393.71% shows the result is not a "
      "lucky draw \u2014 though honest framing: selecting the best seed is optimistic, and the "
      "cluster is the real signal.")
    q("What callbacks did you use?",
      "EarlyStopping (val_loss, restore_best), ModelCheckpoint (best val_accuracy), "
      "CSVLogger, and SWA weight averaging in phase 1.",
      "Each serves a role: stopping prevents overfit epochs; checkpointing guarantees the "
      "saved model is the best-val one (not the last); CSV logs produced the accuracy curves; "
      "SWA (start_ratio 0.7) averaged late-epoch weights for smoother minima. Note: the SWA "
      "callback is defined but not attached in the fine-tune script \u2014 an honest detail if "
      "asked about fine-tune callbacks.")

    # -------------------------------------------------- 11. evaluation
    h2(doc, "9.11 Evaluation")
    q("How was 93.71% accuracy calculated?",
      "134 correct out of 143 held-out test images \u2014 (134/143)\u00D7100, computed by "
      "verify_5class_s42.py against the shipped seed-42 model.",
      "The script loads fine_tuned_best_effnet_clean_5class_s42.keras, runs inference over "
      "ProcessedDataset224_Clean_5class/Test, and compares argmax predictions to folder labels. "
      "The training project documents this as independently re-verified on 2026-10-20, and the "
      "per-class report matches 134/143 to the digit. Caveat we state proactively: the seed-42 "
      "console log is truncated mid-run, so the figure lives in the verification record rather "
      "than in a raw training log line.",
      "Can you re-run it now?",
      "Yes \u2014 the script is read-only (writes nothing) and the model + test set are intact; "
      "that is precisely how the figure was re-confirmed.")
    q("Why is accuracy not enough to evaluate your model?",
      "Accuracy hides per-class behavior and error costs; imbalance lets it mislead.",
      "On our test set, always predicting Mange scores 36% \u2014 accuracy alone would be "
      "meaningless in between. We therefore report macro F1 (0.931), per-class "
      "precision/recall/F1, and the confusion matrix. In screening, a false negative (missing "
      "mange) matters more than a false positive \u2014 recall speaks to that directly; accuracy "
      "cannot.")
    q("What is the difference between precision and recall in your project?",
      "Precision = of predicted X, how many really are X (reduces false alarms); recall = of "
      "real X, how many we caught (reduces misses).",
      "Example (documented): Fungal precision 0.97 \u2014 when we say fungal we are almost always "
      "right; Bacterial recall 0.89 \u2014 we miss ~11% of bacterial cases. For a preliminary "
      "screening tool we slightly favor recall (don\u2019t hide conditions), which the class "
      "weights help achieve.")
    q("What is a confusion matrix and what does yours show?",
      "A table of true vs predicted classes; ours shows a strong diagonal with confusion "
      "mainly among visually similar inflammatory conditions.",
      "Rows are true classes, columns predictions; diagonal = correct. Our documented "
      "per-class recalls (0.89\u20130.97) reflect that diagonal. Off-diagonal mass concentrates "
      "in AD/Bacterial/Fungal \u2014 clinically overlapping appearances \u2014 plus occasional "
      "hotspot/mange mix-ups.",
      "Which is the most common mistake?",
      "AD being called bacterial/fungal (and vice versa) \u2014 the classic hard trio in canine "
      "dermatology.")
    q("How do you split the data and why that ratio?",
      "70/15/15 stratified per class with seed 42 after dedup \u2014 enough test samples for a "
      "meaningful report while keeping training as large as possible.",
      "With only 920 images, a 80/10/10 split would give 92 test images (too noisy); 60/20/20 "
      "starves training. 70/15/15 yielded 143 test \u2014 enough for per-class reporting (13\u201352 "
      "samples each). Stratification keeps class proportions stable across splits.")
    q("Did you use cross-validation?",
      "No k-fold for the final model; instead multi-seed runs plus a held-out test set. "
      "Five-fold ensemble files exist as experiments.",
      "Honest position: proper k-fold at this dataset size costs 5\u00d7 training time and the "
      "project prioritized a single well-verified shipped model with seed sensitivity "
      "analysis (42/7/123). fold_0\u20134.keras files show an ensemble path was explored but not "
      "shipped.",
      "Would you recommend it?",
      "Yes \u2014 repeated stratified k-fold or nested validation would strengthen the estimate; "
      "listed as future methodology improvement.")
    q("What does macro vs weighted average mean here?",
      "Macro averages per-class metrics equally (treats rare AD same as common Mange); "
      "weighted scales by support.",
      "Macro F1 0.931 is the headline because it does not let the large Mange class mask "
      "weaker minority performance \u2014 with imbalance present, macro is the more honest "
      "aggregate for a screening claim.")

    # -------------------------------------------------- 12. TF.js / inference
    h2(doc, "9.12 Model Export and On-Device Inference (TensorFlow.js)")
    q("How does TensorFlow Lite work in your app?",
      "Correction we make calmly: our app does not use TensorFlow Lite \u2014 it uses "
      "TensorFlow.js Layers format (model.json + weights.bin) with the TF.js runtime.",
      "The trained Keras model is converted via tensorflowjs_converter to TF.js Layers format, "
      "bundled in the binary, and executed by tf.loadLayersModel on an rn-webgl backend with "
      "CPU fallback. There are zero .tflite files in the repository. (A stray model.tflite "
      "exists in the offline training folder with no conversion script \u2014 documented in our "
      "discrepancy register, never shipped.)",
      "Isn\u2019t TFLite better for mobile?",
      "TFLite is typically smaller/faster, but TF.js keeps the whole mobile stack in "
      "JavaScript with easier debugging; we mitigated size with a float32 bundle (~16.9 MB) "
      "and could explore quantization as future work.")
    q("Walk me through on-device inference.",
      "Load model once \u2192 warm up \u2192 decode/resize photo to 224\u00d7224 \u2192 predict \u2192 softmax \u2192 "
      "sort \u2192 Top-3 + primary prediction with confidence.",
      "Details: expo-asset fetches model.json/weights.bin; tf.loadLayersModel builds the "
      "graph; a zeros [1,224,224,3] warmup call absorbs first-call latency; brightness "
      "[15,240] and variance \u2265 30 pre-checks reject bad images first; after predict, "
      "confidence = round(p\u00d710000)/100; predictions sorted descending; GAP features "
      "compared against training_reference.json for the OOD verdict "
      "(DISEASE_DETECTED/UNCERTAIN/NOT_SKIN_IMAGE).")
    q("Why run inference on-device instead of the server?",
      "Privacy (photos stay local), zero inference cost/latency, and architectural simplicity "
      "\u2014 Django never hosts ML.",
      "Sending every screening photo to our server would create a sensitive-image honeypot "
      "plus GPU bills; on-device keeps the privacy story clean (\u201Cjudged on your own phone\u201D) "
      "and lets classification run even when the network is flaky \u2014 only the Claude gate "
      "truly requires connectivity.")
    q("How do you convert the trained model for mobile?",
      "Load best .keras \u2192 append Softmax \u2192 strip Keras-3-only fields \u2192 tensorflowjs_converter "
      "\u2192 model.json + weights.bin + labels.txt \u2192 verify \u2192 bundle.",
      "convert_to_tfjs.py names the graph \u201Cxpawsure_model\u201D and hard-codes the alphabetical "
      "5-label list. Before shipping, verify_mobile_model.py runs the TF.js files layer-by-"
      "layer against the Keras source, checks BatchNorm variances are non-negative, and "
      "confirms weights.bin is exactly 17,670,816 bytes \u2014 the runtime loader refuses any "
      "other size.")
    q("How do you map model outputs to class names?",
      "Fixed alphabetical index order from class_names JSON / labels.txt, mirrored in "
      "mobile/ai/constants/classes.ts.",
      "Index 0 = Allergic Dermatitis, 1 = Bacterial, 2 = Fungal, 3 = Hotspot, 4 = Mange \u2014 set "
      "by directory ordering at training time and hard-coded identically at export and in the "
      "app. The class-order contract is tested (classes.test.ts) because a silent mismatch "
      "would mislabel every result.")
    q("Is your model quantized?",
      "No \u2014 float32 throughout (verified: 330 float32 weights; TFLite tensor inspection "
      "showed zero quantization params).",
      "Trade-off: float32 preserves accuracy at ~16.9 MB; int8 would shrink ~4\u00d7 with some "
      "accuracy loss. Post-training dynamic-range quantization is a concrete future "
      "improvement \u2014 TF.js supports weight quantization flags we have not enabled.")
    q("What happens when the model fails to load?",
      "Model-load error banner, classification disabled \u2014 no crash, no silent fallback.",
      "useAIScreening surfaces load errors; the capture screen shows the banner and blocks "
      "the classify step (the Claude gate path still renders explanations for rejected "
      "photos). Warmup failures are treated the same \u2014 fail loud, never guess.")

    # -------------------------------------------------- 13. Claude
    h2(doc, "9.13 Claude Vision")
    q("Does Claude generate the primary prediction?",
      "No. The on-device classifier is the sole source of the primary prediction; Claude only "
      "gates and annotates.",
      "Claude returns image_suitability, screening_eligibility, visible features, a "
      "constrained closest-pattern label, rationale, and vet recommendation \u2014 stored in "
      "separate ais_claude_* columns. The prediction/confidence/model_version columns come "
      "only from the TF.js classifier via savePayload. Comparison verdicts (compatible/"
      "different) never average or fuse the two.")
    q("Why do you need both the classifier and Claude?",
      "They solve different problems: Claude judges whether the photo is usable at all; the "
      "CNN does fine-grained 5-class discrimination.",
      "A CNN trained on 920 images cannot reliably say \u201Cthis is a human hand\u201D or \u201Cthis is "
      "blurry with no lesion\u201D \u2014 and it must not. Claude adds semantic triage, produces "
      "owner-readable explanations when screening is refused, and independently enforces the "
      "no-diagnosis posture. Redundancy in safety-critical gating is a feature.",
      "Isn\u2019t that redundant compute?",
      "The gate is one cheap structured call per screening (throttled 10/hr) \u2014 inexpensive "
      "compared with the UX cost of confidently classifying a non-skin photo.")
    q("What happens when Claude Vision is unavailable?",
      "Screening is refused with a friendly explanation \u2014 no bypass, no classification.",
      "Errors map to owner-readable outcomes (TIMEOUT, RATE_LIMITED, QUOTA_EXHAUSTED, "
      "NOT_CONFIGURED) from _provider_error_status; the mobile side shows the message and no "
      "screening is created. Design rationale: an optional gate that fails open would be "
      "pointless \u2014 it must fail closed.")
    q("What labels can Claude return?",
      "Seven: the five supported conditions plus OTHER and UNCLEAR.",
      "OTHER = recognized skin issue outside our five classes; UNCLEAR = insufficient visual "
      "evidence (also the forced default for non-eligible images, with OTHER allowed for "
      "wounds). These escape valves prevent forced-choice nonsense on out-of-scope photos and "
      "let the system honestly say \u201Cwe cannot tell from this picture.\u201D")
    q("How do you prevent Claude from diagnosing?",
      "Layered: prompt prohibitions, forced tool schema, temperature 0, and deterministic "
      "post-validation in _normalize_result.",
      "The system prompt says it is not a veterinarian, forbids confidence percentages, "
      "medication, and treatment plans; tool_choice forces a structured record instead of "
      "free text; _normalize_result then rejects inconsistent outputs (e.g., non-SUITABLE "
      "marked ELIGIBLE). Tests cover each layer, including \u201Cno key or image content appears "
      "in logs.\u201D")
    q("How do you secure the Claude integration?",
      "Server-side API key, HMAC-signed 1-hour tokens bound to user + image SHA-256, "
      "throttling, timeouts, and no key ever reaching the client.",
      "Flow: vision-analysis returns a Django-signed token containing user_id, image_sha256, "
      "verdict, and metadata. Screening creation recomputes the uploaded image\u2019s SHA-256 and "
      "verifies token age (3600 s), user match, and hash match \u2014 so tokens are single-purpose "
      "capabilities that cannot be replayed for another image or user.")
    q("Does Claude see every screening image? Is that a privacy issue?",
      "Only when the owner submits a screening \u2014 the image must be sent for the gate \u2014 to "
      "Anthropic\u2019s API, under a data-minimizing design.",
      "Mitigations: downsampled to \u2264512 px JPEG (not full resolution), image is hashed not "
      "re-identified, no prompts or images are logged server-side (test-enforced), tokens "
      "carry only the analysis result afterward. Transparency point: this data flow is "
      "disclosed in the privacy architecture rather than hidden \u2014 and classification itself "
      "stays local.")
    q("Why temperature 0 for Claude?",
      "Determinism \u2014 repeated analysis of the same image should produce the same structured "
      "verdict, making behavior testable.",
      "Combined with forced tool use, temperature 0 minimizes schema drift so tests can "
      "assert exact field sets and validation rules. Residual nondeterminism (provider-side) "
      "is handled by schema validation rather than assumed away.")

    # -------------------------------------------------- 14. security
    h2(doc, "9.14 Security")
    q("How do you protect user screening records?",
      "JWT-authenticated, owner-scoped endpoints; 404 on foreign resources; hashes and "
      "signed tokens for image integrity; audit logging.",
      "Every screening query filters by the token\u2019s owner; pet_id filters re-check "
      "ownership; images are stored behind authenticated URLs with SHA-256 recorded; sensitive "
      "actions write AuditLog rows. Role tests (receptionist forbidden, other-owner 404) prove "
      "the boundaries.")
    q("How do you prevent one owner from accessing another\u2019s data?",
      "Ownership derived from the token, never the request \u2014 plus explicit negative tests.",
      "own_id comes from authenticated user \u2192 OwnerProfile; passing someone else\u2019s pet_id "
      "yields an empty queryset \u2192 404. Tests: cross-owner pet 404, "
      "test_answers_never_influence_ai_fields asserts other-owner cannot read, receptionist "
      "screening access returns 403. Defense answer: \u201Cwe tested the negative cases, not just "
      "the happy path.\u201D")
    q("How is authentication implemented?",
      "SimpleJWT: 30-minute access, 7-day rotating refresh, Bearer headers, blacklist + "
      "token_version for revocation.",
      "Refresh rotation means a stolen refresh token works at most once (reuse trips "
      "rotation); logout blacklists JTIs; usr_token_version lets us invalidate every token "
      "instantly (sessions/revoke-all). Secure storage on device; axios interceptor handles "
      "401 refresh with request queueing.")
    q("How do you handle passwords?",
      "Hashed by Django (PBKDF2 by default), never stored or logged plaintext; change-"
      "password requires the current password; forced change on first login for staff.",
      "MustChangePasswordMiddleware redirects accounts flagged usr_must_change_password "
      "(clinic admins get their initial password from the super admin and must rotate it). "
      "Registration/login never echo credentials in responses or logs.")
    q("What about rate limiting and abuse?",
      "Scoped DRF throttles: login 30/min, public QR 60/min, vision-analysis 10/hr, "
      "screening-create 30/hr \u2014 all env-overridable.",
      "The vision-analysis throttle is the key cost/abuse control on the Anthropic-integrated "
      "endpoint (each call spends provider quota). Image limits (5 MB, 40 MP, MIME "
      "allowlist, real decode) prevent resource-exhaustion uploads.")
    q("Are any secrets exposed in the code?",
      "No \u2014 everything sensitive is read from environment variables, and production "
      "guard-rails fail fast if they are missing or weak.",
      "Settings read SECRET_KEY, DATABASE_URL, ANTHROPIC_API_KEY, payment provider secrets, "
      "etc., from env via django-environ; tests assert keys/images never appear in logs; "
      "DEBUG=False raises ImproperlyConfigured for weak secrets, wildcard hosts, or sqlite. "
      ".env.example documents names only. \u2014 Never paste actual values in a defense.")

    # -------------------------------------------------- 15. testing
    h2(doc, "9.15 Testing")
    q("What tests did you write?",
      "Backend: 831-line Claude vision suite + 563-line screening suite + booking/vet/"
      "receptionist/pet/payment/report suites; mobile: node tests for comparison, payload, "
      "care guidelines, navigation params, bayesian/adaptive logic.",
      "Notable assertions: gate enforcement (failed/mismatched/garbage tokens rejected), "
      "symptom answers never influence AI fields, other-owner cannot read, DEVICE-only "
      "creation, unknown prediction 400, single-image rule, is_booked states, diagnosis "
      "comparison triggers, throttle behavior, and \u201Cno secret/image leakage in logs.\u201D")
    q("How do you know the questionnaire cannot change the AI result?",
      "Dedicated backend test + structural separation in the payload contract.",
      "test_answers_never_influence_ai_fields saves screenings with different symptom_answers "
      "and asserts prediction/confidence/model fields are byte-identical; serializer "
      "validation keeps answers in their own JSON column; resultNavigationParams forwards "
      "predictions verbatim. Three independent layers, all tested.")
    q("Do you have integration tests?",
      "Yes \u2014 endpoint-level tests per module (owner booking flow, vet views, receptionist "
      "flow, payments, reports) exercising full request cycles against the ORM.",
      "Example: test_owner_booking (488 lines) covers discovery \u2192 slot \u2192 create \u2192 status "
      "\u2192 cancel; test_claude_vision (831 lines) covers the HTTP endpoint contract including "
      "throttle and owner-only behavior.")
    q("How do you test the AI model?",
      "Held-out evaluation scripts (verify_5class_s42.py, evaluate_model.py), multi-seed "
      "runs, plus a TF.js-vs-Keras layer-by-layer equivalence check.",
      "verify_mobile_model.py executes model.json + weights.bin layer-by-layer and compares "
      "against the source Keras model on a test image \u2014 guaranteeing the shipped bundle is "
      "the evaluated model, closing the train/deploy gap that often silently rots.")
    q("What would you test next?",
      "Calibration tests, near-duplicate leakage detection, on-device latency benchmarks "
      "across devices, and a prospective vet-supervised evaluation study.",
      "Also UI/E2E (Maestro/Detox) for the screening journey, load testing on the booking "
      "slot race, and contract tests against the Anthropic API versioning changes.")

    # -------------------------------------------------- 16. limitations
    h2(doc, "9.16 Limitations")
    q("What are your model\u2019s limitations?",
      "Small dataset, visually overlapping classes, image-only evidence, no calibration, no "
      "external validation.",
      "920 curated images from web-like sources vs real-world phone photos (domain shift); "
      "AD has only 54 train/13 test samples; test set of 143 gives \u00B1\u223A2.4-point uncertainty; "
      "identical-looking inflammatory conditions confuse even clinicians; no probability "
      "calibration means scores are model scores, not disease probabilities.")
    q("What are the system\u2019s limitations?",
      "Care guidelines are mock content pending vet review; no screening detail endpoint; "
      "early stopping currently disabled; Claude outage blocks screening; cross-analysis not "
      "shown in UI.",
      "Each is documented in our discrepancy register rather than hidden \u2014 e.g., "
      "EARLY_STOPPING_ENABLED=false in adaptive.config.ts despite docs describing it. Also "
      "honest: no multi-photo support, no offline screening (gate needs network), payments "
      "include a mock flow.")
    q("Can the system diagnose canine skin disease?",
      "No \u2014 by design, by rules, and by capability. It provides preliminary screening "
      "guidance only.",
      "Enforcement layers: business rules (\u201CAI never provides a diagnosis\u201D), Claude prompt "
      "forbids diagnosis/confidence/prescribing, UI disclaimers, care-guideline content rules "
      "forbid treatment plans, and \u2014 frankly \u2014 a 920-image capstone dataset could not "
      "support diagnostic claims even if we wanted them.")
    q("What happens with a blurry photo? A non-dog photo?",
      "Multiple layers refuse it: brightness/variance gates, Claude POOR_QUALITY/"
      "NOT_DOG_SKIN verdicts, and the GAP similarity OOD check \u2014 each with clear messaging.",
      "Blur: variance < 30 blocks before inference; Claude can also return POOR_QUALITY. "
      "Wrong subject: NOT_DOG_SKIN forces NOT_ELIGIBLE \u2014 classifier never runs. Odd but "
      "passing images may land UNCERTAIN via GAP cosine similarity < thresholds (0.10/0.30). "
      "The owner always gets an explanation, never a confident wrong score.")
    q("Is the questionnaire accurate if owners self-report?",
      "It is owner-reported context, explicitly labeled as such \u2014 and it cannot affect the "
      "AI prediction anyway.",
      "Design accepts self-report noise by isolating it: display-only summary, Bayesian "
      "weights treated as provisional (\u201Cbayesian-provisional-v1\u201D), no medical claims. Its "
      "value is structured context for the vet, not diagnostic input.")

    # -------------------------------------------------- 17. future
    h2(doc, "9.17 Future Improvements")
    q("How would you improve the model with more data?",
      "5\u201310\u00d7 more vet-confirmed images per class, hard-example mining for AD, then "
      "re-baseline with k-fold and calibration.",
      "Priority order: (1) licensed clinical dataset with confirmed diagnoses via our "
      "existing ais_is_correct feedback loop; (2) balance AD/Bacterial hard cases flagged by "
      "the confusion matrix; (3) external test set from different clinics/devices to measure "
      "domain shift; (4) only then architecture search or ensembling.")
    q("What would you add to the system next?",
      "Screening detail endpoint, PDF export of records, real-time notifications (push), "
      "vet-side screening review UI, and payment provider completion.",
      "Engineering-quality items first: enable early stopping as documented, fix the stale "
      "workflow diagram in BUSINESS_RULES \u00A719, resolve the navigation-doc drift \u2014 then "
      "product features like multi-photo progression tracking per lesion.")
    q("Would you deploy this commercially? What is missing?",
      "Not yet \u2014 it needs clinical validation, regulated data governance, and substantially "
      "larger datasets before any commercial health-adjacent claim.",
      "Concretely: IRB/ethics-grade data sourcing, calibration studies, prospective vet "
      "evaluation, privacy compliance review for photo data (Anthropic + Supabase flows), "
      "pen-testing, and app-store medical-claims review. The architecture is production-shaped; "
      "the model evidence is capstone-grade \u2014 and we know the difference.")
    q("If you had one more semester, what would you do?",
      "Clinical data partnership for the dataset, calibration + quantized mobile model, and "
      "a prospective study comparing vet diagnoses to screening outputs.",
      "That converts the ais_is_correct field from a stored intention into a real evaluated "
      "feedback loop \u2014 the highest-value direction given the existing schema.")
    q("How would you scale to thousands of clinics?",
      "Stateless API behind a load balancer (no ML on server), managed Postgres, storage "
      "CDN, and per-tenant scoping already in the schema.",
      "Because inference is on-device, scale pressure is only CRUD traffic \u2014 cheap to "
      "horizontal-scale with gunicorn workers. Add caching for reports, queueing for "
      "notifications/emails, and audit-log archival. The unique-slot constraint already "
      "protects booking integrity under concurrency.")


# ==================================================================== CHAPTER 10

def chapter10(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 10 \u2014 Code Walkthrough")
    body(doc, "The most important source files, explained section by section with line "
              "references. Excerpts are condensed for readability \u2014 open the files for full "
              "context.", italic=True)

    # --- 10.1 capture screen
    h2(doc, "10.1 Screening Capture Flow")
    label_para(doc, "Path: ", "mobile/app/(owner)/pets/screening/index.tsx")
    label_para(doc, "Purpose: ", "Orchestrates the entire screening: pet selection \u2192 photo \u2192 "
                                 "Claude gate \u2192 classifier \u2192 navigation.")
    label_para(doc, "Key logic (L152\u2013269): ", "handlers for image pick, gate call, "
                                                 "classification, and route branching.")
    code_block(doc,
               "// conceptual flow of the capture handler\n"
               "const uri = await prepareImageForInference(picked);      // <=512px JPEG\n"
               "const gate = await analyzeScreeningImage(petId, uri);     // POST vision-analysis\n"
               "if (!isClaudeValidationApproved(gate)) {\n"
               "  // no classifier run \u2014 route with findings only\n"
               "  router.push({ pathname: '.../result',\n"
               "    params: { state: 'INVALID_IMAGE', classifierSkipped: 'true', ... } });\n"
               "  return;\n"
               "}\n"
               "const result = await screenImage(uri);                   // TF.js on-device\n"
               "const params = buildResultNavigationParams(result, gate, answers);\n"
               "router.push(result.predictions?.length ? '.../adjust' : '.../result', { params });",
               caption="Capture pipeline (screening/index.tsx L152-269; imports comparison.ts "
                       "at L24, gate check at L199)")
    bullet(doc, "Inputs: pet selection state, picked photo URI. Outputs: navigation params "
                "typed by resultNavigationParams.")
    bullet(doc, "Validation: pet required (empty-pets card otherwise), single photo, gate "
                "response shape checked (L181\u2013197).")
    bullet(doc, "Error handling: model-load banner (L284), analysis-error banner (L291), "
                "phase-hint busy overlay (L472), deviceFailed fallback keeping Claude "
                "findings (L223\u2013227).")
    bullet(doc, "Dependencies: comparison.ts, useAIScreening, screening service, "
                "imagePreprocess.ts, router.")

    # --- 10.2 tensorflow service
    h2(doc, "10.2 TensorFlow.js Inference Service")
    label_para(doc, "Path: ", "mobile/ai/services/tensorflow.service.ts")
    label_para(doc, "Purpose: ", "Model lifecycle (backend selection, load, warmup), "
                                 "preprocessing, inference, ranking, and OOD state decision.")
    code_block(doc,
               "// initialization essentials (L20-92)\n"
               "await tf.setBackend('rn-webgl') catch -> tf.setBackend('cpu');\n"
               "const bin = await loadAsset('model/weights.bin');\n"
               "const json = await loadAsset('model/model.json');\n"
               "const model = await tf.loadLayersModel(memoryWeights(json, bin));\n"
               "model.predict(tf.zeros([1,224,224,3]));                  // warmup\n"
               "const ref = await loadTrainingReference();               // GAP mean vector\n"
               "const combined = tf.model({ inputs, outputs: [probs, gap] });\n"
               "\n"
               "// preprocessing (L102-117)\n"
               "decodeJpeg(uri) -> tf.image.resizeBilinear(224x224) -> expandDims [1,224,224,3]\n"
               "\n"
               "// output handling (L169-211)\n"
               "probs -> Prediction[] (confidence = round(p*10000)/100)\n"
               "      -> sort desc -> topPrediction = predictions[0]",
               caption="tensorflow.service.ts essentials; custom Normalization/Rescaling layers "
                       "registered at L11-12 from customLayers.js")
    bullet(doc, "Quality gates (L224\u2013252): mean brightness in [15, 240], variance \u2265 30 \u2192 "
                "INVALID_IMAGE without inference.")
    bullet(doc, "OOD decision (diseases.ts L141\u2013167): cosine similarity of GAP features vs "
                "training_reference mean \u2192 DISEASE_DETECTED (\u22650.30 strong / \u22650.10 weak), "
                "UNCERTAIN, or NOT_SKIN_IMAGE.")
    bullet(doc, "Failure: any load/step error rejects the promise \u2192 hook error state \u2192 UI "
                "banner; never a silent zero prediction.")
    source_note(doc, "mobile/ai/constants/diseases.ts (MODEL_INFO 224/2.0.0, thresholds), "
                     "mobile/ai/services/customLayers.js, mobile/ai/hooks/useAIScreening.ts.")

    # --- 10.3 claude service
    h2(doc, "10.3 Claude Vision Service (Backend)")
    label_para(doc, "Path: ", "backend/ai_screenings/claude_service.py (589 lines)")
    label_para(doc, "Purpose: ", "Server-side image triage: prompt assembly, Anthropic call, "
                                 "structured-result validation, error mapping.")
    h3(doc, "Key sections")
    table(doc,
          ["Lines", "Content"],
          [
              ["L15-24", "CONDITION_CODES (7) and SUPPORTED_CONDITION_CODES (first 5)"],
              ["L25-33", "IMAGE_SUITABILITY_STATUSES (6) + SCREENING_ELIGIBILITY_STATUSES (2)"],
              ["L39-92", "SCREENING_MESSAGES (owner-facing) and STATUS_MESSAGES (failure text)"],
              ["L94-108", "SYSTEM_PROMPT \u2014 not-a-veterinarian, no diagnosis/confidence/medication"],
              ["L110-128", "USER_PROMPT \u2014 suitability-first rules; non-eligible \u2192 UNCLEAR"],
              ["L130-239", "FINDINGS_TOOL \u2014 forced record_skin_findings schema (features 1-12, quality 1-6, etc.)"],
              ["L319-409", "_normalize_result \u2014 deterministic consistency enforcement + message injection"],
              ["L419-441", "_provider_error_status \u2014 HTTP \u2192 outcome mapping"],
              ["L454-496", "analyze \u2014 API call: temperature 0, forced tool_choice, base64 image"],
          ],
          widths=[1.0, 5.5],
          caption="Table 10.1 \u2014 claude_service.py map")
    code_block(doc,
               "# gate consistency rules enforced in _normalize_result (L331-387)\n"
               "if suitability != 'SUITABLE': eligibility must be 'NOT_ELIGIBLE'\n"
               "if suitability == 'SUITABLE':\n"
               "    require image_quality.adequate == True\n"
               "    require comparison_label in SUPPORTED_CONDITION_CODES\n"
               "    require not unclear\n"
               "if suitability == 'POOR_QUALITY': require not adequate",
               caption="Server-side validation of Claude\u2019s tool output (deterministic, tested)")
    bullet(doc, "If it fails: _provider_error_status returns a structured outcome (never an "
                "exception to the client); the endpoint still answers 200 with status/failure "
                "text, and no token is issued for non-OK results.")

    # --- 10.4 token
    h2(doc, "10.4 Signed Claude Token")
    label_para(doc, "Path: ", "backend/ai_screenings/claude_token.py")
    code_block(doc,
               "TOKEN_VERSION = 1;  salt = 'ai_screenings.claude_vision'\n"
               "issue_claude_token(user_id, image_sha256, status, model, result, latency, tokens)\n"
               "read_claude_token(token, expected_user, expected_sha256, max_age=3600s)\n"
               "   reject: wrong user (L56) | wrong image hash (L58)\n"
               "         | wrong version/status | OK status without result",
               caption="claude_token.py \u2014 capability-token issue and verification")
    body(doc, "Why it matters: this 40-line file is the integrity backbone of the gate \u2014 it "
              "is what makes \u201Cthe client cannot fake eligibility\u201D true. Defense soundbite: "
              "\u201Cthe token is a server-signed capability limited to {this user, this exact "
              "image hash, this verdict, one hour}.\u201D")

    # --- 10.5 screening views
    h2(doc, "10.5 Screening Endpoints")
    label_para(doc, "Path: ", "backend/ai_screenings/views_owner.py")
    table(doc,
          ["Component", "Lines", "Behavior"],
          [
              ["_single_uploaded_image", "L40-53", "exactly one file in 'image' field else 400"],
              ["OwnerScreeningListCreateView.post", "L122-248", "create pipeline: prediction/model_version required (L155-166) \u2192 token present (L174-183) \u2192 token vs user+SHA-256 (L190-200) \u2192 gate OK/SUITABLE/ELIGIBLE (L202-217) \u2192 service (L219) \u2192 storage 502 (L241-245)"],
              ["OwnerScreeningListCreateView.get", "L67-120", "owner-scoped list; pet filter 404 on foreign; pagination; is_booked EXISTS annotation"],
              ["OwnerVisionAnalysisView.post", "L262-280", "validate image \u2192 ClaudeVisionService.analyze \u2192 issue token \u2192 return outcome+token; persists nothing (docstring L253-256)"],
          ],
          widths=[1.8, 0.9, 3.8],
          font_size=9,
          caption="Table 10.2 \u2014 views_owner.py structure")

    # --- 10.6 service
    h2(doc, "10.6 Screening Service (Business Rules)")
    label_para(doc, "Path: ", "backend/ai_screenings/services.py")
    code_block(doc,
               "class ScreeningService:\n"
               "    @staticmethod\n"
               "    def create_screening(...):\n"
               "        # L40-46  resolve Disease by code/name (unknown -> 400 via serializer)\n"
               "        # L75-89  re-validate Claude gate: status OK + SUITABLE + ELIGIBLE\n"
               "        #         (defense in depth: view already checked)\n"
               "        # L115    run compare_analyses (cross verdict, never fused)\n"
               "        #         -> create AiScreening row (prediction stored verbatim)\n"
               "        #         -> store image (image_service)\n"
               "        # L144    write AuditLog entry\n"
               "        return screening",
               caption="services.py L63-144 \u2014 thin views delegate here")
    bullet(doc, "Symptom answers pass through serializer-validated but never touch AI fields "
                "(enforced by tests in ai_screenings/tests.py).")

    # --- 10.7 save payload
    h2(doc, "10.7 Save Payload Contract (Mobile)")
    label_para(doc, "Path: ", "mobile/features/screening/savePayload.ts (L23-40)")
    code_block(doc,
               "{\n"
               "  pet_id, source: 'DEVICE',\n"
               "  prediction:      top.disease        // classifier ONLY\n"
               "  confidence:      Math.round(top.confidence)\n"
               "  model_version, inference_time_ms, device,\n"
               "  image_uri,       claude_token       // gate proof\n"
               "  symptom_answers  // optional \u226412 rows, display-only\n"
               "}",
               caption="buildScreeningSavePayload \u2014 in-file contract comment L15-22")
    body(doc, "This function is the mobile half of the separation guarantee: it structurally "
              "cannot include questionnaire influence because prediction/confidence are copied "
              "from the classifier result only, and answers ride in a different field that "
              "the backend stores under ais_symptom_answers.")

    # --- 10.8 questionnaire
    h2(doc, "10.8 Questionnaire Logic")
    table(doc,
          ["File", "Role", "Key symbols"],
          [
              ["ai/decisionTree/knowledge.ts", "12 question definitions with per-option Bayesian weights over 5 classes; 'location' multi-select (L120)", "DecisionQuestion[], option weights"],
              ["ai/decisionTree/bayesian.ts", "Posterior updates from answers (multinomial-style voting over classes)", "updatePosterior"],
              ["ai/decisionTree/adaptive.ts", "selectNextQuestion (L132-161) = argmax discrimination leader-vs-runner-up (L115-130); resolveQuestionnaireMode (L104-113); evaluateStopping (L178-255)", "questionDiscrimination, StoppingDecision"],
              ["ai/decisionTree/summary.ts", "Symptom summary text for display", "buildSymptomSummary"],
              ["ai/decisionTree/adaptive.config.ts", "Criteria: posterior\u22650.85, margin\u22650.30, 2 groups; EARLY_STOPPING_ENABLED = false (L5)", "AdaptiveConfig"],
              ["app/(owner)/pets/screening/adjust.tsx", "Screen loop; finish contract comment L118-122 (nothing uploaded; display-only)", "answers state, navigation params"],
          ],
          widths=[2.0, 3.3, 1.2],
          font_size=9,
          caption="Table 10.3 \u2014 Questionnaire module map")
    callout(doc, "Separation code you can quote",
            "resultNavigationParams.ts (L24-27 contract comment): predictions are forwarded "
            "byte-for-byte; answers are passed as a separate JSON blob with stopping metadata "
            "only. Backend mirror: CreateScreeningSerializer keeps symptom_answers in their "
            "own validated field \u2014 no code path merges them into prediction/confidence.",
            kind="key")

    # --- 10.9 care guidelines
    h2(doc, "10.9 Care Guidelines Data")
    label_para(doc, "Path: ", "mobile/features/screening/data/careGuidelines.ts")
    code_block(doc,
               "// L3-23 header (verbatim intent):\n"
               "// SAMPLE CONTENT - PENDING VETERINARY REVIEW\n"
               "// rules: no medication/dosage; never a treatment plan;\n"
               "//        selection depends ONLY on primary AI predicted class; display-only.\n"
               "export const CARE_GUIDELINES: Record<DiseaseType, CareGuideline> = { ...5 entries... };\n"
               "export function getCareGuideline(prediction) {   // L197-200 pure lookup\n"
               "  return CARE_GUIDELINES[prediction] ?? null;    // unknown class -> null -> no card\n"
               "}",
               caption="careGuidelines.ts \u2014 data, disclaimer (L41), consult message (L45)")
    body(doc, "Rendering: CareGuidelinesCard.tsx (display-only, L28-39) on result.tsx L428 and "
              "ScreeningDetailsScreen L17. Covered by careGuidelines.test.ts. If a panelist "
              "asks about content validity: \u201Cstructure and tests are complete; clinical copy "
              "is placeholder by design until vets sign off \u2014 the disclaimer ships in the "
              "file.\u201D")

    # --- 10.10 screening service api
    h2(doc, "10.10 Mobile Screening API Layer")
    label_para(doc, "Path: ", "mobile/src/services/screening.ts")
    table(doc,
          ["Function", "Endpoint", "Details"],
          [
              ["analyzeScreeningImage", "POST /owner/screenings/vision-analysis/", "multipart, 45 s timeout (L23-38)"],
              ["createScreening", "POST /owner/screenings/", "multipart incl. claude_token; symptom_answers JSON-stringified (L40-70)"],
              ["getScreenings(petId?)", "GET /owner/screenings/", "page_size 100 (L11-16)"],
          ],
          widths=[1.8, 2.7, 2.0],
          caption="Table 10.4 \u2014 screening.ts endpoints")
    body(doc, "Consumed by hooks useCreateScreening (invalidates ['screenings']), "
              "useAllScreenings (['screenings','all']), useScreenings (per-pet) \u2014 the "
              "history and details screens read through these, with details filtering the "
              "fetched list client-side by id (ScreeningDetailsScreen L45).")

    # --- 10.11 booking
    h2(doc, "10.11 Appointment Booking")
    label_para(doc, "Paths: ", "mobile/app/(owner)/appointments/book.tsx; "
                               "backend/appointments/views_owner.py; services.py")
    numbered(doc, "Discovery: GET /api/owner/clinics/ (views_owner L57) \u2192 "
                  "/owner/vets/ (L72) \u2192 /owner/slots/ (L146) \u2014 free slots for the chosen "
                  "vet/date.")
    numbered(doc, "Create: POST /api/owner/appointments/ (L221) \u2192 services.py validates slot "
                  "state, reserves VET_SLOT (unique stf_id+date+start), creates APPOINTMENT "
                  "with apt_created_by and optional apt_screening link, emits notification.")
    numbered(doc, "Read/Cancel: GET /owner/appointments/ (L184), GET detail (L331), POST "
                  "cancel (L358) \u2014 cancel applies status transitions + slot release.")
    numbered(doc, "Veterinary side (views_vet.py): list (L49), start (L112), request "
                  "reschedule (L141)/cancel; starting creates the 1:1 Consultation.")
    body(doc, "Tests to cite if questioned: backend/appointments/tests/test_owner_booking.py "
              "(488 lines) and test_vet_views.py (996 lines).")
    source_note(doc, "All Chapter 10 references verified on branch feat/care-guidelines; "
                     "line numbers from current file reads.")

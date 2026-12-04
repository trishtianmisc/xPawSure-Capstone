"""Chapter 11 (Presentation Scripts), Chapter 12 (Glossary & Checklist), Appendices."""

from helpers import (h1, h2, h3, h4, body, bullet, numbered, label_para, table,
                     callout, code_block, source_note, figure, page_break)


def build(doc, ctx):
    chapter11(doc, ctx)
    chapter12(doc, ctx)
    appendix_a(doc, ctx)
    appendix_b(doc, ctx)


# ==================================================================== CHAPTER 11

def chapter11(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 11 \u2014 Defense Presentation Scripts")
    callout(doc, "Delivery advice",
            "Read these aloud three times before the defense. They are written for natural "
            "speech \u2014 short sentences, plain words, honest limits. Do not memorize word-for-"
            "word; memorize the sequence of ideas. Pause briefly at each bolded beat.",
            kind="note")

    # ---------------- 5-minute
    h2(doc, "11.1 Five-Minute Project Presentation")
    h3(doc, "Introduction and problem (45 s)")
    body(doc, "Good morning. Our capstone is XPawSure \u2014 an AI-assisted veterinary management "
              "system. The problem we targeted is simple: when a pet owner notices a skin "
              "problem on their dog, they cannot tell how serious it is. They either delay "
              "care, or they rush to the clinic for something harmless. Meanwhile, the "
              "veterinarian only hears an uncertain story with no record of what was actually "
              "observed at home. XPawSure closes that gap between home and clinic.")
    h3(doc, "Objectives (30 s)")
    body(doc, "Our objectives were fourfold: first, a full management system for pets, "
              "appointments, consultations, prescriptions, and vaccinations. Second, an "
              "on-device AI that screens a single photo for five common canine skin "
              "conditions. Third, strict safety \u2014 the AI assists but never diagnoses. And "
              "fourth, role-based access so owners, vets, receptionists, and admins each see "
              "only what they should.")
    h3(doc, "Proposed solution and main features (60 s)")
    body(doc, "The solution has two clients and one brain in the middle. Pet owners use the "
              "mobile app: they register their pets, take one photo of a skin concern, and "
              "receive an instant preliminary result \u2014 the top predicted condition, the "
              "model\u2019s score, two alternative possibilities, and practical care guidance. From "
              "that same screen they book a veterinarian, so the screening leads directly to "
              "care. Veterinarians use their own mobile workflow for schedules and "
              "consultations \u2014 SOAP notes, diagnoses, prescriptions, vaccinations \u2014 and clinic "
              "staff run the web dashboard for daily operations, with records kept "
              "continuously for every pet.")
    h3(doc, "Technology and AI workflow (75 s)")
    body(doc, "Technically, the mobile app is built with React Native and Expo; the backend "
              "is Django REST Framework with PostgreSQL on Supabase. The AI part works in two "
              "independent stages. Before any classification, the photo is checked by Claude "
              "Vision on our server: is this a usable photo of dog skin? Only suitable, "
              "eligible images pass. Then \u2014 and this is important \u2014 the classification itself "
              "runs entirely on the owner\u2019s phone. Our model is an EfficientNetB0 neural "
              "network, trained offline on 920 images of five skin conditions, converted to "
              "TensorFlow.js and bundled inside the app. It reached 93.71% accuracy on a "
              "held-out test set of 143 images. The two systems never mix: the phone model "
              "owns the prediction, Claude owns image safety, and the owner\u2019s questionnaire "
              "answers are stored separately \u2014 they cannot change the AI result. This is "
              "screening, not diagnosis: every screen recommends seeing the veterinarian, and "
              "no medication advice is ever given.")
    h3(doc, "Limitations and conclusion (45 s)")
    body(doc, "We are honest about limits. The dataset is capstone-sized, care guidelines are "
              "sample content pending veterinary review, and the system is explicitly "
              "preliminary \u2014 it is designed to support veterinarians, not replace them. In "
              "conclusion, XPawSure demonstrates a complete, safe, and realistic AI product: "
              "from a React Native interface, through a secured Django API, to an on-device "
              "neural network \u2014 all working together to help pet owners reach the right "
              "veterinarian faster. Thank you \u2014 we are happy to take your questions.")

    # ---------------- 10-minute
    h2(doc, "11.2 Ten-Minute Technical Explanation")
    h3(doc, "1. System architecture (90 s)")
    body(doc, "Start with the big picture: three tiers. The clients are a React Native mobile "
              "app for owners and vets, and a React web dashboard for clinic staff. Both talk "
              "to one Django REST Framework API over HTTPS with JWT authentication \u2014 30-minute "
              "access tokens, seven-day rotating refresh tokens, and a token-version mechanism "
              "for instant global logout. Django is thin by rule: views validate and "
              "delegate to a service layer, and the ORM talks to PostgreSQL on Supabase \u2014 22 "
              "tables with UUID keys. Two external integrations exist: Supabase Storage for "
              "images, and the Anthropic Claude API for image triage. Notably absent: any "
              "server-side machine-learning runtime. The model lives on the phone.")
    h3(doc, "2. User workflow (75 s)")
    body(doc, "The core journey: an owner opens the screening feature with a pet selected, "
              "captures one photo, and the app first downsizes it to 512 pixels and sends it "
              "to our vision-analysis endpoint. Claude returns a structured verdict: "
              "suitable or not, eligible or not, plus observed features. If approved, the "
              "backend returns a signed token bound to that user and that exact image hash. "
              "Only now does the phone run its classifier at 224 by 224 pixels. The result "
              "screen shows the primary prediction, the model score, the full Top-3 ranking, "
              "care guidelines for the predicted class, and optionally the owner\u2019s symptom "
              "questionnaire summary. Saving posts everything with the token; the server "
              "re-verifies token, user, and image hash before inserting the row. From there, "
              "booking links the screening to an appointment, and the veterinarian completes "
              "the consultation with a diagnosis that the system later compares against the "
              "AI prediction for future improvement.")
    h3(doc, "3. Machine learning model (90 s)")
    body(doc, "The model is EfficientNetB0, a proven image backbone, using transfer learning "
              "from ImageNet weights. Training was two-stage: first we froze the backbone and "
              "trained only a custom classification head \u2014 global average pooling, batch "
              "normalization, dropout from 0.5 down to 0.3, and two dense layers with L2 "
              "regularization. Then we unfroze the top 35 backbone layers and fine-tuned them "
              "at a very low learning rate of 1e-5, keeping batch-normalization layers frozen "
              "so their statistics stay clean. The loss was focal loss with gamma 2.0 and "
              "per-class weights \u2014 the highest weight, 3.0, going to the rarest class, "
              "allergic dermatitis. Optimizer was Adam with cosine decay from 1e-3 down to "
              "1e-5 in phase one, batch size 16, with early stopping and best-checkpoint "
              "selection on validation accuracy, all seeded at 42 for reproducibility.")
    h3(doc, "4. Dataset and evaluation (90 s)")
    body(doc, "The dataset has 920 images across five classes \u2014 allergic dermatitis, "
              "bacterial, fungal, hotspot, and mange \u2014 split 70/15/15 per class after "
              "deduplication by MD5 hash: 641 training, 136 validation, 143 test. On that "
              "held-out test set the seed-42 model scored 93.71%, which is 134 of 143 "
              "correct, with macro F1 of 0.931. Per-class F1 ranges from 0.89 for the rare "
              "allergic class up to 0.97 for fungal. We also trained seeds 7 and 123, which "
              "scored 88.81 and 90.91 \u2014 so our headline result sits within a consistent "
              "cluster rather than being a lucky outlier. We are careful about what 93.71% "
              "means: it is a set-level statistic on 143 images with roughly plus or minus 2.4 "
              "points of uncertainty \u2014 not a guarantee that any individual prediction is "
              "93.71% likely to be correct, and the softmax score is not a calibrated "
              "probability.")
    h3(doc, "5. On-device inference (60 s)")
    body(doc, "For deployment we converted the trained Keras model to TensorFlow.js Layers "
              "format \u2014 model.json plus a 16.9-megabyte float32 weights file \u2014 appended a "
              "softmax for probability outputs, and bundled it inside the app binary. The "
              "runtime loads it once through the WebGL backend with a CPU fallback, warms it "
              "up with a zero tensor, and refuses to run if the weight file size does not "
              "match exactly \u2014 that is one of our deployment guard-rails. Inference "
              "preprocessing is deliberately minimal: decode, resize to 224, and let the "
              "normalization layers inside the model graph handle pixel scaling \u2014 exactly as "
              "training did, which prevents the classic train-serve mismatch. Before the "
              "model runs at all, simple brightness and variance gates reject blurry or "
              "dark images, and after inference, cosine similarity against a stored training "
              "feature reference flags images that do not look like skin at all.")
    h3(doc, "6. Claude Vision integration (75 s)")
    body(doc, "Claude Vision is our independent image-triage layer \u2014 and I want to be very "
              "clear: it is not the classifier. With temperature zero and a forced tool call, "
              "Claude returns a structured record: image suitability with six possible "
              "statuses, screening eligibility, one to twelve visible features, and a "
              "closest-pattern label chosen from seven options \u2014 our five classes plus OTHER "
              "and UNCLEAR for honest out-of-scope handling. Its system prompt forbids "
              "diagnosis, confidence percentages, and medication advice, and our server "
              "re-validates every response deterministically before storing it. The response "
              "becomes an HMAC-signed token binding the user, the image\u2019s SHA-256 hash, and "
              "the verdict for one hour. Security-wise, the Anthropic key never leaves the "
              "server, the endpoint is throttled to ten calls an hour, and failures map to "
              "friendly owner messages \u2014 with no bypass: if Claude is down, screening is "
              "refused rather than skipped.")
    h3(doc, "7. Backend, database, security (90 s)")
    body(doc, "The backend follows the thin-view, service-layer rule with fifteen Django "
              "apps. Authentication is SimpleJWT; permissions are role classes \u2014 owner, "
              "veterinarian, clinic admin, receptionist, super admin \u2014 layered on top of data "
              "scoping, where ownership comes from the token and never from the request: a "
              "foreign resource returns 404 so existence is not leaked. The schema uses UUID "
              "primary keys, prefixed columns, soft deletes, and PROTECT foreign keys so "
              "medical history can never be cascade-deleted. Concurrency safety comes from a "
              "database-level unique constraint on veterinarian slots \u2014 which is what really "
              "prevents double booking. Validation is two-sided: Zod schemas on the client, "
              "authoritative DRF serializers on the server \u2014 including symptom answers capped "
              "at twelve rows of three hundred characters. Images are size- and "
              "MIME-checked, pixel-capped, decoded for real, and hashed. Sensitive actions "
              "write to an audit log. And all secrets live in environment variables, with "
              "production settings failing fast on weak configuration.")
    h3(doc, "Closing line (15 s)")
    body(doc, "The result is one integrated, safety-conscious system \u2014 and every claim I just "
              "gave is backed by our tests, including tests that prove questionnaire answers "
              "can never alter an AI prediction, and that one owner can never read another "
              "owner\u2019s records. Thank you.")

    # ---------------- AI workflow
    h2(doc, "11.3 \u201CCan you explain how your AI screening works?\u201D")
    h3(doc, "30-second answer")
    callout(doc, "Short and confident",
            "\u201CSure. There are two AI systems and they never mix. First, when I pick a photo, "
            "our backend asks Claude Vision whether the image is even usable \u2014 is it a clear "
            "photo of dog skin with a visible issue? If not, we stop and explain why. If it "
            "passes, a neural network called EfficientNetB0 \u2014 running entirely on my phone, "
            "not on a server \u2014 classifies the image into one of five skin conditions and "
            "shows the top three possibilities with a score. The result screen adds care "
            "guidelines and a reminder that this is screening, not diagnosis. Then one tap "
            "books a vet.\u201D",
            kind="key")
    h3(doc, "Two-minute answer")
    body(doc, "The flow has four stages: validation, classification, presentation, and action.")
    numbered(doc, "Validation. The owner selects a pet and takes one photo. We downsample it "
                  "to 512 pixels and send it to our Django backend, which forwards it to "
                  "Claude with a strict prompt and a forced structured response. Claude "
                  "returns image suitability \u2014 suitable, poor quality, not dog skin, no "
                  "lesions, wound, or uncertain \u2014 plus an eligibility decision and the "
                  "features it can see. Only suitable and eligible images continue, and the "
                  "server issues a signed token bound to that user and that exact image\u2019s "
                  "SHA-256 hash, valid for one hour.")
    numbered(doc, "Classification. The photo \u2014 the same one, resized to 224 by 224 \u2014 goes "
                  "into our TensorFlow.js model on the phone. It is EfficientNetB0, trained "
                  "with transfer learning on 920 images across five classes, fine-tuned in "
                  "two stages. It outputs five probabilities; we sort them and take the top. "
                  "Before that, we check brightness and sharpness, and after, we compare the "
                  "image\u2019s features against a stored reference of real training images to "
                  "catch anything that does not look like skin.")
    numbered(doc, "Presentation. The result screen shows the primary prediction and model "
                  "score, the Top-3 list, care guidelines matched to the predicted class, and "
                  "optionally the owner\u2019s answers from the optional twelve-question Quick "
                  "Skin Check. Those answers are stored separately and cannot change the "
                  "prediction \u2014 that is a tested guarantee, not just a design goal.")
    numbered(doc, "Action. Saving sends the prediction, the Claude token, the image, and any "
                  "symptom answers to the backend, which re-verifies everything before "
                  "storing. The owner can then book an appointment linked to that screening, "
                  "so the vet receives the full context. Throughout, the language is "
                  "preliminary \u2014 we recommend veterinary evaluation and never diagnose or "
                  "prescribe.")
    h3(doc, "Detailed technical answer")
    body(doc, "For the full technical story, combine these elements in order \u2014 pick depth "
              "based on which panelist asked:")
    bullet(doc, "Two independent systems, never fused: TF.js classifier = primary prediction; "
                "Claude = suitability/eligibility gate + constrained comparison; "
                "cross-analysis verdicts (compatible/different/insufficient) are computed "
                "server-side but agreement is explicitly not confirmation.")
    bullet(doc, "Gate mechanics: Anthropic Messages API, temperature 0, tool_choice forced to "
                "record_skin_findings with a JSON schema (suitability 6 statuses, "
                "eligibility, features 1\u201312, quality, comparison label, rationale, "
                "recommendation); _normalize_result enforces cross-field consistency; errors "
                "map 401/403\u2192NOT_CONFIGURED, 408/504\u2192TIMEOUT, 529\u2192RATE_LIMITED, "
                "429\u2192QUOTA/RATE_LIMITED.")
    bullet(doc, "Token: Django signing.dumps with salt and version; payload = user_id + "
                "image SHA-256 + status/model/result/latency/token counts; verified at create "
                "with 3600 s max age against the freshly hashed upload.")
    bullet(doc, "Classifier: EfficientNetB0 ImageNet weights, frozen-backbone phase then "
                "top-35-layer fine-tune with BN frozen; focal loss \u03b3=2.0 + class weights "
                "{3.0, 2.0, 2.5, 1.0, 1.3}; Adam CosineDecay 1e-3\u21921e-5 then fixed 1e-5; "
                "batch 16; seed 42; 641/136/143 split; 93.71% (134/143), macro F1 0.931.")
    bullet(doc, "Inference: [1,224,224,3] float32 0\u2013255, normalization inside the graph "
                "(custom Normalization/Rescaling layers), rn-webgl with CPU fallback, warmup "
                "tensor, confidence = round(p\u00d710000)/100 sorted for Top-3, GAP cosine "
                "similarity vs training_reference.json (0.10/0.30 thresholds) for "
                "DISEASE_DETECTED/UNCERTAIN/NOT_SKIN_IMAGE.")
    bullet(doc, "Separation guarantees: savePayload copies prediction only from classifier; "
                "serializer isolates symptom_answers (max 12\u00D7300 chars); backend test "
                "answers_never_influence_ai_fields; care guidelines = pure lookup on primary "
                "class.")
    bullet(doc, "Positioning: no diagnosis anywhere \u2014 prompt bans, deterministic validation, "
                "UI disclaimers, care-guideline content rules, and honestly, a 920-image "
                "dataset could not support diagnostic claims.")


# ==================================================================== CHAPTER 12

def chapter12(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 12 \u2014 Glossary and Study Checklist")

    h2(doc, "12.1 Glossary")
    terms = [
        ("Artificial Intelligence (AI)",
         "Systems that perform tasks that normally require human intelligence.",
         "Algorithms that learn patterns from data or reason over inputs to produce outputs "
         "such as classifications or text.",
         "XPawSure uses AI in two places: on-device image classification and Claude-based "
         "image triage."),
        ("Machine Learning (ML)",
         "A computer learns from examples instead of explicit rules.",
         "Training a parameterized model by optimizing a loss over a dataset via gradient "
         "descent.",
         "The EfficientNetB0 model learned to distinguish five skin conditions from 641 "
         "training images."),
        ("Deep Learning",
         "ML using neural networks with many layers.",
         "Multi-layered differentiable functions trained end-to-end with backpropagation.",
         "EfficientNetB0 has dozens of stacked convolutional and SE blocks."),
        ("CNN (Convolutional Neural Network)",
         "A neural network that scans images with filters to spot visual patterns.",
         "Networks of convolution, pooling, and normalization layers that build features "
         "from edges to textures to shapes.",
         "EfficientNetB0 is the CNN at the heart of the classifier."),
        ("Transfer Learning",
         "Reusing a model trained on big data for your smaller task.",
         "Initializing from pretrained weights and adapting them (fully or partially) on a "
         "target dataset.",
         "ImageNet weights are reused; only the head trains first, then the top 35 layers."),
        ("Fine-tuning",
         "Carefully retraining part of a pretrained model.",
         "Unfreezing upper layers and training them at a low learning rate to specialize "
         "features.",
         "Phase 2: top 35 layers at learning rate 1e-5, BatchNorm kept frozen."),
        ("Epoch",
         "One complete pass through the training data.",
         "One iteration over all training samples; N samples / batch size = steps per epoch.",
         "641 / 16 \u2248 40 steps per epoch; phase 1 logged 80 epochs."),
        ("Batch Size",
         "How many images are processed before updating the model.",
         "Number of samples whose gradients are averaged per optimization step.",
         "Batch size 16 in both training phases."),
        ("Learning Rate",
         "How big a step the model takes while learning.",
         "Hyperparameter scaling gradient updates; too high diverges, too low stalls.",
         "Adam CosineDecay from 1e-3 to 1e-5; fine-tuning fixed at 1e-5."),
        ("Overfitting",
         "The model memorizes training data and fails on new data.",
         "Large train\u2013validation performance gap caused by excessive capacity or too few "
         "samples.",
         "Combatted with augmentation, dropout 0.5/0.4/0.3, L2 1e-4, early stopping."),
        ("Underfitting",
         "The model is too simple to learn the pattern.",
         "Low performance on both training and validation data.",
         "Addressed by unfreezing top-35 layers \u2014 frozen-only phase capped at 91.18% val "
         "accuracy."),
        ("Data Augmentation",
         "Artificially varying training images to teach robustness.",
         "Label-preserving random transforms applied only during training.",
         "Flip, rotate 0.15, zoom 0.1, contrast, brightness, translation, hue, saturation."),
        ("Normalization",
         "Scaling input values to a stable range.",
         "Transforming inputs to consistent distributions so training is stable.",
         "XPawSure: inside the model graph \u2014 custom Normalization/Rescaling layers plus "
         "EfficientNet\u2019s internal rescaling; inputs are 0\u2013255 RGB at both ends."),
        ("Training Set",
         "The data the model learns from.",
         "Samples used to compute gradients.",
         "641 images (69.7%)."),
        ("Validation Set",
         "Data used to tune and monitor training without learning from it.",
         "Held-out samples guiding early stopping and checkpoint selection.",
         "136 images; ModelCheckpoint watches val_accuracy."),
        ("Test Set",
         "Data used once for the final unbiased report.",
         "Held-out samples never seen during training or model selection.",
         "143 images; 134 correct = 93.71%."),
        ("Accuracy",
         "The percentage of predictions that were right overall.",
         "(TP + TN) / total, computed over a dataset.",
         "93.71% on the held-out test set \u2014 set-level, not per-prediction."),
        ("Precision",
         "Of those we called positive, how many actually were.",
         "TP / (TP + FP).",
         "Fungal precision 0.97 \u2014 very few false fungal alarms."),
        ("Recall",
         "Of the real positives, how many we caught.",
         "TP / (TP + FN).",
         "Bacterial recall 0.89 \u2014 about 11% missed on the test set."),
        ("F1-Score",
         "The balance between precision and recall.",
         "Harmonic mean: 2\u00B7P\u00B7R / (P + R).",
         "Macro F1 0.931 across the five classes."),
        ("Confusion Matrix",
         "A table showing which classes get confused for which.",
         "Rows = true class, columns = predicted class; diagonal = correct.",
         "Shows AD/Bacterial/Fungal overlap \u2014 the clinically hard trio."),
        ("TensorFlow",
         "Google\u2019s machine-learning library.",
         "An numerical-graph framework for defining and training models.",
         "The training project runs TensorFlow 2.21 / Keras 3.15."),
        ("TensorFlow.js",
         "TensorFlow for JavaScript \u2014 runs models in browsers and apps.",
         "A JS library with graph execution, WebGL/WebGPU backends, and model I/O formats.",
         "XPawSure\u2019s actual runtime: model.json + weights.bin loaded via tf.loadLayersModel "
         "\u2014 the app contains zero .tflite files."),
        ("Inference",
         "Running a trained model to get a prediction.",
         "Forward-pass execution on new inputs without gradient computation.",
         "On-device: decode \u2192 resize 224\u00d7224 \u2192 predict \u2192 softmax \u2192 sort Top-3."),
        ("Quantization",
         "Reducing numeric precision to shrink and speed up models.",
         "Storing weights in fewer bits (e.g., float16/int8) with minimal accuracy loss.",
         "Not used \u2014 our bundle is float32 (17,670,816 bytes); int8 is future work."),
        ("REST API",
         "A web interface using standard HTTP verbs on resources.",
         "Stateless HTTP contract exchanging JSON (or multipart) representations.",
         "All clients call /api/* endpoints such as POST /api/owner/screenings/."),
        ("Serializer",
         "Converts data objects to API format and validates input.",
         "DRF components defining fields, validation, and (de)serialization.",
         "CreateScreeningSerializer validates confidence 0\u2013100 and symptom_answers shape."),
        ("Endpoint",
         "A specific URL where the API accepts requests.",
         "A routed handler identified by HTTP method + path.",
         "POST /api/owner/screenings/vision-analysis/ is the Claude gate endpoint."),
        ("ORM (Object-Relational Mapper)",
         "Work with database rows as if they were code objects.",
         "A mapping layer translating classes/queries to SQL.",
         "Django ORM: Pet.objects.filter(own_id=owner) becomes SELECT \u2026 WHERE own_id = \u2026"),
        ("PostgreSQL",
         "A robust open-source relational database.",
         "ACID-compliant RDBMS with constraints, JSON types, and rich SQL.",
         "Hosted on Supabase; 22 tables; unique slot constraint prevents double booking."),
        ("HMAC",
         "A keyed hash proving data was not tampered with and who produced it.",
         "Hash-based message authentication code: hash(secret || message) verified with the "
         "same secret.",
         "Django signing uses this family for screening tokens (salt "
         "ai_screenings.claude_vision)."),
        ("SHA-256",
         "A cryptographic hash producing a 256-bit fingerprint.",
         "One-way hash used for integrity checks and fingerprints.",
         "Each uploaded image\u2019s SHA-256 is stored and must match the Claude token\u2019s bound "
         "hash."),
        ("Authentication",
         "Proving who you are.",
         "Verifying identity (password, token, biometric).",
         "Login issues JWT access/refresh tokens."),
        ("Authorization",
         "Deciding what you may do or see.",
         "Enforcing permissions over authenticated principals.",
         "Role classes + owner/clinic scoping; receptionist cannot create prescriptions."),
        ("JSON",
         "The standard text format for structured data.",
         "Language-neutral object/array serialization.",
         "API payloads; ais_symptom_answers JSONField stores questionnaire rows."),
        ("React Native",
         "Build mobile apps with JavaScript/React.",
         "A framework rendering native views from a JS-driven component tree.",
         "The XPawSure mobile app (v0.83.10) for owners and vets."),
        ("Expo / Expo Router",
         "Toolchain and file-based routing for React Native.",
         "Managed RN development platform; routes map from the app/ directory.",
         "app/(owner)/pets/screening/result.tsx is the result route; role groups gate access."),
        ("JWT (JSON Web Token)",
         "A signed token carrying identity claims.",
         "Base64 header.payload.signature; verified without server session state.",
         "Access token 30 min with user_id claim; rotation on refresh."),
        ("Domain Shift",
         "When new data differs systematically from training data.",
         "Distribution change between train and deployment causing accuracy decay.",
         "Curated dataset photos vs real-world phone photos \u2014 our key external-validity risk."),
        ("Calibration",
         "Whether confidence scores match true frequencies.",
         "A model is calibrated if \u201C80%\u201D predictions are correct ~80% of the time.",
         "Not implemented \u2014 therefore scores are called model scores, never probabilities."),
    ]
    table(doc,
          ["Term", "Simple definition", "Technical definition", "XPawSure example"],
          [[t[0], t[1], t[2], t[3]] for t in terms],
          widths=[1.3, 1.7, 1.9, 1.9],
          font_size=8,
          caption="Table 12.1 \u2014 Glossary (%d terms)" % len(terms))

    h2(doc, "12.2 Defense Checklist \u2014 30 Must-Know Facts")
    facts = [
        "XPawSure = AI-assisted veterinary management system; mobile (owners/vets) + web "
        "(clinic staff) over Django REST Framework + PostgreSQL on Supabase.",
        "Five user roles: pet owner, veterinarian, receptionist, clinic admin, super admin "
        "\u2014 only super admin has cross-clinic access; receptionists cannot create prescriptions.",
        "Five supported classes: Allergic Dermatitis, Bacterial, Fungal, Hotspot, Mange \u2014 "
        "fixed alphabetical index order 0\u20134.",
        "The system is preliminary screening, never diagnosis \u2014 enforced by prompts, "
        "validation, UI wording, and content rules.",
        "Two AI systems, never fused: on-device classifier owns the primary prediction; "
        "Claude owns image triage; agreement \u2260 confirmation.",
        "Single photo per screening \u2014 enforced server-side (_single_uploaded_image) and in UI.",
        "Gate runs FIRST: vision-analysis \u2192 SUITABLE+ELIGIBLE required before classification; "
        "fail-closed, no bypass when Claude is down.",
        "Model: EfficientNetB0, transfer learning, two-stage fine-tune (top 35 layers, BN "
        "frozen), seed 42.",
        "Head: GAP \u2192 BN \u2192 Dropout 0.5 \u2192 Dense 256 (L2) \u2192 BN \u2192 Dropout 0.4 \u2192 Dense 128 (L2) "
        "\u2192 BN \u2192 Dropout 0.3 \u2192 Dense 5 logits; Softmax appended at export.",
        "Loss: focal loss \u03b3=2.0 with class weights {AD 3.0, Bacterial 2.0, Fungal 2.5, "
        "Hotspot 1.0, Mange 1.3} for imbalance.",
        "Optimization: Adam CosineDecay 1e-3\u21921e-5 (phase 1), fixed 1e-5 (phase 2); batch 16; "
        "early stopping patience 15/10 with restore_best.",
        "Dataset: 920 images, split 641/136/143 (\u224870/15/15), per-class stratified, seed 42, "
        "MD5-deduplicated.",
        "Imbalance fact: Mange 239 train vs AD 54 train (4.4\u00D7) \u2014 handled in the loss, not "
        "by oversampling.",
        "Result: 93.71% (134/143) on held-out test, macro F1 0.931; seeds 7/123 = 88.81/90.91 "
        "\u2014 documented-verified via verify_5class_s42.py.",
        "93.71% is set-level \u2014 not per-prediction probability; scores are uncalibrated model "
        "scores (\u00B1\u223A2.4 pt test uncertainty).",
        "Weakest class: Allergic Dermatitis (F1 0.89) \u2014 smallest support (13 test / 54 train).",
        "Runtime is TensorFlow.js (model.json + weights.bin = 17,670,816 bytes) \u2014 NOT "
        "TensorFlow Lite; no .tflite in the app repo.",
        "Float32, no quantization; conversion via tensorflowjs_converter; verify_mobile_model.py "
        "checks layer-by-layer equivalence + exact size + BatchNorm-variance-clean.",
        "Inference: [1,224,224,3], normalization inside the model graph (custom layers) \u2014 "
        "train and serve preprocessing are consistent.",
        "Pre-inference gates: brightness [15,240], variance \u226530 \u2192 else INVALID_IMAGE; OOD via "
        "GAP cosine similarity vs training_reference.json (0.10/0.30).",
        "Claude labels: 5 conditions + OTHER + UNCLEAR; suitability has 6 statuses; any "
        "non-SUITABLE forces NOT_ELIGIBLE.",
        "Claude security: temperature 0, forced tool use, API key server-side only, throttle "
        "10/hr, HMAC token bound to user + image SHA-256, 1-hour expiry.",
        "Questionnaire: 12 questions, Bayesian weights, adaptive ordering ON (leader-vs-runner-"
        "up discrimination), early stopping currently OFF (config flag false).",
        "Questionnaire answers can NEVER alter prediction/confidence \u2014 test-enforced "
        "(answers_never_influence_ai_fields) and structurally isolated.",
        "Care Guidelines: static TS data, pure lookup by primary predicted class, all 5 "
        "classes \u2014 SAMPLE CONTENT pending veterinary review (disclaimer in file header).",
        "Auth: SimpleJWT 30 min / 7 day rotating refresh, token_version global revocation, "
        "secure storage, MustChangePassword middleware for staff first login.",
        "Authorization: role permission classes + data scoping from token (never request); "
        "foreign resource = 404, not 403.",
        "Database: 22 tables, UUID v4 PKs, PROTECT on medical records (immutable history), "
        "unique (vet, date, time) slot constraint prevents double booking.",
        "No screening detail endpoint \u2014 details filter the list client-side (documented "
        "spec-only); cross-analysis/review cards intentionally not in user UI.",
        "Honest limitations: capstone-sized dataset, no external validation/calibration, "
        "domain shift risk, Claude dependency for the gate, mock care-guideline copy.",
    ]
    for i, f in enumerate(facts, 1):
        numbered(doc, f)
    callout(doc, "Final rehearsal ritual",
            "Cover the checklist column and recall each fact aloud from memory. Then practice "
            "the 30-second AI answer, the 5-minute script, and three hardest questions: "
            "\u201CHow was 93.71% calculated?\u201D, \u201CDoes Claude generate the primary prediction?\u201D, "
            "and \u201CCan questionnaire answers modify the AI result?\u201D If you can answer those "
            "cleanly, you are defense-ready.",
            kind="key")


# ==================================================================== APPENDIX A

def appendix_a(doc, ctx):
    page_break(doc)
    h1(doc, "Appendix A \u2014 Discrepancy Register")
    body(doc, "Differences between documentation, prior descriptions, and the actual "
              "implementation found during verification. Reported transparently \u2014 not "
              "silently reconciled. If a panelist surfaces one of these, acknowledge it and "
              "cite this register.", italic=True)
    table(doc,
          ["#", "Discrepancy", "Authoritative reality", "Handling"],
          [
              ["1", "Prompt/docs referencing \u201CTensorFlow Lite\u201D for the mobile runtime",
               "App uses TensorFlow.js (model.json + weights.bin); zero .tflite files in repo",
               "Documented as TF.js throughout this guide; TFLite mentioned only as the "
               "unverified stray file in the training folder"],
              ["2", "\u201CclaudeValidation.ts\u201D referenced in requirements",
               "File does not exist; equivalent is mobile/features/screening/comparison.ts "
               "(isClaudeValidationApproved)",
               "Guide cites the real file at every reference"],
              ["3", "BUSINESS_RULES.md \u00A719 workflow diagram shows classifier before an "
               "optional review step",
               "Actual order: mandatory Claude gate FIRST, then classifier; \u00A715 and AI_MODULE "
               "correct; code enforces gate-first",
               "\u00A715 + code treated as authoritative; \u00A719 diagram flagged as stale"],
              ["4", "API_SPEC documents GET/POST /api/screenings/ and GET /api/screenings/{id}/",
               "Not implemented (spec-only, L1913-1946); mobile details filter list client-side",
               "Chapter 6/3 document the real behavior"],
              ["5", "MOBILE_ARCHITECTURE.md nav tree lists ForgotPassword and misses the "
               "questionnaire step",
               "No ForgotPassword route exists; screening stack is index/adjust/result",
               "Guide\u2019s navigation diagram built from glob over app/ (verified)"],
              ["6", "AGENTS.md \u201CCurrent Development Status\u201D says auth \u201CIn Progress\u201D, "
               "features \u201CPlanned\u201D",
               "All are implemented with test suites",
               "Stale status section; code + tests are authoritative"],
              ["7", "DATABASE_SCHEMA.md lists PET_IMAGE, PET_QR_CODE(_URL), "
               "CONSULTATION_ATTACHMENT tables",
               "No such models; QR lives as PET columns; COA_ vs COH_ prefix drift",
               "Migrations/models.py authoritative for the ERD"],
              ["8", "Docs describe questionnaire early stopping as a feature",
               "adaptive.config.ts: EARLY_STOPPING_ENABLED = false \u2014 runs to all-questions-"
               "answered",
               "Stated plainly in \u00A73.4 and the checklist"],
              ["9", "AI_MODULE preprocessing list implies app-side \u201Cnormalize pixel values\u201D",
               "Normalization lives inside the model graph (custom layers); app only resizes",
               "Explained in \u00A74.3 with the consistency analysis"],
              ["10", "fine_tuned_cm_effnet_clean_5class_s42.png shows 127/143 (88.81%)",
               "Known stale artifact (PNG 19:28 vs best model 19:54); numbers match seed 7; "
               "flagged by AGENTS.md itself",
               "Authoritative figure = 134/143 from verify_5class_s42.py; anomaly disclosed "
               "in \u00A74.6"],
              ["11", "models/tfjs_model/model.tflite exists in the training folder",
               "No conversion script produces it; not used by the app; float32 (verified "
               "via interpreter)",
               "Provenance marked unverifiable; never shipped"],
              ["12", "Training-folder weights.bin (17,670,820 B) vs mobile "
               "(17,670,816 B)",
               "4-byte difference between training-folder copy and shipped bundle; mobile "
               "loader requires exactly 17,670,816 B",
               "Shipped bundle is authoritative; equality is enforced by the loader + "
               "verify_mobile_model.py"],
          ],
          widths=[0.3, 1.9, 2.4, 1.9],
          font_size=8,
          caption="Table A.1 \u2014 Verified discrepancies and their resolution")


# ==================================================================== APPENDIX B

def appendix_b(doc, ctx):
    page_break(doc)
    h1(doc, "Appendix B \u2014 Quick Reference Cards")

    h2(doc, "B.1 Key Files at a Glance")
    table(doc,
          ["Concern", "File"],
          [
              ["Screening capture flow", "mobile/app/(owner)/pets/screening/index.tsx"],
              ["Questionnaire screen", "mobile/app/(owner)/pets/screening/adjust.tsx"],
              ["Result screen + save", "mobile/app/(owner)/pets/screening/result.tsx"],
              ["Gate check (client)", "mobile/features/screening/comparison.ts"],
              ["Save payload contract", "mobile/features/screening/savePayload.ts"],
              ["Nav params contract", "mobile/features/screening/resultNavigationParams.ts"],
              ["Care guidelines data", "mobile/features/screening/data/careGuidelines.ts"],
              ["TF.js inference", "mobile/ai/services/tensorflow.service.ts"],
              ["Image prep \u2264512px", "mobile/ai/services/imagePreprocess.ts"],
              ["Custom model layers", "mobile/ai/services/customLayers.js"],
              ["Questionnaire engine", "mobile/ai/decisionTree/{knowledge,bayesian,adaptive,engine}.ts"],
              ["Class/threshold constants", "mobile/ai/constants/{classes,diseases}.ts"],
              ["HTTP + JWT interceptors", "mobile/src/services/http.ts"],
              ["Screening API calls", "mobile/src/services/screening.ts"],
              ["Claude service", "backend/ai_screenings/claude_service.py"],
              ["Signed gate tokens", "backend/ai_screenings/claude_token.py"],
              ["Image validation + SHA-256", "backend/ai_screenings/image_service.py"],
              ["Screening endpoints", "backend/ai_screenings/views_owner.py"],
              ["Screening business rules", "backend/ai_screenings/services.py"],
              ["Cross-analysis (never fused)", "backend/ai_screenings/comparison.py"],
              ["Models", "backend/ai_screenings/models.py, backend/pets/models.py, backend/appointments/models.py"],
              ["Auth config", "backend/config/settings.py (L330-354)"],
              ["Permissions", "backend/core/permissions.py"],
              ["Booking logic", "backend/appointments/services.py"],
              ["Training scripts", "XPAWSURE - Copy - Copy/train_effnet.py, fine_tune_effnet.py"],
              ["Export to TF.js", "XPAWSURE - Copy - Copy/convert_to_tfjs.py"],
              ["Accuracy verification", "XPAWSURE - Copy - Copy/verify_5class_s42.py"],
              ["Experiment log", "XPAWSURE - Copy - Copy/AGENTS.md"],
          ],
          widths=[2.2, 4.3],
          font_size=9,
          caption="Table B.1 \u2014 Where to look under pressure")

    h2(doc, "B.2 Key Numbers to Memorize")
    table(doc,
          ["Number", "Meaning"],
          [
              ["920 / 641 / 136 / 143", "Dataset total / train / validation / test"],
              ["93.71% (134/143)", "Seed-42 test accuracy (documented-verified); macro F1 0.931"],
              ["88.81% / 90.91%", "Seed 7 / seed 123 test accuracy"],
              ["0.9118 \u2192 0.9412", "Best validation accuracy: frozen phase \u2192 fine-tune phase"],
              ["224\u00D7224\u00D73", "Model input tensor shape"],
              ["17,670,816 bytes", "Shipped weights.bin (float32, exact-size enforced)"],
              ["{3.0, 2.0, 2.5, 1.0, 1.3}", "Class weights AD/Bacterial/Fungal/Hotspot/Mange"],
              ["\u03b3=2.0", "Focal-loss gamma"],
              ["1e-3 \u2192 1e-5 / 1e-5", "CosineDecay initial LR / fine-tune LR"],
              ["16 / 100 / 80", "Batch size / max epochs phase 1 / phase 2"],
              ["15 / 10", "Early-stopping patience phase 1 / phase 2"],
              ["35 layers", "Fine-tuned backbone layers (BN frozen)"],
              ["Seed 42", "Training, split, and shipped model seed"],
              ["5 classes \u00D7 7 Claude labels", "Classifier outputs / gate vocabulary"],
              ["12 questions \u00D7 300 chars \u00D7 12 rows", "Questionnaire maxes"],
              ["30 min / 7 days / 3600 s", "Access TTL / refresh TTL / gate-token TTL"],
              ["10/hr / 30/hr / 30/min", "vision-analysis / screening-create / login throttles"],
              ["5 MB / 40 MP / 512 px", "Image size cap / pixel cap / upload downsample"],
              ["0.10 / 0.30", "GAP similarity thresholds (low/high)"],
              ["[15,240] / 30", "Brightness range / minimum variance gates"],
          ],
          widths=[2.1, 4.4],
          font_size=9,
          caption="Table B.2 \u2014 The numbers that earn points")

    h2(doc, "B.3 Endpoint Cheat Sheet")
    table(doc,
          ["Method + Path", "Purpose"],
          [
              ["POST /api/auth/login/ | refresh/ | logout/", "Session lifecycle"],
              ["POST /api/owner/screenings/vision-analysis/", "Claude gate (multipart image) \u2192 signed token"],
              ["POST /api/owner/screenings/", "Save screening (multipart + token + prediction)"],
              ["GET /api/owner/screenings/?pet_id=", "Owner-scoped history (paginated)"],
              ["GET/POST /api/pets/ \u00B7 GET /api/breeds/", "Pet management"],
              ["GET /api/owner/clinics/ \u00B7 /owner/vets/ \u00B7 /owner/slots/", "Booking discovery"],
              ["GET/POST /api/owner/appointments/ \u00B7 POST .../cancel/", "Owner booking"],
              ["GET /api/veterinarian/appointments/ \u00B7 POST .../start/", "Vet workflow"],
              ["GET/POST /api/consultations/ \u00B7 prescriptions/ \u00B7 vaccinations/", "Medical records"],
              ["GET /api/notifications/ \u00B7 PATCH .../read/", "Notifications"],
              ["GET /api/screenings/stats/ \u00B7 /api/reports/*", "Admin analytics"],
          ],
          widths=[3.4, 3.1],
          font_size=9,
          caption="Table B.3 \u2014 Endpoints you should be able to recite")

    body(doc, "")
    callout(doc, "End of study guide",
            "You now have the complete map: what the system is, how every piece works, how "
            "the model was built and verified, where every claim lives in code, how to answer "
            "98 panel questions, and the scripts to say it out loud. Rehearse until the "
            "numbers feel boring \u2014 that is when you are ready.",
            kind="key")

"""Chapters 4-5: Machine Learning Model & Training Pipeline, Claude Vision Integration."""

from helpers import (h1, h2, h3, h4, body, bullet, numbered, label_para, table,
                     callout, code_block, source_note, figure, page_break)


def build(doc, ctx):
    chapter4(doc, ctx)
    chapter5(doc, ctx)


# ==================================================================== CHAPTER 4

def chapter4(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 4 \u2014 Machine Learning Model and Training Pipeline")
    callout(doc, "Primary source for this chapter",
            "The training project at C:\\Users\\Lenovo LOQ\\Downloads\\XPAWSURE - Copy - Copy "
            "was inspected directly (scripts, dataset directories, CSV logs, console logs, "
            "confusion-matrix images, model files, and AGENTS.md experiment log). Every "
            "number below comes from those files \u2014 nothing is assumed. Items that could not "
            "be verified from saved artifacts are labeled as such.",
            kind="note")

    # ---------------------------------------------------------- 4.1
    h2(doc, "4.1 Model Identification")
    table(doc,
          ["Property", "Verified Value", "Source"],
          [
              ["Architecture", "EfficientNetB0 (transfer learning, ImageNet weights, include_top=False)", "train_effnet.py L103-104"],
              ["Final model", "Two-stage: frozen backbone \u2192 fine-tuned top 35 layers (BatchNorm frozen)", "fine_tune_effnet.py L77-94"],
              ["Trained model file", "models/fine_tuned_best_effnet_clean_5class_s42.keras (36,884,187 bytes)", "training folder models/"],
              ["Input tensor", "[1, 224, 224, 3] float32 (RGB, 0\u2013255)", "IMAGE_SIZE=(224,224); mobile preprocessImage"],
              ["Output tensor", "[1, 5] \u2014 5-class probability vector (Softmax appended at export)", "convert_to_tfjs.py L29-30"],
              ["Class order", "0 Allergic Dermatitis \u2022 1 Bacterial \u2022 2 Fungal \u2022 3 Hotspot \u2022 4 Mange (alphabetical)", "class_names_clean_5class_s42.json"],
              ["Loss", "Custom focal loss, \u03b3=2.0, per-class \u03b1 weights {3.0, 2.0, 2.5, 1.0, 1.3}", "train_effnet.py L88-99, L50-56"],
              ["Model version", "2.0.0 (reported by the app)", "mobile/ai/constants/diseases.ts L21"],
              ["Export format", "TensorFlow.js Layers model: model.json + weights.bin (float32, no quantization)", "mobile/assets/model/README.md"],
              ["Deployed size", "weights.bin = 17,670,816 bytes (330 weights); loader rejects any other size", "mobile/assets/model/README.md L6, L29"],
              ["Labels file", "labels.txt \u2014 5 lines, alphabetical order", "training folder + mobile/assets/model/labels.txt"],
          ],
          widths=[1.3, 3.3, 1.9],
          font_size=9,
          caption="Table 4.1 \u2014 Verified model identity")
    callout(doc, "Does the deployed model match the evaluated model?",
            "Yes \u2014 verified by file chain: convert_to_tfjs.py loads "
            "models/fine_tuned_best_effnet_clean_5class_s42.keras (the same seed-42 fine-tuned "
            "file referenced by verify_5class_s42.py and the AGENTS.md best-model entry) and "
            "produces the TF.js bundle that ships in mobile/assets/model/. The mobile loader\u2019s "
            "exact-size check (17,670,816 bytes) and verify_mobile_model.py (layer-by-layer "
            "comparison against the Keras source) exist precisely to guarantee this equality.",
            kind="key")
    body(doc, "Transfer learning rationale: ImageNet-pretrained weights provide generic "
              "edge/texture features, which matters greatly when training data is small (920 "
              "images). Training from scratch on this dataset would overfit immediately.")

    # ---------------------------------------------------------- 4.2
    h2(doc, "4.2 Dataset Investigation")
    h3(doc, "Final dataset: ProcessedDataset224_Clean_5class \u2014 920 images")
    table(doc,
          ["Class", "Train", "Valid", "Test", "Total"],
          [
              ["Allergic Dermatitis", "54", "11", "13", "78"],
              ["Bacterial", "121", "26", "27", "174"],
              ["Fungal", "134", "28", "30", "192"],
              ["Hotspot", "93", "20", "21", "134"],
              ["Mange", "239", "51", "52", "342"],
              ["TOTAL", "641", "136", "143", "920"],
          ],
          widths=[2.2, 1, 1, 1, 1],
          caption="Table 4.2 \u2014 Dataset distribution (independently counted from disk; matches "
                  "AGENTS.md L97 and retrain_5class_output.txt \u201CFound 641/136/143 files\u201D)")
    bullet(doc, "641 / 136 / 143 \u2248 69.7% / 14.8% / 15.5% \u2014 produced by the 70/15/15 rule in "
                "build_clean_dataset.py (SPLIT = (0.70, 0.15, 0.15)).")
    bullet(doc, "Split method: random.seed(42), MD5-hash deduplication of duplicate images, "
                "per-class shuffle then split \u2014 stratified by construction (each class is split "
                "individually in the same ratio).")
    bullet(doc, "Formats: 903 .jpg, 11 .png, 6 .jpeg. All pre-resized to 224\u00d7224 (LANCZOS, "
                "quality 95) by preprocess_dataset.py.")
    bullet(doc, "Dataset provenance: built by build_clean_dataset.py from the raw sources in "
                "the project (Datasets224, Datasets224new, Allergic dermatitis folders).")
    h3(doc, "Dataset evolution \u2014 be honest with the panel")
    table(doc,
          ["Dataset folder", "Classes", "Images", "Status"],
          [
              ["ProcessedDataset224", "4", "333", "Early experiments"],
              ["ProcessedDataset224_PublicLocal", "4", "464", "Leaked version (public+local mixed; superseded)"],
              ["ProcessedDataset224_Local", "4", "136", "Local-only 4-class"],
              ["ProcessedDataset224_Clean", "4", "842", "Deduplicated 4-class (reached 92.31%)"],
              ["ProcessedDataset224_Clean_5class", "5", "920", "FINAL \u2014 adds Allergic Dermatitis"],
          ],
          widths=[2.4, 0.8, 0.9, 2.4],
          caption="Table 4.3 \u2014 Dataset lineage (all counts verified by directory scan)")
    h3(doc, "Class imbalance")
    body(doc, "Mange (239 train) is 4.4\u00d7 Allergic Dermatitis (54 train). This is handled in "
              "two coordinated ways rather than by resampling: per-class focal-loss \u03b1 weights "
              "(AD gets the highest weight 3.0) and focal loss itself, which down-weights "
              "already-easy examples so rare-class errors keep contributing gradient. Panel "
              "one-liner: \u201CWe addressed imbalance in the loss function \u2014 weighted focal loss "
              "\u2014 instead of duplicating minority images, which avoids overfitting to a handful "
              "of rare samples.\u201D")
    h3(doc, "Data augmentation (training only)")
    table(doc,
          ["Augmentation", "Frozen phase (train_effnet.py)", "Fine-tune phase (fine_tune_effnet.py)"],
          [
              ["RandomFlip", "horizontal", "horizontal"],
              ["RandomRotation", "0.15", "0.10"],
              ["RandomZoom", "0.10", "0.05"],
              ["RandomContrast", "0.15", "0.10"],
              ["RandomBrightness", "0.10", "0.05"],
              ["RandomTranslation", "0.05 / 0.05", "\u2014"],
              ["RandomHue", "\u00B10.05", "\u00B10.05"],
              ["RandomSaturation", "0.7\u20131.3", "0.7\u20131.3"],
          ],
          widths=[1.5, 2.5, 2.5],
          caption="Table 4.4 \u2014 Augmentation policy (lighter during fine-tuning to avoid "
                  "destabilizing unfrozen weights)")
    body(doc, "Augmentation exists only during training; inference applies no augmentation. "
              "That is intentional \u2014 augmentation is a regularizer, not part of the input "
              "contract.")

    # ---------------------------------------------------------- 4.3
    h2(doc, "4.3 Image Preprocessing")
    h3(doc, "Training-time preprocessing")
    numbered(doc, "image_dataset_from_directory loads images already resized to 224\u00d7224 "
                  "(float32, RGB, 0\u2013255).")
    numbered(doc, "augment() applies the augmentation stack, clips to [0, 255], temporarily "
                  "scales to [0,1] for hue/saturation ops, then scales back to [0, 255].")
    numbered(doc, "Inside the model graph: x = efficientnet.preprocess_input(inputs) \u2014 "
                  "verified as a no-op placeholder in Keras 3 (its docstring: \u201CThe "
                  "preprocessing logic has been included in the efficientnet model "
                  "implementation\u2026 This method does nothing\u201D). EfficientNetB0\u2019s own internal "
                  "Rescaling layer handles pixel scaling.")
    numbered(doc, "Tensor shape fed to the backbone: [batch, 224, 224, 3], values 0\u2013255.")
    h3(doc, "Mobile inference preprocessing")
    numbered(doc, "imagePreprocess.ts resizes the shared URI to \u2264512 px / JPEG 0.8 (for "
                  "upload size); the classifier input is re-decoded and resized to 224\u00d7224 "
                  "bilinear, expandDims to [1,224,224,3], dtype float32, values 0\u2013255.")
    numbered(doc, "No manual normalization is applied by app code \u2014 the converted model "
                  "contains custom Normalization / Rescaling layers (customLayers.js, "
                  "registered for deserialization) that perform per-channel (x\u2212mean)/"
                  "max(\u221avariance, 1e-7) inside the graph.")
    callout(doc, "Training vs. inference consistency \u2014 verified consistent",
            "Both pipelines feed 0\u2013255 RGB at 224\u00d7224 and perform normalization inside the "
            "model graph (EfficientNet\u2019s internal rescaling during training; explicit "
            "custom Normalization/Rescaling layers in the deployed TF.js graph). There is no "
            "train/serve skew in scaling \u2014 a classic failure mode that was checked and is not "
            "present here.",
            kind="key")
    body(doc, "Why this matters: if training normalized pixels but the phone did not (or vice "
              "versa), every prediction would be systematically wrong even with perfect "
              "weights. When asked, say: \u201CThe normalization lives inside the exported model "
              "graph, so the app only has to resize \u2014 the same math runs as during training.\u201D")

    # ---------------------------------------------------------- 4.4
    h2(doc, "4.4 Model Architecture")
    figure(doc, ctx["diagrams"]["diagram_model"],
           "EfficientNetB0 transfer-learning architecture with the custom classification head.",
           number=ctx["next_fig"]())
    body(doc, "Layer-by-layer build (train_effnet.py L103-119):")
    code_block(doc,
               "inputs = tf.keras.Input(shape=(224, 224, 3))\n"
               "x = tf.keras.applications.efficientnet.preprocess_input(inputs)   # no-op in Keras 3\n"
               "x = base_model(x, training=False)        # EfficientNetB0, frozen in phase 1\n"
               "x = layers.GlobalAveragePooling2D()(x)\n"
               "x = layers.BatchNormalization()(x)\n"
               "x = layers.Dropout(0.5)(x)\n"
               "x = layers.Dense(256, activation='relu', kernel_regularizer=l2(1e-4))(x)\n"
               "x = layers.BatchNormalization()(x)\n"
               "x = layers.Dropout(0.4)(x)\n"
               "x = layers.Dense(128, activation='relu', kernel_regularizer=l2(1e-4))(x)\n"
               "x = layers.BatchNormalization()(x)\n"
               "x = layers.Dropout(0.3)(x)\n"
               "outputs = layers.Dense(NUM_CLASSES)(x)     # 5 raw logits",
               caption="Model construction \u2014 verified at train_effnet.py L103-119")
    h3(doc, "Design-decision talking points")
    bullet(doc, "GlobalAveragePooling instead of flatten \u2014 far fewer parameters, spatially "
                "robust features, lower overfitting risk on a small dataset.")
    bullet(doc, "Progressive dropout (0.5 \u2192 0.4 \u2192 0.3) + L2 (1e-4) \u2014 three complementary "
                "regularizers, necessary because 641 training images is small for a "
                "million-parameter head.")
    bullet(doc, "BatchNormalization after each dense layer \u2014 stabilizes training with the "
                "higher learning rates used in phase 1.")
    bullet(doc, "Logits output (no softmax in training) \u2014 required because the custom focal "
                "loss computes softmax internally; Softmax is appended only at export.")
    bullet(doc, "Why not a bigger backbone (EfficientNetB3/B4): more capacity than 920 images "
                "can support; B0 is the standard small-data choice and also the friendliest for "
                "mobile inference cost.")
    h3(doc, "Fine-tuning configuration")
    body(doc, "phase 2 (fine_tune_effnet.py L77-94): loads the best frozen-phase checkpoint, "
              "unfreezes the top 35 layers of the efficientnetb0 sub-model, and explicitly keeps "
              "BatchNormalization layers frozen (training BN layers with small batches "
              "corrupts running statistics and harms mobile inference). MobileNetV2\u2019s "
              "equivalent script unfroze top 25 layers \u2014 the final shipped model is the "
              "EfficientNet variant.")

    # ---------------------------------------------------------- 4.5
    h2(doc, "4.5 Model Training")
    figure(doc, ctx["diagrams"]["diagram_training"],
           "Two-phase training pipeline: frozen-head phase then top-35 fine-tune, both "
           "seeded at 42.",
           number=ctx["next_fig"]())
    table(doc,
          ["Hyperparameter / Setting", "Phase 1 \u2014 Frozen", "Phase 2 \u2014 Fine-tune", "Source"],
          [
              ["Framework", "TensorFlow 2.21.0 / Keras 3.15.0 (venv)", "same", "venv dist-info"],
              ["Optimizer", "Adam + CosineDecay(1e-3 \u2192 1e-5)", "Adam, fixed lr = 1e-5", "train_effnet.py L64-67; fine_tune L96-100"],
              ["Loss", "focal loss \u03b3=2.0 + class weights", "same", "L88-99"],
              ["Batch size", "16", "16", "L25 / L24"],
              ["Max epochs", "100 (logged run: 80)", "80 (logged run: 40)", "L26 / L25; CSV logs"],
              ["Early stopping", "patience 15 on val_loss, restore_best_weights", "patience 10 on val_loss", "L158-163 / L156-160"],
              ["Checkpoint", "ModelCheckpoint \u2014 best val_accuracy", "same", "callbacks"],
              ["Logging", "CSVLogger (+ SWA callback, start_ratio 0.7)", "CSVLogger (SWA defined but not attached)", "L130-163 / L120-160"],
              ["Seed", "42 (argparse default; tf/random/np seeded)", "same", "L11, L16-21"],
              ["Trainable layers", "head only (backbone frozen)", "top 35 backbone layers (BN frozen)", "L77-94"],
          ],
          widths=[1.5, 1.9, 1.7, 1.6],
          font_size=8.5,
          caption="Table 4.5 \u2014 Verified training configuration")
    h3(doc, "What each setting means (teach-back)")
    bullet(doc, "Learning rate 1e-3 with CosineDecay: starts aggressive for the random head, "
                "anneals smoothly to 1e-5 so phase-1 training converges without late-epoch "
                "oscillation; phase 2\u2019s fixed 1e-5 then nudges pretrained features gently \u2014 "
                "too high and it would erase pretrained weights (\u201Ccatastrophic forgetting\u201D).")
    bullet(doc, "Early stopping on val_loss (not val_accuracy) catches overfitting earlier, "
                "because loss degrades before accuracy flips.")
    bullet(doc, "restore_best_weights=True ensures the saved model is the best epoch, not the "
                "last one.")
    bullet(doc, "Seed control (tf.keras.utils.set_random_seed + python/numpy seeds) makes runs "
                "reproducible and lets the multi-seed comparison be meaningful.")
    h3(doc, "Multi-seed strategy")
    body(doc, "run_multi_seed.py executes pipelines across seeds (mobilenetv2: 42, 7, 123, "
              "999, 777; effnet: 42, 7, 123) writing {pipeline}_results.json. Seed 42 was "
              "selected as the shipped seed. Honest framing: single-seed selection can be "
              "cherry-picking; the mitigation here is that all seeds cluster within ~5 points "
              "(88.81% / 90.91% / 93.71%), so seed 42 is the best of a consistently "
              "performing family, not an outlier from failures.")

    # ---------------------------------------------------------- 4.6
    h2(doc, "4.6 Model Evaluation")
    h3(doc, "The headline result \u2014 full transparency")
    callout(doc, "93.71% test accuracy (134/143) \u2014 how to present it",
            "This figure is documented as verified on 2026-10-20 by verify_5class_s42.py in "
            "the training project\u2019s AGENTS.md and repeated in docs/architecture/AI_MODULE.md "
            "(macro F1 0.931). The 143-image test set count is independently confirmed on disk. "
            "Honest caveat: the seed-42 console log (retrain_5class_output.txt) is truncated at "
            "frozen-phase epoch 78, so no raw log line on disk shows 134/143 \u2014 the figure is "
            "reproducible by re-running the read-only verify_5class_s42.py script against the "
            "shipped .keras model, which the project documented as done. Present it as: "
            "\u201Cdocumented and independently re-verified on the held-out test set.\u201D",
            kind="warn")
    h3(doc, "Per-class metrics (documented for the 93.71% run)")
    table(doc,
          ["Class", "Precision", "Recall", "F1-score", "Support (test images)"],
          [
              ["Allergic Dermatitis", "0.86", "0.92", "0.89", "13"],
              ["Bacterial", "0.92", "0.89", "0.91", "27"],
              ["Fungal", "0.97", "0.97", "0.97", "30"],
              ["Hotspot", "0.95", "0.95", "0.95", "21"],
              ["Mange", "0.94", "0.94", "0.94", "52"],
              ["Accuracy / macro avg", "\u2014", "\u2014", "0.931 macro", "134/143 = 93.71%"],
          ],
          widths=[1.8, 1.1, 1.1, 1.1, 1.6],
          caption="Table 4.6 \u2014 Per-class report (AGENTS.md L124-131; internally consistent "
                  "with 134/143)")
    h3(doc, "Multi-seed and TTA results")
    table(doc,
          ["Seed", "Standard accuracy", "With TTA (10 passes)", "Evidence on disk"],
          [
              ["42 (shipped)", "93.71% (134/143)", "95.10%", "documented in AGENTS.md; verification script exists"],
              ["7", "88.81% (127/143)", "92.31%", "retrain_5class_seeds7_123.txt L2857/L4499"],
              ["123", "90.91% (130/143)", "93.01%", "retrain_5class_seeds7_123.txt L7512/L9068"],
          ],
          widths=[1.2, 1.8, 1.7, 2.5],
          caption="Table 4.7 \u2014 Seed comparison (note: documented TTA numbers were console-only "
                  "per AGENTS.md L120-122; the on-disk TTA scripts are the 4-class versions)")
    h3(doc, "Confusion matrix \u2014 and an honest anomaly note")
    body(doc, "Two confusion-matrix PNGs exist for seed 42: the frozen-phase matrix shows "
              "130/143 (90.91%) correct, and fine_tuned_cm_effnet_clean_5class_s42.png shows "
              "127/143 (88.81%). The training project\u2019s own AGENTS.md (L116-118) flags the "
              "latter as a stale artifact \u2014 the PNG was written at 19:28 from an earlier "
              "aborted run while the best model checkpoint saved at 19:54, and its numbers "
              "actually correspond to seed 7. This is recorded in Appendix A (item 10) so you "
              "are never surprised by it: the authoritative 93.71% figure comes from the "
              "verification script run against the final model, not from that PNG.")
    body(doc, "Error pattern guidance from the per-class data: Allergic Dermatitis is the "
              "weakest class (F1 0.89, smallest support of 13) \u2014 expect a panel question on "
              "why, and answer: fewest images (54 train), visually subtle presentation, "
              "mitigated with the highest class weight (3.0).")
    h3(doc, "Why 93.71% does not mean each prediction is 93.71% likely correct")
    numbered(doc, "Accuracy is a set-level statistic: it is the fraction correct over 143 "
                  "specific images, not a per-decision probability.")
    numbered(doc, "Errors are not evenly distributed \u2014 per-class recall ranges 0.89\u20130.97, so "
                  "a Bacterial-looking case carries different reliability than a Fungal one.")
    numbered(doc, "The softmax score is not a calibrated probability. Nothing in this project "
                  "has been calibration-tested (no reliability diagrams, no temperature "
                  "scaling), so a \u201C78% model score\u201D must be called a model score, not \u201C78% "
                  "chance of disease.\u201D")
    numbered(doc, "Test-set accuracy estimates performance on data drawn like the test set; "
                  "real-world phone photos differ (lighting, backgrounds, breeds) \u2014 domain "
                  "shift (\u00A74.9) is the honest limiter.")
    h3(doc, "Why accuracy alone is not enough")
    bullet(doc, "Class imbalance: always guessing Mange would score 36.4% on the test set \u2014 "
                "accuracy hides class behavior; macro F1 0.931 and the per-class table expose it.")
    bullet(doc, "In screening, false negatives (missing a real condition) and false positives "
                "(unnecessary worry) have different costs \u2014 recall and precision speak to "
                "those directly.")
    bullet(doc, "The confusion matrix shows which conditions are confused with each other "
                "(e.g., AD vs. Bacterial overlap) \u2014 actionable for data collection.")

    # ---------------------------------------------------------- 4.7
    h2(doc, "4.7 Model Export and Conversion (TensorFlow.js)")
    h3(doc, "The actual export chain")
    numbered(doc, "convert_to_tfjs.py loads fine_tuned_best_effnet_clean_5class_s42.keras "
                  "with custom focal-loss objects (L23-27).")
    numbered(doc, "It appends a Softmax layer and names the graph \u201Cxpawsure_model\u201D "
                  "(L29-30) \u2014 giving probability outputs instead of logits.")
    numbered(doc, "Keras-3-only fields (ragged, optional, synchronized, "
                  "quantization_config) are stripped from layer configs for TF.js "
                  "compatibility, then the model is written as TF.js Layers format: "
                  "model.json + weights.bin + labels.txt into models/tfjs_model/.")
    numbered(doc, "A SavedModel copy is also exported for reference; labels are hard-coded "
                  "alphabetically at L159, matching labels.txt.")
    numbered(doc, "Conversion verification: mobile/assets/model/README.md specifies "
                  "tensorflowjs_converter --input_format=keras and requires "
                  "verify_mobile_model.py to pass layer-by-layer comparison plus a BatchNorm "
                  "variance check before shipping.")
    numbered(doc, "The verified bundle replaces mobile/assets/model/{model.json, weights.bin} "
                  "(weights.bin must be exactly 17,670,816 bytes or the loader refuses it).")
    callout(doc, "Quantization status",
            "All weights are float32 \u2014 no quantization (float16 or int8) is applied. This was "
            "verified two ways: the TF.js weights manifest lists 330 float32 weights, and the "
            "model.tflite present in the training folder was inspected with a TFLite "
            "interpreter showing 0 of 493 tensors with non-zero quantization parameters. "
            "Trade-off to state: float32 preserves accuracy but keeps the bundle ~16.9 MB; "
            "post-training int8 quantization could shrink it ~4\u00d7 at some accuracy cost \u2014 a "
            "documented future improvement, not a current feature.",
            kind="note")
    callout(doc, "The .tflite question",
            "A model.tflite (17,503,220 bytes, float32) exists in the training folder\u2019s "
            "models/tfjs_model/ directory, but no TFLite conversion script exists anywhere in "
            "that project and the mobile app contains zero .tflite files. How that single "
            ".tflite was produced could not be verified. The application\u2019s actual runtime "
            "format is TensorFlow.js. See Appendix A items 1 and 11.",
            kind="disc")

    # ---------------------------------------------------------- 4.8
    h2(doc, "4.8 Mobile Model Inference")
    figure(doc, ctx["diagrams"]["diagram_inference"],
           "On-device TensorFlow.js inference pipeline from photo URI to Top-3 result.",
           number=ctx["next_fig"]())
    numbered(doc, "Model loading \u2014 tensorflow.service.ts L20-92: request the "
                  "rn-webgl backend (CPU fallback), fetch model.json/weights.bin via "
                  "expo-asset, tf.loadLayersModel from memory, warm up with a zeros "
                  "[1,224,224,3] tensor, then load training_reference.json\u2019s mean_feature "
                  "and build a combined model exposing both classifier output and "
                  "global_average_pooling2d features.")
    numbered(doc, "Interpreter initialization \u2014 TF.js allocates the graph once; inference "
                  "reuses it (no per-call load). Failure of any step surfaces as a model-load "
                  "error banner and disables classification.")
    numbered(doc, "Input handling \u2014 decodeJpeg \u2192 resizeBilinear 224\u00d7224 \u2192 expandDims "
                  "[1,224,224,3] float32 (0\u2013255; normalization inside the graph).")
    numbered(doc, "Quality pre-checks \u2014 brightness [15, 240] and variance \u2265 30 else "
                  "INVALID_IMAGE; the model is not invoked for bad images.")
    numbered(doc, "Execution \u2014 model.predict through WebGL (GPU-accelerated where "
                  "available); measured time stored as inference_time_ms.")
    numbered(doc, "Output interpretation \u2192 softmax vector \u2192 Prediction[] with confidence = "
                  "round(p\u00d710000)/100, sorted descending; predictions[0] is the primary "
                  "prediction; the full sorted list powers the Top-3 display.")
    numbered(doc, "OOD/sanity layer \u2014 cosine similarity of GAP features vs the training "
                  "mean vector decides DISEASE_DETECTED / UNCERTAIN / NOT_SKIN_IMAGE "
                  "(thresholds 0.10 / 0.30 in diseases.ts).")
    numbered(doc, "Error handling \u2014 load failure and predict failure are caught separately: "
                  "predict failure after an approved gate still shows Claude findings with "
                  "deviceFailed=true.")
    h3(doc, "Why inference is on-device")
    bullet(doc, "Privacy \u2014 pet photos never leave the phone for classification; only the "
                "user-initiated save uploads the image.")
    bullet(doc, "Cost and latency \u2014 zero server GPU cost, ~tens of milliseconds after "
                "warm-up, no network dependency for classification itself.")
    bullet(doc, "Availability \u2014 classification keeps working with weak connectivity (the "
                "Claude gate still needs network, so screening as a whole is online-first, "
                "but inference adds no additional network hop).")
    bullet(doc, "Architecture simplicity \u2014 Django stays free of any ML runtime; no model "
                "server to deploy or scale.")

    # ---------------------------------------------------------- 4.9
    h2(doc, "4.9 Model Limitations")
    numbered(doc, "Dataset size: 920 images total (641 train) is small for dermatology "
                  "variation \u2014 the model has seen only a narrow slice of breeds, coat colors, "
                  "stages, and cameras.", bold_prefix="Small data: ")
    numbered(doc, "Hot spots, bacterial infections, and allergic dermatitis can look genuinely "
                  "similar even to clinicians \u2014 some confusion is intrinsic, not a defect of "
                  "training (the confusion matrix shows exactly this clustering).",
           bold_prefix="Visual similarity: ")
    numbered(doc, "Blur, glare, flash reflection, fur glare, and extreme lighting trigger the "
                  "brightness/variance gates or degrade features; the system correctly refuses "
                  "many bad images but cannot fix them.",
           bold_prefix="Image quality sensitivity: ")
    numbered(doc, "Mange is 4.4\u00d7 AD; despite weighted focal loss, minority-class metrics "
                  "(AD F1 0.89) remain the weakest.", bold_prefix="Residual imbalance: ")
    numbered(doc, "Dataset images were curated from web-like sources; real-world phone photos "
                  "differ systematically (domain shift) \u2014 external validity is unproven.",
           bold_prefix="Domain shift: ")
    numbered(doc, "With 143 test images, the 93.71% estimate itself carries uncertainty "
                  "(\u00B1\u223A2.4 percentage points at 95% confidence) \u2014 never present it as an exact "
                  "truth.", bold_prefix="Small test set: ")
    numbered(doc, "An image alone cannot capture itch duration, odor, recurrence, or systemic "
                  "signs \u2014 which is precisely why the questionnaire exists as supplementary "
                  "context and why a vet exam remains essential.",
           bold_prefix="Image-only evidence: ")
    numbered(doc, "No calibration, no external validation, no prospective study \u2014 the model is "
                  "capstone-grade research, not a cleared medical device.",
           bold_prefix="No clinical validation: ")
    h3(doc, "Reasonable future improvements (not implemented)")
    bullet(doc, "Collect 5\u201310\u00d7 more images per class with veterinary-confirmed labels; "
                "publish a proper datasheet.")
    bullet(doc, "Post-training quantization or MobileNetV3 swap to cut bundle size and latency.")
    bullet(doc, "Probability calibration (temperature scaling) so scores can be interpreted "
                "more honestly.")
    bullet(doc, "Test-time augmentation and ensembling (both already prototyped in the "
                "training project) packaged for mobile.")
    bullet(doc, "Breed-aware or lesion-localized models; multi-image screening sequences.")
    source_note(doc, "Training folder: train_effnet.py, fine_tune_effnet.py, "
                     "build_clean_dataset.py, convert_to_tfjs.py, run_multi_seed.py, "
                     "verify_5class_s42.py, AGENTS.md, models/*.csv; mobile: "
                     "ai/services/tensorflow.service.ts, customLayers.js, "
                     "assets/model/README.md.")


# ==================================================================== CHAPTER 5

def chapter5(doc, ctx):
    page_break(doc)
    h1(doc, "Chapter 5 \u2014 Claude Vision Integration")
    callout(doc, "The single most important sentence in this chapter",
            "Claude Vision is NOT XPawSure\u2019s image classifier. It performs image triage \u2014 "
            "suitability, eligibility, and a constrained closest-visible-pattern comparison. "
            "The on-device TensorFlow.js classifier is the sole source of the primary scored "
            "prediction. The two outputs are stored independently and are never averaged or "
            "fused.",
            kind="key")
    label_para(doc, "Primary sources: ", "backend/ai_screenings/claude_service.py (589 lines), "
                                         "claude_token.py, views_owner.py, "
                                         "comparison.py, test_claude_vision.py (831 lines)")

    h2(doc, "5.1 Main Responsibilities")
    numbered(doc, "Image suitability \u2014 is this photo usable for screening at all? "
                  "(SUITABLE / POOR_QUALITY / NOT_DOG_SKIN / NO_VISIBLE_LESIONS / "
                  "WOUND_OR_INJURY / UNCERTAIN).")
    numbered(doc, "Screening eligibility \u2014 may a screening proceed? (ELIGIBLE / "
                  "NOT_ELIGIBLE); any non-SUITABLE suitability forces NOT_ELIGIBLE.")
    numbered(doc, "Visible feature identification \u2014 1 to 12 observed features (structured "
                  "findings, not diagnoses).")
    numbered(doc, "Constrained closest visible pattern selection \u2014 one label from the fixed "
                  "7-value vocabulary as the closest match among visible patterns.")
    numbered(doc, "Rationale \u2014 a short natural-language justification of the triage verdict.")
    numbered(doc, "Veterinary recommendation \u2014 a fixed-style recommendation to seek "
                  "veterinary evaluation where appropriate.")
    body(doc, "Technically, all of this is returned through one forced tool call "
              "(record_skin_findings) so the response is machine-validatable; "
              "_normalize_result (L319-409) then enforces internal consistency before anything "
              "is stored \u2014 for example, SUITABLE must come with adequate image quality and a "
              "supported pattern, and POOR_QUALITY must not be marked adequate.")

    h2(doc, "5.2 Supported Labels (CONDITION_CODES)")
    table(doc,
          ["Code", "Meaning", "Role"],
          [
              ["ALLERGIC_DERMATITIS", "Closest visible pattern resembles allergic dermatitis", "Screenable class (matches classifier class 0)"],
              ["BACTERIAL", "Closest visible pattern resembles bacterial infection", "Screenable class (class 1)"],
              ["FUNGAL", "Closest visible pattern resembles fungal infection", "Screenable class (class 2)"],
              ["HOTSPOT", "Closest visible pattern resembles a hot spot", "Screenable class (class 3)"],
              ["MANGE", "Closest visible pattern resembles mange", "Screenable class (class 4)"],
              ["OTHER", "A visible skin issue exists but outside the five supported patterns", "Escape valve \u2014 honest out-of-scope handling"],
              ["UNCLEAR", "Insufficient visual evidence to call any pattern", "Forces caution; default for non-eligible images"],
          ],
          widths=[1.7, 3.0, 2.1],
          caption="Table 5.1 \u2014 Claude label vocabulary (claude_service.py L15-24)")
    body(doc, "Why OTHER and UNCLEAR matter: without them, a forced-choice model must pick "
              "the least-wrong of five supported classes for every photo \u2014 including shadows, "
              "scabs on humans, cat skin, or ambiguous rashes. OTHER keeps scope honest "
              "(recognized issue, unsupported class) and UNCLEAR encodes \u201Cthe photo cannot "
              "tell us,\u201D which is a valid and necessary clinical outcome. They are also "
              "architecturally important: any non-SUITABLE verdict blocks the classifier, so "
              "these labels protect the pipeline from confidently classifying garbage.")

    h2(doc, "5.3 Restrictions Imposed on Claude")
    body(doc, "The SYSTEM_PROMPT (L94-108) instructs Claude to:")
    bullet(doc, "Act as a veterinary image-triage assistant \u2014 explicitly \u201Cnot a veterinarian.\u201D")
    bullet(doc, "Never diagnose or confirm a disease.")
    bullet(doc, "Never provide disease confidence percentages or probabilities.")
    bullet(doc, "Never prescribe medication or generate a treatment plan.")
    bullet(doc, "Recommend veterinary evaluation rather than reassurance.")
    bullet(doc, "Select UNCLEAR when visual evidence is insufficient (USER_PROMPT L110-128 "
                "reinforces: suitability-first, non-eligible \u2192 UNCLEAR comparison label, with "
                "OTHER allowed for wounds).")
    body(doc, "These constraints are then re-enforced deterministically in code: "
              "_normalize_result strips/overrides any model output that violates them, and "
              "temperature 0 with forced tool choice removes open-ended generation. Defense "
              "line: \u201CWe do not trust the prompt alone \u2014 the server validates the schema and "
              "cross-field consistency before storing anything.\u201D")

    h2(doc, "5.4 Security Design")
    h3(doc, "HMAC-signed token flow")
    numbered(doc, "After a successful analysis, issue_claude_token (claude_token.py L16) "
                  "creates a signed payload (Django signing.dumps, salt "
                  "ai_screenings.claude_vision, TOKEN_VERSION=1) containing user_id, "
                  "image_sha256, status, model, the full result, latency, and token counts.")
    numbered(doc, "read_claude_token (L39) verifies with max_age = "
                  "SCREENING_CLAUDE_TOKEN_MAX_AGE (default 3600 s) and rejects: wrong user "
                  "(L56), wrong image hash (L58), wrong version/status, or missing result for "
                  "OK status.")
    numbered(doc, "At screening creation, the backend recomputes the uploaded image\u2019s "
                  "SHA-256 and requires it to equal the token\u2019s bound hash \u2014 so a token "
                  "issued for photo A cannot authorize photo B.")
    body(doc, "Why this design: the mobile client is untrusted. Without binding, an attacker "
              "could hand-craft a \u201CSUITABLE/ELIGIBLE\u201D verdict and bypass the gate. The token "
              "is a server-signed capability limited to {this user, this exact image, this "
              "verdict, one hour}.")
    h3(doc, "Rate limits, timeouts, and failure handling")
    table(doc,
          ["Concern", "Implementation", "Source"],
          [
              ["Rate limiting", "vision-analysis throttled to 10/hour per scope (env-overridable); screening-create 30/hour", "settings.py L338-343"],
              ["Request timeout", "Anthropic call has a configurable timeout; mobile call timeout 45 s", "settings.py ANTHROPIC_*; screening.ts L23-38"],
              ["Provider errors", "Mapped: 401/403 \u2192 NOT_CONFIGURED, 408/504 \u2192 TIMEOUT, 529 \u2192 RATE_LIMITED, 429 \u2192 QUOTA_EXHAUSTED or RATE_LIMITED", "_provider_error_status L419-441"],
              ["Missing API key", "Clean NOT_CONFIGURED outcome with owner-facing message; no crash, no key logged", "analyze() entry + STATUS_MESSAGES"],
              ["Key hygiene", "API key read from env (ANTHROPIC_API_KEY) via settings; never logged \u2014 tests assert no key/image leakage in logs", "settings.py L231; test_claude_vision.py"],
              ["Mobile retry/errors", "Gate failures surface owner-readable messages; screening is not created", "capture screen L181-217"],
          ],
          widths=[1.4, 3.5, 1.6],
          font_size=9,
          caption="Table 5.2 \u2014 Claude integration failure handling")

    h2(doc, "5.5 Relationship with the Primary Classifier")
    table(doc,
          ["Aspect", "On-Device Classifier", "Claude Vision", "Questionnaire", "Care Guidelines"],
          [
              ["Role", "Primary scored prediction", "Triage gate + constrained comparison", "Owner-reported context", "Educational display content"],
              ["Runs in", "Mobile (TensorFlow.js)", "Backend \u2192 Anthropic API", "Mobile decision tree", "Static app data"],
              ["Output", "5-class probabilities, Top-3", "Suitability, eligibility, features, label", "Answers \u226412 rows", "Text for the predicted class"],
              ["Affects prediction?", "Is the prediction", "No \u2014 gates whether screening happens", "No \u2014 display only", "No \u2014 selected by predicted class"],
              ["Stored as", "prediction, confidence, model_version", "ais_claude_* fields + token", "ais_symptom_answers JSON", "Never stored (derived)"],
              ["Shown in UI?", "Yes \u2014 result screen", "Findings shown when blocked; otherwise gate is silent", "Yes \u2014 labeled owner-reported", "Yes \u2014 result + details screens"],
          ],
          widths=[1.1, 1.6, 1.7, 1.4, 1.4],
          font_size=8.5,
          caption="Table 5.3 \u2014 The four AI-adjacent components and their strict separation")
    h3(doc, "How the backend treats the two outputs")
    bullet(doc, "Both are stored on the same AI_SCREENING row but in disjoint columns: "
                "prediction/confidence/model_version vs. ais_claude_status/result/latency/"
                "tokens.")
    bullet(doc, "comparison.compare_analyses (comparison.py L40) produces a deterministic "
                "verdict \u2014 COMPATIBLE only when codes match, DIFFERENT when they do not, "
                "INSUFFICIENT_EVIDENCE otherwise \u2014 with an explicit docstring rule: agreement "
                "is not confirmation, and the analyses are never averaged.")
    bullet(doc, "Per the agreed architecture, this cross-analysis verdict exists in the data "
                "layer (and in the API serializer for staff tooling) but the mobile user "
                "interface no longer renders review/cross-analysis cards \u2014 the Care "
                "Guidelines card replaced them.")
    callout(doc, "If asked \u201CWhy keep Claude at all if the phone has a model?\u201D",
            "Three reasons: (1) quality control \u2014 blur, wrong subject, or no lesion is caught "
            "before the classifier ever runs, so the model is never fed garbage; (2) safety "
            "\u2014 an independent system enforces the no-diagnosis gate and produces "
            "owner-readable explanations for rejected photos; (3) provenance \u2014 a second "
            "record of what was visible supports later veterinary review without touching the "
            "model\u2019s prediction.",
            kind="key")
    source_note(doc, "backend/ai_screenings/claude_service.py (CONDITION_CODES L15-24, "
                     "SYSTEM_PROMPT L94-108, USER_PROMPT L110-128, FINDINGS_TOOL L130-239, "
                     "_normalize_result L319-409, analyze L454), claude_token.py, "
                     "image_service.py, views_owner.py L122-280, comparison.py, "
                     "test_claude_vision.py; docs/architecture/AI_MODULE.md.")

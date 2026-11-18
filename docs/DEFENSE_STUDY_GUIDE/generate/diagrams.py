"""Pillow-based diagram renderers for the XPawSure Defense Study Guide.

All diagrams are drawn at ~2x scale for print legibility and saved as PNG
files in generate/out/. No external dependencies beyond Pillow.
"""

import os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)

FONT_DIR = r"C:\Windows\Fonts"


def _font(size, bold=False):
    candidates = []
    if bold:
        candidates += ["arialbd.ttf", "calibrib.ttf", "seguisb.ttf"]
    candidates += ["arial.ttf", "calibri.ttf", "segoeui.ttf"]
    for name in candidates:
        path = os.path.join(FONT_DIR, name)
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


# palette
NAVY = (31, 59, 99)
BLUE = (46, 116, 181)
LBLUE = (224, 236, 248)
GREEN = (46, 125, 50)
LGREEN = (226, 240, 227)
ORANGE = (230, 126, 34)
LORANGE = (253, 237, 224)
RED = (192, 57, 43)
LRED = (250, 228, 226)
PURPLE = (106, 27, 154)
LPURPLE = (237, 224, 246)
GRAY = (100, 100, 100)
LGRAY = (238, 238, 238)
DARK = (33, 33, 33)
WHITE = (255, 255, 255)
TEAL = (0, 105, 92)
LTEAL = (224, 241, 240)


def _wrap(draw, text, font, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def box(draw, xy, text, fill, outline, font=None, font_size=20, bold=True,
        radius=10, text_color=DARK, align="center", line_gap=4):
    x0, y0, x1, y1 = xy
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=3)
    font = font or _font(font_size, bold)
    pad = 12
    max_w = (x1 - x0) - 2 * pad
    lines = _wrap(draw, text, font, max_w)
    lh = font_size + line_gap
    total = len(lines) * lh - line_gap
    ty = y0 + ((y1 - y0) - total) / 2
    for ln in lines:
        w = draw.textlength(ln, font=font)
        if align == "center":
            tx = x0 + ((x1 - x0) - w) / 2
        elif align == "left":
            tx = x0 + pad
        else:
            tx = x1 - pad - w
        draw.text((tx, ty), ln, font=font, fill=text_color)
        ty += lh
    return (x0, y0, x1, y1)


def arrow(draw, start, end, color=DARK, width=3, head=14, dashed=False):
    import math
    x0, y0 = start
    x1, y1 = end
    ang = math.atan2(y1 - y0, x1 - x0)
    # shorten line to leave room for head
    x1c = x1 - head * 0.6 * math.cos(ang)
    y1c = y1 - head * 0.6 * math.sin(ang)
    if dashed:
        dist = math.hypot(x1c - x0, y1c - y0)
        seg, gap = 12, 8
        d = 0
        while d < dist:
            e = min(d + seg, dist)
            xa = x0 + (x1c - x0) * (d / dist)
            ya = y0 + (y1c - y0) * (d / dist)
            xb = x0 + (x1c - x0) * (e / dist)
            yb = y0 + (y1c - y0) * (e / dist)
            draw.line([xa, ya, xb, yb], fill=color, width=width)
            d = e + gap
    else:
        draw.line([x0, y0, x1c, y1c], fill=color, width=width)
    # arrowhead
    p1 = (x1, y1)
    p2 = (x1 - head * math.cos(ang - 0.45), y1 - head * math.sin(ang - 0.45))
    p3 = (x1 - head * math.cos(ang + 0.45), y1 - head * math.sin(ang + 0.45))
    draw.polygon([p1, p2, p3], fill=color)


def label(draw, xy, text, font_size=17, color=DARK, bold=False, anchor=None, center_x=None):
    font = _font(font_size, bold)
    if center_x is not None:
        w = draw.textlength(text, font=font)
        xy = (center_x - w / 2, xy[1])
    draw.text(xy, text, font=font, fill=color, anchor=anchor)


def title_band(draw, width, text, color=NAVY):
    draw.rectangle([0, 0, width, 74], fill=color)
    font = _font(32, True)
    w = draw.textlength(text, font=font)
    draw.text(((width - w) / 2, 20), text, font=font, fill=WHITE)


def section_label(draw, xy, text, color=BLUE, font_size=18):
    font = _font(font_size, True)
    draw.text(xy, text, font=font, fill=color)


# ------------------------------------------------------------------ 1. high-level architecture

def diagram_high_level():
    W, H = 1700, 1150
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "XPawSure \u2014 High-Level System Architecture")

    # Mobile app
    box(d, (60, 130, 470, 480), "", LBLUE, BLUE)
    section_label(d, (85, 150), "Mobile App (React Native / Expo)")
    box(d, (90, 200, 440, 265), "Expo Router Screens\n(Owner, Vet, Auth)", WHITE, BLUE, font_size=18, bold=False)
    box(d, (90, 290, 440, 355), "TensorFlow.js On-Device Classifier\n(EfficientNetB0, 5 classes)", LGREEN, GREEN, font_size=18, bold=False)
    box(d, (90, 380, 440, 455), "Questionnaire + Care Guidelines\n(display only)", LORANGE, ORANGE, font_size=18, bold=False)

    # Claude
    box(d, (1180, 130, 1640, 330), "Anthropic Claude API\n(Image suitability, eligibility,\nconstrained comparison)", LPURPLE, PURPLE, font_size=19, bold=False)

    # Backend
    box(d, (610, 130, 1090, 480), "", LGREEN, GREEN)
    section_label(d, (640, 150), "Django Backend (DRF + SimpleJWT)", color=GREEN)
    box(d, (640, 200, 1060, 265), "REST API  /api/*\n(Thin Views \u2192 Services)", WHITE, GREEN, font_size=18, bold=False)
    box(d, (640, 290, 1060, 355), "Claude Vision Service +\nHMAC Token Gate", LPURPLE, PURPLE, font_size=18, bold=False)
    box(d, (640, 380, 1060, 455), "Auth, Permissions,\nValidation, Audit Log", LGRAY, GRAY, font_size=18, bold=False)

    # DB
    box(d, (610, 620, 1090, 800), "PostgreSQL (Supabase)\n22 tables \u2022 UUID PKs\nAI_SCREENING, PET,\nAPPOINTMENT, USER \u2026", LTEAL, TEAL, font_size=19, bold=False)

    # Storage
    box(d, (1180, 620, 1640, 800), "Supabase Storage\n(Screening images,\nprofile images)", LGRAY, GRAY, font_size=19, bold=False)

    # Owners
    box(d, (60, 620, 470, 800), "Pet Owners\n(mobile: screening,\nbooking, records)", LBLUE, BLUE, font_size=19, bold=False)
    box(d, (60, 870, 470, 1060), "Clinic Staff / Admins\n(web: consultations,\npatients, dashboards)", LORANGE, ORANGE, font_size=19, bold=False)

    # arrows
    arrow(d, (470, 300), (610, 300), BLUE, 4)
    label(d, (452, 245), "HTTPS / JSON (Bearer JWT)", 15, BLUE, True)
    arrow(d, (610, 340), (470, 340), BLUE, 4)
    label(d, (475, 355), "responses", 15, BLUE)

    arrow(d, (1090, 250), (1180, 230), PURPLE, 4)
    label(d, (1010, 190), "vision-analysis", 15, PURPLE, True)
    arrow(d, (1180, 290), (1090, 310), PURPLE, 4)

    arrow(d, (850, 480), (850, 620), TEAL, 4)
    label(d, (860, 530), "read / write (ORM)", 16, TEAL, True)

    arrow(d, (1090, 700), (1180, 700), GRAY, 4)
    label(d, (1095, 665), "upload image", 15, GRAY, True)

    arrow(d, (470, 700), (610, 700), BLUE, 4)
    label(d, (478, 665), "owner data access", 15, BLUE, True)

    arrow(d, (470, 950), (700, 800), ORANGE, 4, dashed=True)
    label(d, (470, 900), "web dashboard (React)", 15, ORANGE, True)

    box(d, (1180, 870, 1640, 1060),
        "AI Screening Contract\n\u2022 Classifier = sole source of\nprimary prediction\n\u2022 Claude = triage gate only\n\u2022 Questionnaire = supplementary",
        LRED, RED, font_size=17, bold=False, align="left")
    label(d, (60, 1110), "Verified from source: mobile/ai/services/tensorflow.service.ts, backend/config/settings.py, backend/ai_screenings/", 13, GRAY)
    label(d, (60, 1130), "claude_service.py, backend/config/urls.py", 13, GRAY)
    path = os.path.join(OUT, "fig_architecture_highlevel.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 2. component diagram

def diagram_components():
    W, H = 1700, 1180
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Component Diagram \u2014 Major Modules and Responsibilities")

    # Mobile column
    box(d, (40, 110, 540, 1080), "", LBLUE, BLUE)
    section_label(d, (60, 128), "Mobile (Expo Router)", BLUE, 22)
    items = [
        ("app/(auth) \u2014 login, register", 175),
        ("app/(owner) \u2014 tabs: Home, Pets,\nAppointments, Records, Profile", 265),
        ("pets/screening \u2014 index (capture),\nadjust (questionnaire), result", 385),
        ("app/(vet) \u2014 vet dashboard,\nconsultations, schedule", 505),
        ("ai/services \u2014 tensorflow.service.ts,\nimagePreprocess.ts, customLayers.js", 615),
        ("ai/decisionTree \u2014 knowledge,\nbayesian, adaptive, summary", 735),
        ("features/* \u2014 components, hooks,\nschemas (Zod), screens, types", 855),
        ("src/services \u2014 axios http.ts,\nauth, screening, pet, appointment", 965),
    ]
    for text, y in items:
        box(d, (65, y, 515, y + 80), text, WHITE, BLUE, font_size=17, bold=False)

    # Backend column
    box(d, (585, 110, 1115, 1080), "", LGREEN, GREEN)
    section_label(d, (605, 128), "Django Backend (apps)", GREEN, 22)
    bitems = [
        ("config \u2014 settings, urls, middleware\n(MustChangePassword)", 175),
        ("users / owners \u2014 CustomJWT auth,\ntoken_version, roles", 275),
        ("ai_screenings \u2014 views_owner, services,\nclaude_service, claude_token,\nimage_service, comparison", 375),
        ("appointments \u2014 booking, slots,\nschedule, vet actions (1,347-line svc)", 505),
        ("pets / clinics / staff \u2014 QR, patients,\nstaff management", 605),
        ("consultations / prescriptions /\nvaccinations \u2014 immutable records", 705),
        ("notifications / audit_log / reports /\npayments", 805),
        ("core \u2014 permissions, authentication,\nstorage_service, email_service", 905),
        ("DRF Serializers \u2192 thin views;\nServices \u2192 business logic", 1005),
    ]
    for text, y in bitems:
        box(d, (610, y, 1090, y + (90 if "\n" in text and text.count("\n") >= 2 else 80)),
            text, WHITE, GREEN, font_size=16, bold=False)

    # External / data column
    box(d, (1160, 110, 1660, 1080), "", LGRAY, GRAY)
    section_label(d, (1180, 128), "Data & External Services", GRAY, 22)
    eitems = [
        ("PostgreSQL (Supabase)\n22 tables, 3NF, UUID PKs", 175, LTEAL, TEAL),
        ("Supabase Storage\nscreening + profile images", 285, LGRAY, GRAY),
        ("Anthropic Claude API\ntemperature 0, forced tool use", 385, LPURPLE, PURPLE),
        ("TF.js model bundle\nmodel.json + weights.bin\n(17,670,816 bytes)", 495, LGREEN, GREEN),
        ("training_reference.json\nGAP mean feature vector", 625, LORANGE, ORANGE),
        ("BREVO email \u2022 PayMongo /\nXendit payments", 725, LGRAY, GRAY),
        ("React Web Frontend (Vite)\nclinic admin / receptionist /\nveterinarian dashboards", 835, LBLUE, BLUE),
        ("Training project (offline)\nEfficientNetB0 \u2192 TF.js export", 965, LRED, RED),
    ]
    for text, y, fill, edge in eitems:
        h = 95 if text.count("\n") >= 2 else 80
        box(d, (1185, y, 1635, y + h), text, fill, edge, font_size=17, bold=False)

    arrow(d, (540, 550), (585, 550), BLUE, 4)
    arrow(d, (1115, 550), (1160, 550), GREEN, 4)
    label(d, (60, 1120), "Verified: mobile/app/, mobile/ai/, backend/*/ , backend/config/settings.py, frontend/React/src/", 13, GRAY)
    path = os.path.join(OUT, "fig_components.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 3. data flow

def diagram_dataflow():
    W, H = 1700, 950
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Data-Flow Diagram \u2014 Single-Photo AI Screening")

    steps = [
        (40, "Pet owner\ncaptures 1 photo", LBLUE, BLUE),
        (320, "Image prep\n\u2264512px JPEG", LGRAY, GRAY),
        (600, "Claude Vision\ngate (backend)", LPURPLE, PURPLE),
        (880, "TF.js classifier\n(on-device)", LGREEN, GREEN),
        (1160, "Result screen\nTop-3 + care tips", LORANGE, ORANGE),
        (1440, "Save screening\n(+ claude_token)", LTEAL, TEAL),
    ]
    y = 160
    for x, text, fill, edge in steps:
        box(d, (x, y, x + 230, y + 120), text, fill, edge, font_size=18, bold=False)
    for i in range(len(steps) - 1):
        x = steps[i][0] + 230
        arrow(d, (x, y + 60), (x + 90, y + 60), DARK, 4)

    # decision notes under claude
    box(d, (580, 330, 850, 470),
        "Gate decision\nSUITABLE + ELIGIBLE?\n\u2192 yes: signed HMAC token\n\u2192 no: blocked, never classified",
        LRED, RED, font_size=17, bold=False)
    arrow(d, (715, 280), (715, 330), RED, 4)

    # questionnaire branch
    box(d, (1140, 330, 1400, 470),
        "Optional questionnaire\n(supplementary answers \u2264 12)\ncannot alter prediction",
        LORANGE, ORANGE, font_size=17, bold=False)
    arrow(d, (1275, 280), (1275, 330), ORANGE, 4)

    # persistence layer
    box(d, (300, 560, 900, 700),
        "POST /api/owner/screenings/  (multipart)\nprediction + confidence + model_version\n+ claude_token + image + symptom_answers",
        LBLUE, BLUE, font_size=18, bold=False)
    arrow(d, (1500, 280), (1500, 560), TEAL, 4)
    arrow(d, (900, 630), (1060, 630), DARK, 4)

    box(d, (1060, 560, 1660, 700),
        "PostgreSQL row: AI_SCREENING\n+ AI_SCREENING_IMAGE (SHA-256)\nGate re-validated server-side",
        LTEAL, TEAL, font_size=18, bold=False)

    box(d, (300, 770, 1660, 890),
        "History: GET /api/owner/screenings/ (owner-scoped, paginated) \u2192 ScreeningHistoryScreen \u2192 details found client-side by id",
        LGRAY, GRAY, font_size=17, bold=False)
    arrow(d, (600, 700), (600, 770), GRAY, 4)

    label(d, (40, 925), "Verified: mobile/app/(owner)/pets/screening/index.tsx, backend/ai_screenings/views_owner.py, services.py", 13, GRAY)
    path = os.path.join(OUT, "fig_dataflow.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 4. sequence diagram

def diagram_sequence():
    W, H = 1700, 1560
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "AI Screening Sequence Diagram")

    lanes = [
        ("Owner", 140, LBLUE, BLUE),
        ("Mobile App", 450, LBLUE, BLUE),
        ("Django API", 780, LGREEN, GREEN),
        ("Claude API", 1090, LPURPLE, PURPLE),
        ("PostgreSQL", 1440, LTEAL, TEAL),
    ]
    top = 100
    bottom = H - 70
    for name, cx, fill, edge in lanes:
        box(d, (cx - 120, top, cx + 120, top + 60), name, fill, edge, font_size=22)
        d.line([cx, top + 60, cx, bottom], fill=(170, 170, 170), width=2)

    yy = top + 110
    gap = 78

    def msg(x0, x1, y, text, color=DARK, dashed=False):
        arrow(d, (x0, y), (x1, y), color, 3, 12, dashed)
        cx = (x0 + x1) / 2
        font = _font(15)
        w = d.textlength(text, font=font)
        d.text((cx - w / 2, y - 26), text, font=font, fill=color)

    o, m, dj, cl, db = 140, 450, 780, 1090, 1440

    msg(o, m, yy, "1. Capture/select 1 photo", BLUE)
    yy += gap
    msg(m, dj, yy, "2. POST /vision-analysis/ (image)", BLUE)
    yy += gap
    msg(dj, cl, yy, "3. Analyze: suitability + eligibility", PURPLE)
    yy += gap
    msg(cl, dj, yy, "4. Tool result (labels, features)", PURPLE)
    yy += gap
    msg(dj, m, yy, "5. Outcome + signed HMAC token", GREEN)
    yy += gap
    # gate decision
    box(d, (m - 250, yy - 24, m + 250, yy + 40),
        "Gate OK? (SUITABLE + ELIGIBLE)", WHITE, GREEN, font_size=16, bold=False)
    yy += 90
    box(d, (m - 160, yy - 30, m + 300, yy + 34), "On-device TF.js inference (224\u00d7224)", LGREEN, GREEN, font_size=16, bold=False)
    yy += 88
    msg(m, o, yy, "6. Result: Top-3 + Care Guidelines", BLUE)
    yy += gap
    msg(o, m, yy, "7. Optional questionnaire answers", BLUE)
    yy += gap
    msg(o, m, yy, "8. Save result", BLUE)
    yy += gap
    msg(m, dj, yy, "9. POST /owner/screenings/ (multipart)", BLUE)
    yy += gap
    box(d, (dj - 210, yy - 30, dj + 210, yy + 40),
        "10. Verify token (user + SHA-256)", WHITE, GREEN, font_size=16, bold=False)
    yy += 88
    msg(dj, db, yy, "11. INSERT AI_SCREENING + IMAGE", TEAL)
    yy += gap
    msg(db, dj, yy, "12. row saved (UUID)", TEAL)
    yy += gap
    msg(dj, m, yy, "13. 201 Created", GREEN)
    yy += gap
    msg(m, o, yy, "14. Saved \u2192 history list updated", BLUE)

    label(d, (40, H - 45), "Verified: backend/ai_screenings/views_owner.py (OwnerVisionAnalysisView L262, OwnerScreeningListCreateView L122), claude_token.py, image_service.py", 13, GRAY)
    label(d, (40, H - 22), "mobile/features/screening/savePayload.ts, mobile/src/services/screening.ts", 13, GRAY)
    path = os.path.join(OUT, "fig_sequence.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 5. model architecture

def diagram_model():
    W, H = 1700, 1000
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Model Architecture \u2014 EfficientNetB0 Transfer Learning (Fine-Tuned)")

    # input
    box(d, (50, 140, 250, 260), "Input\n224 \u00d7 224 \u00d7 3\nFloat32", LBLUE, BLUE, font_size=19, bold=False)
    arrow(d, (250, 200), (310, 200), DARK, 4)

    # preprocess
    box(d, (310, 140, 530, 260), "efficientnet\n.preprocess_input", LGRAY, GRAY, font_size=18, bold=False)
    arrow(d, (530, 200), (590, 200), DARK, 4)

    # backbone
    box(d, (590, 110, 1010, 290), "EfficientNetB0 backbone\n(weights = ImageNet)\nTop 35 layers fine-tuned\n(BatchNorm frozen)", LGREEN, GREEN, font_size=19, bold=False)
    arrow(d, (1010, 200), (1070, 200), DARK, 4)

    # head stack
    head_items = [
        ("GlobalAveragePooling2D", 120),
        ("BatchNormalization + Dropout(0.5)", 210),
        ("Dense(256, ReLU, L2=1e-4)", 300),
        ("BatchNorm + Dropout(0.4)", 390),
        ("Dense(128, ReLU, L2=1e-4)", 480),
        ("BatchNorm + Dropout(0.3)", 570),
        ("Dense(5) \u2014 logits", 660),
    ]
    x0, x1 = 1070, 1430
    for text, y in head_items:
        fill = LORANGE if "Dense(5)" not in text else LRED
        edge = ORANGE if "Dense(5)" not in text else RED
        box(d, (x0, y, x1, y + 66), text, fill, edge, font_size=17, bold=False)
    for i in range(len(head_items) - 1):
        arrow(d, ((x0 + x1) / 2, head_items[i][1] + 66), ((x0 + x1) / 2, head_items[i + 1][1]), DARK, 3, 10)

    arrow(d, (1430, 693), (1490, 693), DARK, 4)
    box(d, (1490, 640, 1660, 750), "Softmax\n(added at export)", LRED, RED, font_size=17, bold=False)

    # training config strip
    box(d, (50, 760, 1660, 940), "", LGRAY, GRAY)
    section_label(d, (70, 775), "Training configuration (verified)", NAVY, 20)
    lines = [
        "Loss: focal loss \u03b3=2.0 + class weights {AD:3.0, Bacterial:2.0, Fungal:2.5, Hotspot:1.0, Mange:1.3}",
        "Optimizer: Adam \u2014 frozen phase CosineDecay 1e-3 \u2192 1e-5; fine-tune fixed lr=1e-5  |  Batch size: 16",
        "Epochs: 100 max frozen (EarlyStopping patience 15) / 80 max fine-tune (patience 10)  |  Seed: 42",
        "Callbacks: EarlyStopping(val_loss), ModelCheckpoint(val_accuracy, best), CSVLogger, SWA (frozen phase)",
    ]
    y = 815
    for ln in lines:
        label(d, (75, y), ln, 17, DARK)
        y += 32

    label(d, (40, 965), "Verified: train_effnet.py L103-163, fine_tune_effnet.py L77-160 (top-35 unfreeze, BN frozen)", 13, GRAY)
    path = os.path.join(OUT, "fig_model_arch.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 6. training pipeline

def diagram_training():
    W, H = 1700, 1080
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Training Pipeline \u2014 From Raw Images to Deployed Model")

    rows = [
        (120, [
            (40, "Raw image\nsources", LGRAY, GRAY),
            (330, "preprocess_dataset.py\nresize 224\u00d7224 RGB\nLANCZOS, quality 95", LBLUE, BLUE),
            (700, "build_clean_dataset.py\nMD5 dedup \u2022 seed 42\n70 / 15 / 15 split", LBLUE, BLUE),
            (1070, "ProcessedDataset224_\nClean_5class\n920 images", LTEAL, TEAL),
            (1400, "Train 641\nValid 136\nTest 143", LTEAL, TEAL),
        ]),
    ]
    for y, items in rows:
        for x, text, fill, edge in items:
            w = 260 if x < 1400 else 250
            box(d, (x, y, x + w, y + 130), text, fill, edge, font_size=17, bold=False)
        for i in range(len(items) - 1):
            x = items[i][0] + (260 if items[i][0] < 1400 else 250)
            arrow(d, (x, y + 65), (x + 70, y + 65), DARK, 4)

    # phase 1
    box(d, (40, 330, 800, 560), "", LGREEN, GREEN)
    section_label(d, (60, 345), "Phase 1 \u2014 train_effnet.py (frozen backbone)", GREEN, 20)
    box(d, (65, 390, 775, 460), "EfficientNetB0 (ImageNet) frozen + custom head\nAdam / CosineDecay 1e-3, focal loss, batch 16", WHITE, GREEN, font_size=17, bold=False)
    box(d, (65, 480, 775, 545), "best_model_effnet_clean_5class_s42.keras\n(val_accuracy checkpoint)", LGREEN, GREEN, font_size=17, bold=False)

    arrow(d, (420, 560), (420, 620), GREEN, 4)

    # phase 2
    box(d, (40, 620, 800, 850), "", LORANGE, ORANGE)
    section_label(d, (60, 635), "Phase 2 \u2014 fine_tune_effnet.py", ORANGE, 20)
    box(d, (65, 680, 775, 750), "Unfreeze top 35 layers (BatchNorm frozen)\nAdam lr=1e-5, lighter augmentation, 80 epochs", WHITE, ORANGE, font_size=17, bold=False)
    box(d, (65, 770, 775, 835), "fine_tuned_best_effnet_clean_5class_s42.keras\n= FINAL TRAINED MODEL", LRED, RED, font_size=17, bold=False)

    # right column: evaluation + export
    box(d, (860, 330, 1660, 560), "", LBLUE, BLUE)
    section_label(d, (880, 345), "Evaluation (held-out Test set, 143 images)", BLUE, 20)
    box(d, (885, 390, 1635, 460), "93.71% accuracy (134/143) \u2014 seed 42\nmacro F1 0.931 \u2022 per-class report in AGENTS.md", WHITE, BLUE, font_size=17, bold=False)
    box(d, (885, 480, 1635, 545), "Multi-seed check: 42 \u2713 best \u2022 7 = 88.81% \u2022 123 = 90.91%\nTTA (documented): 95.10%", LBLUE, BLUE, font_size=17, bold=False)

    arrow(d, (1250, 560), (1250, 620), BLUE, 4)

    box(d, (860, 620, 1660, 850), "", LPURPLE, PURPLE)
    section_label(d, (880, 635), "Export \u2014 convert_to_tfjs.py", PURPLE, 20)
    box(d, (885, 680, 1635, 750), "Load final .keras \u2192 append Softmax \u2192\ntensorflowjs_converter \u2192 Layers format", WHITE, PURPLE, font_size=17, bold=False)
    box(d, (885, 770, 1635, 835), "model.json + weights.bin (17,670,816 B)\n+ labels.txt (alphabetical 5-class order)", LGREEN, GREEN, font_size=17, bold=False)

    # deploy
    arrow(d, (1250, 850), (1250, 910), PURPLE, 4)
    box(d, (400, 910, 1300, 1000),
        "Bundled into mobile/assets/model/ \u2192 loaded at runtime by tf.loadLayersModel (rn-webgl, CPU fallback)",
        LRED, RED, font_size=18, bold=False)

    label(d, (40, 1040), "Verified: train_effnet.py, fine_tune_effnet.py, convert_to_tfjs.py, models/*.csv logs, AGENTS.md (training folder)", 13, GRAY)
    path = os.path.join(OUT, "fig_training_pipeline.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 7. ERD

def diagram_erd():
    W, H = 1700, 1300
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Entity Relationship Diagram \u2014 Core Tables (from Django migrations)")

    def entity(x, y, w, h, name, fields, fill, edge):
        box(d, (x, y, x + w, y + 40), name, edge, edge, font_size=18, text_color=WHITE, align="left")
        d.rectangle([x, y + 40, x + w, y + h], fill=fill, outline=edge, width=2)
        font = _font(15)
        fy = y + 50
        for f in fields:
            d.text((x + 12, fy), f, font=font, fill=DARK)
            fy += 24

    entity(40, 110, 380, 190, "USER (usr_id PK)",
           ["usr_email (unique)", "usr_role (5 roles)", "usr_token_version", "usr_must_change_password", "usr_deleted_at (soft)"],
           LBLUE, BLUE)
    entity(40, 350, 380, 140, "OWNER_PROFILE (own_id PK)",
           ["usr_id 1:1 USER", "own_address", "own_profile_image"],
           LBLUE, BLUE)
    entity(40, 540, 380, 210, "PET (pet_id PK)",
           ["own_id FK \u2192 OWNER_PROFILE", "brd_id FK \u2192 BREED", "pet_name / sex / birth", "pet_qr_code (unique)", "pet_is_active, soft delete"],
           LGREEN, GREEN)
    entity(480, 540, 420, 250, "AI_SCREENING (ais_id PK)",
           ["pet_id FK \u2192 PET (CASCADE)", "dis_id FK \u2192 DISEASE (PROTECT)", "ais_confidence (5,2)", "ais_model_version", "ais_claude_* (status/result)", "ais_symptom_answers (JSON)"],
           LORANGE, ORANGE)
    entity(480, 110, 420, 170, "STAFF_PROFILE (stf_id PK)",
           ["usr_id 1:1 USER", "cln_id FK \u2192 CLINIC", "stf_position", "license fields"],
           LPURPLE, PURPLE)
    entity(950, 110, 380, 140, "CLINIC (cln_id PK)",
           ["cln_name (unique)", "cln_status", "lat / long"],
           LTEAL, TEAL)
    entity(950, 300, 380, 170, "APPOINTMENT (apt_id PK)",
           ["pet_id FK \u2192 PET", "cln_id FK, stf_id FK", "apt_status (9 states)", "apt_screening FK \u2192 SCREENING"],
           LRED, RED)
    entity(480, 840, 420, 140, "AI_SCREENING_IMAGE (asi_id PK)",
           ["ais_id 1:1 SCREENING", "asi_url / storage_path", "asi_sha256 (indexed)"],
           LGRAY, GRAY)
    entity(950, 520, 380, 150, "CONSULTATION (con_id PK)",
           ["apt_id 1:1 APPOINTMENT", "stf_id FK", "con_diagnosis (required)"],
           LGREEN, GREEN)
    entity(950, 710, 380, 130, "PRESCRIPTION \u2192 ITEM",
           ["1:1 CONSULTATION", "medicine / dosage", "frequency / duration"],
           LBLUE, BLUE)
    entity(950, 880, 380, 120, "VACCINATION_RECORD",
           ["pet_id FK, con_id FK", "vac_source VET|OWNER"],
           LBLUE, BLUE)
    entity(1380, 110, 290, 140, "DISEASE (dis_id PK)",
           ["dis_code / dis_name", "(5 seeded classes)", "PROTECT FK"],
           LORANGE, ORANGE)
    entity(1380, 300, 290, 140, "PAYMENT (pay_id PK)",
           ["pay_reference (unique)", "1:1 APPOINTMENT", "amount / status"],
           LTEAL, TEAL)
    entity(1380, 490, 290, 120, "NOTIFICATION",
           ["usr_id FK \u2192 USER", "ntf_type (12)", "ntf_is_read"],
           LGRAY, GRAY)
    entity(1380, 650, 290, 140, "VET_SLOT (vsl_id PK)",
           ["stf_id + date + time", "unique constraint", "1:1 APPOINTMENT"],
           LPURPLE, PURPLE)
    entity(1380, 830, 290, 120, "AUDIT_LOG",
           ["usr_id (plain UUID)", "old / new JSON values"],
           LGRAY, GRAY)
    entity(40, 810, 380, 130, "REVOKED_TOKEN / STAFF \u2026",
           ["rvt_jti (unique)", "+ 12 more tables", "see DATABASE_SCHEMA.md"],
           LGRAY, GRAY)

    # relationships (simple lines)
    def rel(p0, p1, text=None, color=DARK):
        arrow(d, p0, p1, color, 2, 10, dashed=False)
        if text:
            mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
            font = _font(14, True)
            w = d.textlength(text, font=font)
            d.rectangle([mx - w / 2 - 4, my - 10, mx + w / 2 + 4, my + 10], fill=WHITE)
            d.text((mx - w / 2, my - 8), text, font=font, fill=color)

    rel((230, 300), (230, 350), "1:1", BLUE)
    rel((230, 490), (230, 540), "1:N", BLUE)
    rel((420, 640), (480, 640), "1:N", ORANGE)
    rel((690, 790), (690, 840), "1:1", GRAY)
    rel((900, 200), (950, 200), "N:1", PURPLE)
    rel((1140, 250), (1140, 300), "1:N", TEAL)
    rel((900, 640), (950, 600), "1:1", GREEN)
    rel((900, 420), (950, 400), "N:1", ORANGE)
    rel((1140, 470), (1140, 520), "1:1", GREEN)
    rel((1140, 670), (1140, 710), "1:N", BLUE)
    rel((1140, 840), (1140, 880), "1:N", BLUE)
    rel((900, 380), (1380, 180), "", DARK)

    label(d, (40, 1265), "Verified from backend/*/migrations/ and models.py. 22 tables total \u2014 only core tables shown. All PKs are UUID v4.", 13, GRAY)
    label(d, (40, 1285), "Medical records are immutable (PROTECT FKs); ownership enforced via owner-scoped querysets.", 13, GRAY)
    path = os.path.join(OUT, "fig_erd.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 8. mobile navigation

def diagram_navigation():
    W, H = 1700, 1150
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Mobile Navigation Structure (Expo Router File-Based Routes)")

    # root
    box(d, (640, 110, 1060, 180), "app/_layout.tsx \u2014 fonts, QueryClient, Theme, Auth", LGRAY, GRAY, font_size=18, bold=False)
    arrow(d, (750, 180), (300, 240), DARK, 3)
    arrow(d, (850, 180), (850, 240), DARK, 3)
    arrow(d, (950, 180), (1400, 240), DARK, 3)

    box(d, (90, 240, 510, 300), "(auth) \u2014 login, register, index", LBLUE, BLUE, font_size=18, bold=False)
    box(d, (640, 240, 1060, 300), "(owner) \u2014 pet owner tabs", LGREEN, GREEN, font_size=18, bold=False)
    box(d, (1190, 240, 1610, 300), "(vet) \u2014 veterinarian", LPURPLE, PURPLE, font_size=18, bold=False)

    arrow(d, (850, 300), (850, 350), GREEN, 3)
    box(d, (640, 350, 1060, 415), "(owner)/_layout.tsx \u2014 Tabs:\nHome \u2022 My Pets \u2022 Appointments \u2022 Records \u2022 Profile\n(hidden: notifications, payments, screenings)", WHITE, GREEN, font_size=16, bold=False)

    # owner children
    children = [
        (60, "index (Home)", 470),
        (60, "pets/\nindex, new, [id], edit", 570),
        (60, "appointments/\nindex, book, [id]", 690),
        (60, "records/\nconsultations, prescriptions,\nvaccinations (new/[id]/edit)", 810),
        (60, "profile/\nindex, edit, change-password", 930),
        (640, "pets/screening/\nindex (capture+gate+classify)\nadjust (questionnaire)\nresult (Top-3 + care + save)", 470),
        (640, "screenings/\nindex (history)\n[id] (details, client-side find)", 620),
        (640, "notifications/index\npayments/index", 740),
        (1190, "(vet)/index \u2014 dashboard", 350),
        (1190, "consultations/\nindex, [id]", 440),
        (1190, "schedule/index", 540),
        (1190, "profile/\nindex, edit", 620),
    ]
    for x, text, y in children:
        h = 85 if text.count("\n") >= 2 else 60
        if text.count("\n") >= 3:
            h = 115
        fill = LBLUE if x == 60 else (LORANGE if x == 640 else LPURPLE)
        edge = BLUE if x == 60 else (ORANGE if x == 640 else PURPLE)
        box(d, (x, y, x + 500, y + h), text, fill, edge, font_size=16, bold=False, align="left")

    box(d, (640, 1000, 1610, 1080),
        "Role gating: root layout routes by auth state + role \u2014 OWNER \u2192 (owner), VETERINARIAN \u2192 (vet), unauthenticated \u2192 (auth).",
        LRED, RED, font_size=17, bold=False)

    label(d, (40, 1110), "Verified by glob over mobile/app/ on branch feat/care-guidelines. Note: MOBILE_ARCHITECTURE.md nav tree is partially stale (see Discrepancy Register).", 13, GRAY)
    path = os.path.join(OUT, "fig_navigation.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 9. inference pipeline

def diagram_inference():
    W, H = 1700, 900
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "On-Device Inference Pipeline (TensorFlow.js)")

    steps = [
        (40, "Photo URI\n(camera or gallery)", LBLUE, BLUE),
        (330, "imagePreprocess.ts\nlongest edge \u2264 512px\nJPEG quality 0.8", LGRAY, GRAY),
        (660, "Claude gate first\n(must be ELIGIBLE)", LPURPLE, PURPLE),
        (960, "decodeJpeg \u2192 resize\nbilinear 224\u00d7224\n\u2192 [1,224,224,3]", LBLUE, BLUE),
        (1290, "tf.loadLayersModel\nrn-webgl \u2192 CPU fallback\n(warmup [1,224,224,3])", LGREEN, GREEN),
    ]
    y = 130
    for x, text, fill, edge in steps:
        box(d, (x, y, x + 250, y + 130), text, fill, edge, font_size=17, bold=False)
    for i in range(len(steps) - 1):
        x = steps[i][0] + 250
        arrow(d, (x, y + 65), (x + 40, y + 65), DARK, 4)

    # gates row
    box(d, (40, 330, 640, 500),
        "Pre-inference quality gates\n\u2022 brightness in [15, 240]\n\u2022 variance \u2265 30\n\u2192 else INVALID_IMAGE (no inference)",
        LRED, RED, font_size=17, bold=False, align="left")
    arrow(d, (455, 260), (340, 330), RED, 3)

    box(d, (690, 330, 1310, 500),
        "Inside the model: custom Normalization + Rescaling layers\nper-channel (x \u2212 mean) / max(\u221avariance, 1e-7)\n\u2192 app does NOT manually scale pixels",
        LORANGE, ORANGE, font_size=17, bold=False, align="left")
    arrow(d, (1100, 260), (1000, 330), ORANGE, 3)

    box(d, (1350, 330, 1660, 500),
        "GAP feature vs\ntraining_reference.json\n\u2192 cosine similarity\n\u2265 0.10 / 0.30 thresholds",
        LTEAL, TEAL, font_size=16, bold=False, align="left")
    arrow(d, (1415, 260), (1480, 330), TEAL, 3)

    # output
    arrow(d, (850, 500), (850, 560), DARK, 4)
    box(d, (40, 560, 1660, 720), "", LGREEN, GREEN)
    section_label(d, (60, 575), "Output handling", GREEN, 20)
    box(d, (65, 615, 810, 700),
        "5-class probability vector \u2192 Prediction[]\nconfidence = round(p \u00d7 10000) / 100\nsorted descending \u2192 Top-3 shown",
        WHITE, GREEN, font_size=17, bold=False)
    box(d, (850, 615, 1635, 700),
        "State: DISEASE_DETECTED / UNCERTAIN /\nNOT_SKIN_IMAGE / INVALID_IMAGE\nmodel version reported: 2.0.0",
        WHITE, GREEN, font_size=17, bold=False)

    box(d, (40, 760, 1660, 840),
        "Why on-device: privacy (images stay local until user saves), offline-capable classification, zero inference cost/latency, no image payloads to a GPU server.",
        LGRAY, GRAY, font_size=17, bold=False)

    label(d, (40, 865), "Verified: mobile/ai/services/tensorflow.service.ts (L20-258), imagePreprocess.ts, customLayers.js, ai/constants/diseases.ts", 13, GRAY)
    path = os.path.join(OUT, "fig_inference.png")
    img.save(path)
    return path


# ------------------------------------------------------------------ 10. auth flow

def diagram_auth():
    W, H = 1700, 760
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    title_band(d, W, "Authentication & Authorization Flow (SimpleJWT)")

    steps = [
        (40, "Login\nPOST /auth/login/", LBLUE, BLUE),
        (340, "Django validates\nemail + password", LGREEN, GREEN),
        (640, "Access token 30 min\nRefresh 7 days\n(rotate on use)", LTEAL, TEAL),
        (960, "Stored in\nexpo-secure-store\n(keychain)", LGRAY, GRAY),
        (1270, "Request interceptor\nadds Bearer header\n(http.ts)", LBLUE, BLUE),
    ]
    y = 130
    for x, text, fill, edge in steps:
        box(d, (x, y, x + 260, y + 130), text, fill, edge, font_size=17, bold=False)
    for i in range(len(steps) - 1):
        x = steps[i][0] + 260
        arrow(d, (x, y + 65), (x + 40, y + 65), DARK, 4)

    box(d, (40, 330, 820, 500),
        "Server-side checks on every request\n\u2022 CustomJWTAuthentication resolves usr_id\n\u2022 token_version must match (global revocation)\n\u2022 soft-deleted / inactive users rejected",
        LGREEN, GREEN, font_size=17, bold=False, align="left")
    arrow(d, (1400, 260), (600, 330), GREEN, 3)

    box(d, (870, 330, 1660, 500),
        "Authorization layers\n\u2022 Role permissions: IsOwner, IsVeterinarian,\n   IsClinicAdmin, IsSuperAdmin, IsReceptionist\n\u2022 Owner-scoped querysets (404 on foreign pets)\n\u2022 Throttles: login 30/min, vision 10/hr",
        LPURPLE, PURPLE, font_size=17, bold=False, align="left")

    box(d, (40, 550, 1660, 660),
        "401 handling: interceptor queues requests \u2192 POST /auth/refresh/ \u2192 rotated tokens saved \u2192 replay \u2022 failure clears session. Logout blacklists JTI + bumps token_version.",
        LORANGE, ORANGE, font_size=17, bold=False)

    label(d, (40, 700), "Verified: backend/config/settings.py L330-354, core/authentication.py, core/permissions.py, mobile/src/services/http.ts", 13, GRAY)
    label(d, (40, 725), "users/models.py (RevokedToken, usr_token_version), mobile/src/context/AuthContext.tsx", 13, GRAY)
    path = os.path.join(OUT, "fig_auth.png")
    img.save(path)
    return path


ALL_DIAGRAMS = [
    diagram_high_level,
    diagram_components,
    diagram_dataflow,
    diagram_sequence,
    diagram_model,
    diagram_training,
    diagram_erd,
    diagram_navigation,
    diagram_inference,
    diagram_auth,
]


def render_all():
    paths = {}
    for fn in ALL_DIAGRAMS:
        paths[fn.__name__] = fn()
    return paths


if __name__ == "__main__":
    result = render_all()
    for k, v in result.items():
        print(k, "->", v)

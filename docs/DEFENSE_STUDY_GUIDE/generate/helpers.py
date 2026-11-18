"""Document building helpers for the XPawSure Capstone Defense Study Guide."""

from docx import Document
from docx.shared import Pt, Inches, RGBColor, Emu
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn, nsmap
from docx.oxml import OxmlElement

BODY_FONT = "Times New Roman"
CODE_FONT = "Consolas"
HEAD_COLOR = RGBColor(0x1F, 0x3B, 0x63)
ACCENT = RGBColor(0x2E, 0x74, 0xB5)
DARK = RGBColor(0x20, 0x20, 0x20)
WARN_BG = "FFF4E5"
WARN_BORDER = "E8A33D"
DISC_BG = "FDECEA"
DISC_BORDER = "C0392B"
NOTE_BG = "EAF3FB"
NOTE_BORDER = "2E74B5"
CODE_BG = "F4F4F4"
KEY_BG = "E8F5E9"
KEY_BORDER = "2E7D32"


# ---------------------------------------------------------------- setup

def setup_styles(doc: Document):
    """Configure base styles for the document."""
    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(11)
    normal.font.color.rgb = DARK
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), BODY_FONT)
    pf = normal.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.15
    pf.space_after = Pt(6)
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    specs = {
        "Heading 1": (16, True, HEAD_COLOR, 18, 8),
        "Heading 2": (14, True, HEAD_COLOR, 14, 6),
        "Heading 3": (12, True, ACCENT, 12, 4),
        "Heading 4": (11, True, DARK, 10, 4),
    }
    for name, (size, bold, color, before, after) in specs.items():
        st = doc.styles[name]
        st.font.name = BODY_FONT
        st.font.size = Pt(size)
        st.font.bold = bold
        st.font.color.rgb = color
        st.font.italic = False
        rpr = st.element.get_or_add_rPr()
        rf = rpr.get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(attr), BODY_FONT)
        st.paragraph_format.space_before = Pt(before)
        st.paragraph_format.space_after = Pt(after)
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT


def set_margins(section, top=0.9, bottom=0.9, left=1.0, right=1.0):
    section.top_margin = Inches(top)
    section.bottom_margin = Inches(bottom)
    section.left_margin = Inches(left)
    section.right_margin = Inches(right)


# ---------------------------------------------------------------- headings

def h1(doc, text):
    p = doc.add_heading(text, level=1)
    return p


def h2(doc, text):
    return doc.add_heading(text, level=2)


def h3(doc, text):
    return doc.add_heading(text, level=3)


def h4(doc, text):
    return doc.add_heading(text, level=4)


def page_break(doc):
    doc.add_page_break()


# ---------------------------------------------------------------- text

def body(doc, text, italic=False, bold=False, size=None, align=None, space_after=None):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.italic = italic
    run.bold = bold
    if size:
        run.font.size = Pt(size)
    if align is not None:
        p.alignment = align
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def rich(doc, segments, align=None):
    """segments: list of (text, style_dict) where style in bold/italic/code/color."""
    p = doc.add_paragraph()
    for text, style in segments:
        run = p.add_run(text)
        run.bold = style.get("bold", False)
        run.italic = style.get("italic", False)
        if style.get("code"):
            run.font.name = CODE_FONT
            run.font.size = Pt(10)
            run.font.color.rgb = RGBColor(0xA3, 0x15, 0x15)
            rpr = run._element.get_or_add_rPr()
            rf = rpr.get_or_add_rFonts()
            for attr in ("w:ascii", "w:hAnsi", "w:cs"):
                rf.set(qn(attr), CODE_FONT)
        if style.get("color"):
            run.font.color.rgb = style["color"]
        if style.get("size"):
            run.font.size = Pt(style["size"])
    if align is not None:
        p.alignment = align
    return p


def bullet(doc, text, level=0, bold_prefix=None):
    style = "List Bullet" if level == 0 else "List Bullet %d" % (level + 1)
    try:
        p = doc.add_paragraph(style=style)
    except KeyError:
        p = doc.add_paragraph(style="List Bullet")
    if bold_prefix:
        r = p.add_run(bold_prefix)
        r.bold = True
    p.add_run(text)
    p.paragraph_format.space_after = Pt(3)
    return p


def numbered(doc, text, bold_prefix=None):
    p = doc.add_paragraph(style="List Number")
    if bold_prefix:
        r = p.add_run(bold_prefix)
        r.bold = True
    p.add_run(text)
    p.paragraph_format.space_after = Pt(3)
    return p


def label_para(doc, label, text):
    """Bold label followed by normal text."""
    p = doc.add_paragraph()
    r = p.add_run(label)
    r.bold = True
    p.add_run(text)
    return p


# ---------------------------------------------------------------- boxes

def _shade(el, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    el.append(shd)


def _border(el, color, size=8):
    pPr = el.get_or_add_pPr() if el.tag.endswith("}p") else el
    bdr = OxmlElement("w:pBdr")
    for side in ("top", "left", "bottom", "right"):
        e = OxmlElement("w:" + side)
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(size))
        e.set(qn("w:space"), "4")
        e.set(qn("w:color"), color)
        bdr.append(e)
    pPr.append(bdr)


def callout(doc, title, text, kind="note"):
    """kind: note | warn | disc | key"""
    palette = {
        "note": (NOTE_BG, NOTE_BORDER),
        "warn": (WARN_BG, WARN_BORDER),
        "disc": (DISC_BG, DISC_BORDER),
        "key": (KEY_BG, KEY_BORDER),
    }
    bg, border = palette.get(kind, palette["note"])
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    _shade(cell._tc.get_or_add_tcPr(), bg)
    _cell_borders(cell, border, 12)
    cell.paragraphs[0].text = ""
    p0 = cell.paragraphs[0]
    r = p0.add_run(title)
    r.bold = True
    r.font.size = Pt(10.5)
    r.font.color.rgb = RGBColor.from_string(border)
    r.font.name = BODY_FONT
    p0.paragraph_format.space_after = Pt(2)
    p1 = cell.add_paragraph()
    r1 = p1.add_run(text)
    r1.font.size = Pt(10)
    r1.font.name = BODY_FONT
    p1.paragraph_format.space_after = Pt(2)
    p1.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return tbl


def _cell_borders(cell, color, sz=8):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        e = OxmlElement("w:" + side)
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(sz))
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), color)
        borders.append(e)
    tcPr.append(borders)


# ---------------------------------------------------------------- tables

def _repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader")
    e.set(qn("w:val"), "true")
    trPr.append(e)


def table(doc, headers, rows, widths=None, font_size=9.5, header_fill="1F3B63",
          caption=None, first_col_bold=True, stripe=True):
    if caption:
        cp = doc.add_paragraph()
        cr = cp.add_run(caption)
        cr.bold = True
        cr.font.size = Pt(10)
        cr.font.color.rgb = HEAD_COLOR
        cp.paragraph_format.space_before = Pt(8)
        cp.paragraph_format.space_after = Pt(3)
        cp.paragraph_format.keep_with_next = True

    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0]
    _repeat_header(hdr)
    for i, htext in enumerate(headers):
        c = hdr.cells[i]
        _shade(c._tc.get_or_add_tcPr(), header_fill)
        p = c.paragraphs[0]
        p.text = ""
        r = p.add_run(htext)
        r.bold = True
        r.font.size = Pt(font_size)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        r.font.name = BODY_FONT
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.space_before = Pt(1)
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        for ci, val in enumerate(row):
            c = cells[ci]
            if stripe and ri % 2 == 1:
                _shade(c._tc.get_or_add_tcPr(), "F2F6FA")
            p = c.paragraphs[0]
            p.text = ""
            r = p.add_run(str(val))
            r.font.size = Pt(font_size)
            r.font.name = BODY_FONT
            if ci == 0 and first_col_bold:
                r.bold = True
            p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.space_before = Pt(1)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if widths:
        total = sum(widths)
        avail = 6.5
        for ri in range(len(t.rows)):
            for ci, w in enumerate(widths):
                t.rows[ri].cells[ci].width = Inches(avail * w / total)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


# ---------------------------------------------------------------- code

def code_block(doc, text, caption=None, font_size=9):
    if caption:
        cp = doc.add_paragraph()
        cr = cp.add_run(caption)
        cr.bold = True
        cr.font.size = Pt(9.5)
        cr.font.color.rgb = HEAD_COLOR
        cp.paragraph_format.space_before = Pt(6)
        cp.paragraph_format.space_after = Pt(2)
        cp.paragraph_format.keep_with_next = True
    lines = text.split("\n")
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    cell = t.cell(0, 0)
    _shade(cell._tc.get_or_add_tcPr(), CODE_BG)
    _cell_borders(cell, "CCCCCC", 6)
    first = True
    for line in lines:
        p = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        p.text = ""
        r = p.add_run(line if line else " ")
        r.font.name = CODE_FONT
        r.font.size = Pt(font_size)
        r.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
        rpr = r._element.get_or_add_rPr()
        rf = rpr.get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:cs"):
            rf.set(qn(attr), CODE_FONT)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def source_note(doc, text):
    p = doc.add_paragraph()
    r = p.add_run("Source: ")
    r.bold = True
    r.font.size = Pt(9)
    r.font.color.rgb = ACCENT
    r2 = p.add_run(text)
    r2.font.size = Pt(9)
    r2.italic = True
    r2.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(8)
    return p


# ---------------------------------------------------------------- figures

def figure(doc, image_path, caption, width_in=6.3, number=None):
    cp = doc.add_paragraph()
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cp.paragraph_format.keep_with_next = True
    cp.paragraph_format.space_before = Pt(8)
    cp.paragraph_format.space_after = Pt(2)
    cp.add_run().add_picture(str(image_path), width=Inches(width_in))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    label = ("Figure %s: " % number) if number else "Figure: "
    r = cap.add_run(label + caption)
    r.bold = True
    r.font.size = Pt(9.5)
    r.font.color.rgb = HEAD_COLOR
    cap.paragraph_format.space_after = Pt(10)
    return cap


# ---------------------------------------------------------------- panel Q&A

def panel_q(doc, number, question, short, detail, followup=None, followup_answer=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run("Q%d. " % number)
    r.bold = True
    r.font.color.rgb = ACCENT
    r2 = p.add_run(question)
    r2.bold = True

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(3)
    sr = sp.add_run("Short answer (memorize): ")
    sr.bold = True
    sr.font.size = Pt(10)
    sr.font.color.rgb = RGBColor(0x2E, 0x7D, 0x32)
    sr2 = sp.add_run(short)
    sr2.font.size = Pt(10)
    sr2.italic = True

    dp = doc.add_paragraph()
    dr = dp.add_run("Detailed answer: ")
    dr.bold = True
    dr.font.size = Pt(10)
    dp.add_run(detail).font.size = Pt(10)
    dp.paragraph_format.space_after = Pt(3)

    if followup:
        fp = doc.add_paragraph()
        fr = fp.add_run("Possible follow-up: ")
        fr.bold = True
        fr.font.size = Pt(10)
        fr.font.color.rgb = RGBColor(0xA3, 0x55, 0x00)
        fp.add_run(followup).font.size = Pt(10)
        fp.paragraph_format.space_after = Pt(2)
    if followup_answer:
        fa = doc.add_paragraph()
        far = fa.add_run("Suggested answer: ")
        far.bold = True
        far.font.size = Pt(10)
        far.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        fa.add_run(followup_answer).font.size = Pt(10)
        fa.paragraph_format.space_after = Pt(6)


# ---------------------------------------------------------------- misc

def teaching_block(doc, simple, implementation, technical, why, example, question, answer):
    """The standard 7-part teaching structure."""
    h4(doc, "Simple explanation")
    body(doc, simple)
    h4(doc, "How XPawSure implements it")
    body(doc, implementation)
    h4(doc, "Technical explanation")
    body(doc, technical)
    h4(doc, "Why it matters")
    body(doc, why)
    h4(doc, "XPawSure example")
    body(doc, example)
    h4(doc, "Likely panel question")
    body(doc, question, italic=True)
    h4(doc, "Suggested answer")
    body(doc, answer)


def toc_field(doc):
    p = doc.add_paragraph()
    run = p.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = 'TOC \\o "1-3" \\h \\z \\u'
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t")
    txt.text = "Right-click and choose 'Update Field' to build the Table of Contents."
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(fld)
    run._r.append(instr)
    run._r.append(sep)
    run._r.append(txt)
    run._r.append(end)
    return p


def add_page_number_footer(section, doc_title):
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(doc_title + "  |  Page ")
    r.font.size = Pt(8.5)
    r.font.name = BODY_FONT
    r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    _field(p, "PAGE")
    r2 = p.add_run(" of ")
    r2.font.size = Pt(8.5)
    r2.font.name = BODY_FONT
    r2.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    _field(p, "NUMPAGES")


def add_header(section, text):
    header = section.header
    header.is_linked_to_previous = False
    p = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run(text)
    r.font.size = Pt(8.5)
    r.font.name = BODY_FONT
    r.font.italic = True
    r.font.color.rgb = RGBColor(0x77, 0x77, 0x77)
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "4")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "BBBBBB")
    bdr.append(bottom)
    pPr.append(bdr)


def _field(paragraph, code):
    run = paragraph.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = code
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(fld)
    run._r.append(instr)
    run._r.append(end)
    run.font.size = Pt(8.5)
    run.font.name = BODY_FONT
    run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

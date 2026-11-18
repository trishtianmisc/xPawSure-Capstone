"""Build the XPawSure Capstone Defense Study Guide DOCX.

Run from this directory:  python build.py
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

import helpers
from helpers import (setup_styles, set_margins, h1, body, toc_field,
                     add_page_number_footer, add_header, page_break)
import diagrams
import chapters_01_03
import chapters_04_05
import chapters_06_08
import chapters_09_10
import chapters_11_12

OUT = HERE.parent / "XPawSure_Capstone_Defense_Study_Guide.docx"
TITLE = "XPawSure Capstone Defense Study Guide"


def cover(doc):
    for _ in range(4):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("XPawSure")
    r.bold = True
    r.font.size = Pt(40)
    r.font.color.rgb = RGBColor(0x1F, 0x3B, 0x63)
    r.font.name = helpers.BODY_FONT

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r2 = p2.add_run("Capstone Defense Study Guide")
    r2.bold = True
    r2.font.size = Pt(24)
    r2.font.color.rgb = helpers.ACCENT
    r2.font.name = helpers.BODY_FONT

    p3 = doc.add_paragraph()
    p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r3 = p3.add_run(
        "AI-Assisted Veterinary Management System\n"
        "Backend \u00b7 Mobile \u00b7 Machine Learning \u00b7 Claude Vision \u00b7 Database")
    r3.font.size = Pt(13)
    r3.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
    r3.font.name = helpers.BODY_FONT

    doc.add_paragraph()
    p4 = doc.add_paragraph()
    p4.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r4 = p4.add_run(
        "A complete preparation manual: architecture, AI workflow, model training, "
        "code walkthrough, 98 panel Q&A, presentation scripts, glossary, and "
        "verified discrepancy register.")
    r4.font.size = Pt(11)
    r4.italic = True
    r4.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    r4.font.name = helpers.BODY_FONT

    for _ in range(6):
        doc.add_paragraph()
    p5 = doc.add_paragraph()
    p5.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r5 = p5.add_run("Prepared for capstone defense \u00b7 Generated documentation")
    r5.font.size = Pt(10)
    r5.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
    r5.font.name = helpers.BODY_FONT


def toc_page(doc):
    page_break(doc)
    p = doc.add_paragraph()
    r = p.add_run("Table of Contents")
    r.bold = True
    r.font.size = Pt(16)
    r.font.color.rgb = helpers.HEAD_COLOR
    r.font.name = helpers.BODY_FONT
    p.paragraph_format.space_after = Pt(12)
    toc_field(doc)
    body(doc,
         "If the list below shows placeholder text, open the file in Microsoft Word and "
         "press Ctrl+A then F9 (or right-click \u2192 Update Field) to build the table of "
         "contents.", italic=True, size=9)


def main():
    print("Rendering diagrams ...")
    figs = diagrams.render_all()
    for k, v in figs.items():
        print("  ", k, "->", v)

    counter = {"n": 0}

    def next_fig():
        counter["n"] += 1
        return str(counter["n"])

    ctx = {"diagrams": figs, "next_fig": next_fig}

    print("Building document ...")
    doc = Document()
    setup_styles(doc)
    section = doc.sections[0]
    set_margins(section)
    section.different_first_page_header_footer = True
    add_header(section, "XPawSure \u2014 Capstone Defense Study Guide")
    add_page_number_footer(section, TITLE)

    cover(doc)
    toc_page(doc)

    for mod in (chapters_01_03, chapters_04_05, chapters_06_08,
                chapters_09_10, chapters_11_12):
        print("  chapter module:", mod.__name__)
        mod.build(doc, ctx)

    print("Figures placed:", counter["n"])
    doc.save(str(OUT))
    print("Saved:", OUT)
    print("Size:", OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()

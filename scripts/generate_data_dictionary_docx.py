"""Generate DATA_DICTIONARY.docx from DATA_DICTIONARY.md.

Usage (from repo root):
    .venv/Scripts/python.exe scripts/generate_data_dictionary_docx.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "database" / "DATA_DICTIONARY.md"
OUT = ROOT / "docs" / "database" / "DATA_DICTIONARY.docx"

HEADER_BG = "E8A05A"  # orange header band matching the original doc
FONT = "Times New Roman"
BODY_PT = 8


def parse_md(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    meta: list[str] = []
    conventions: list[str] = []
    enums: list[list[str]] = []
    tables: list[dict] = []
    relationship: list[str] = []

    i = 0
    n = len(lines)

    # Header blockquote lines (after the H1)
    while i < n and not lines[i].startswith("# Custom"):
        line = lines[i]
        if line.startswith(">"):
            meta.append(line.lstrip("> ").rstrip())
        elif line.startswith("- "):
            conventions.append(line[2:].strip())
        i += 1

    # Enum table
    while i < n and not lines[i].startswith("# Tables"):
        row = _table_row(lines[i])
        if row and row[0] != "Enum Name":
            enums.append(row)
        i += 1

    # Tables section
    while i < n:
        line = lines[i]
        if line.startswith("## "):
            name = line[3:].strip()
            i += 1
            rows: list[list[str]] = []
            notes: list[str] = []
            while i < n and not lines[i].startswith("## ") and not lines[i].startswith("# Relationship"):
                row = _table_row(lines[i])
                if row and row[0] != "Table":
                    rows.append(row)
                elif lines[i].startswith("- "):
                    notes.append(lines[i][2:].strip())
                i += 1
            tables.append({"name": name, "rows": rows, "notes": notes})
            continue
        i += 1

    # Relationship summary (code block at end)
    in_code = False
    for line in lines:
        if line.strip() == "```":
            in_code = not in_code
            continue
        if in_code:
            relationship.append(line)

    return {
        "meta": meta,
        "conventions": conventions,
        "enums": enums,
        "tables": tables,
        "relationship": relationship,
    }


def _table_row(line: str) -> list[str] | None:
    line = line.strip()
    if not line.startswith("|") or set(line) <= set("|-: "):
        return None
    cells = [c.strip() for c in line.strip("|").split("|")]
    return cells


def set_cell_bg(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.makeelement(qn("w:shd"), {qn("w:fill"): hex_color, qn("w:val"): "clear"})
    tc_pr.append(shd)


def set_run(run, *, bold: bool = True, size: int = BODY_PT, color: str | None = None, font: str = FONT) -> None:
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = font
    r = run._element
    r_pr = r.get_or_add_rPr()
    r_fonts = r_pr.get_or_add_rFonts()
    r_fonts.set(qn("w:ascii"), font)
    r_fonts.set(qn("w:hAnsi"), font)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.LEFT

    for j, h in enumerate(headers):
        cell = table.rows[0].cells[j]
        cell.text = ""
        run = cell.paragraphs[0].add_run(h)
        set_run(run, bold=True, size=BODY_PT, color="FFFFFF")
        set_cell_bg(cell, HEADER_BG)

    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell = table.rows[i + 1].cells[j]
            cell.text = ""
            run = cell.paragraphs[0].add_run(val)
            set_run(run, bold=True, size=BODY_PT)

    if widths:
        for j, w in enumerate(widths):
            for row in table.rows:
                row.cells[j].width = Inches(w)

    doc.add_paragraph()


def build(data: dict, out: Path) -> None:
    doc = Document()

    style = doc.styles["Normal"]
    style.font.name = FONT
    style.font.size = Pt(BODY_PT)

    section = doc.sections[0]
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)

    # Title
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = title.add_run("Data Dictionary")
    set_run(run, bold=True, size=20, color=HEADER_BG)

    # Meta lines
    for line in data["meta"]:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        if ":" in line:
            label, _, value = line.partition(":")
            r1 = p.add_run(label.strip() + ": ")
            set_run(r1, bold=True, size=BODY_PT)
            r2 = p.add_run(value.strip())
            set_run(r2, size=BODY_PT)
        else:
            r = p.add_run(line)
            set_run(r, size=BODY_PT)

    doc.add_paragraph()

    # Conventions
    h = doc.add_paragraph()
    r = h.add_run("Conventions")
    set_run(r, bold=True, size=11, color=HEADER_BG)
    for item in data["conventions"]:
        clean = re.sub(r"\*+", "", item)
        p = doc.add_paragraph(style="List Bullet")
        r = p.add_run(clean)
        set_run(r, size=BODY_PT)

    doc.add_paragraph()

    # Enums
    h = doc.add_paragraph()
    r = h.add_run("Custom Enum Types")
    set_run(r, bold=True, size=11, color=HEADER_BG)
    add_table(
        doc,
        ["Enum Name", "Values", "Used By"],
        data["enums"],
        widths=[1.8, 3.6, 1.8],
    )

    # Tables
    h = doc.add_paragraph()
    r = h.add_run("Tables")
    set_run(r, bold=True, size=11, color=HEADER_BG)

    for tbl in data["tables"]:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        r = p.add_run(tbl["name"])
        set_run(r, bold=True, size=10, color=HEADER_BG)

        add_table(
            doc,
            ["Table", "Field Name", "Description", "Data Type", "Null Characteristic"],
            tbl["rows"],
            widths=[1.2, 1.8, 2.5, 1.1, 1.1],
        )

        if tbl["notes"]:
            for note in tbl["notes"]:
                clean = re.sub(r"`", "", note)
                p = doc.add_paragraph(style="List Bullet")
                r = p.add_run(clean)
                set_run(r, size=BODY_PT)

    # Relationship summary
    if data["relationship"]:
        doc.add_page_break()
        h = doc.add_paragraph()
        r = h.add_run("Relationship Summary")
        set_run(r, bold=True, size=11, color=HEADER_BG)
        for line in data["relationship"]:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.space_before = Pt(0)
            r = p.add_run(line if line else " ")
            set_run(r, size=7, font="Consolas")

    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)
    print(f"Wrote {out}")


def main() -> int:
    if not SRC.exists():
        print(f"Missing {SRC}", file=sys.stderr)
        return 1
    data = parse_md(SRC)
    print(f"Parsed {len(data['enums'])} enums, {len(data['tables'])} tables")
    build(data, OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

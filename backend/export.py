"""Exportación del análisis de la jornada a .md y .docx (python-docx).

El conversor a Word cubre el Markdown que produce el análisis: títulos (#–####), párrafos con
**negrita**, *cursiva* y `código`, listas con viñetas y numeradas (con anidación), tablas GFM,
citas y líneas horizontales. No sigue enlaces ni descarga imágenes.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORMATS = {"md": ("Markdown", ".md"), "docx": ("Word", ".docx")}

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBERED = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_INLINE = re.compile(r"(\*\*(?P<b>.+?)\*\*|__(?P<b2>.+?)__|`(?P<code>[^`]+)`"
                     r"|(?<![\w*])\*(?P<i>[^*\s][^*]*?)\*(?!\w)|(?<![\w_])_(?P<i2>[^_\s][^_]*?)_(?!\w)"
                     r"|\[(?P<link>[^\]]+)\]\((?P<href>[^)\s]+)\))")


# --------------------------------------------------------------------------- bloques

@dataclass
class Block:
    kind: str  # heading | paragraph | bullet | number | table | quote | rule
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)


def _split_row(line: str) -> list[str]:
    cells = line.strip()
    if cells.startswith("|"):
        cells = cells[1:]
    if cells.endswith("|") and not cells.endswith("\\|"):
        cells = cells[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", cells)]


def parse_blocks(markdown: str) -> list[Block]:
    lines = markdown.replace("\r\n", "\n").split("\n")
    blocks: list[Block] = []
    paragraph: list[str] = []
    in_code = False
    code: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Block("paragraph", " ".join(s.strip() for s in paragraph)))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush()
            if in_code:
                blocks.append(Block("code", "\n".join(code)))
                code = []
            in_code = not in_code
            i += 1
            continue
        if in_code:
            code.append(line)
            i += 1
            continue
        if not line.strip():
            flush()
        elif m := _HEADING.match(line):
            flush()
            blocks.append(Block("heading", m.group(2), level=len(m.group(1))))
        elif _RULE.match(line):
            flush()
            blocks.append(Block("rule"))
        elif "|" in line and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            flush()
            rows = [_split_row(line)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_split_row(lines[i]))
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        elif m := _BULLET.match(line):
            flush()
            blocks.append(Block("bullet", m.group(2), level=len(m.group(1).expandtabs(4)) // 2))
        elif m := _NUMBERED.match(line):
            flush()
            blocks.append(Block("number", m.group(2), level=len(m.group(1).expandtabs(4)) // 2))
        elif line.lstrip().startswith(">"):
            flush()
            blocks.append(Block("quote", line.lstrip()[1:].strip()))
        elif blocks and blocks[-1].kind in ("bullet", "number") and line.startswith((" ", "\t")) and not paragraph:
            blocks[-1].text += " " + line.strip()  # continuación de un ítem de lista
        else:
            paragraph.append(line)
        i += 1
    flush()
    if in_code and code:
        blocks.append(Block("code", "\n".join(code)))
    return blocks


def inline_runs(text: str) -> list[tuple[str, dict[str, bool]]]:
    """Texto con formato en línea → [(texto, {"bold", "italic", "code"})]."""
    runs: list[tuple[str, dict[str, bool]]] = []
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], {}))
        if m.group("b") or m.group("b2"):
            for inner, fmt in inline_runs(m.group("b") or m.group("b2")):
                runs.append((inner, {**fmt, "bold": True}))
        elif m.group("i") or m.group("i2"):
            for inner, fmt in inline_runs(m.group("i") or m.group("i2")):
                runs.append((inner, {**fmt, "italic": True}))
        elif m.group("code"):
            runs.append((m.group("code"), {"code": True}))
        else:
            runs.append((f"{m.group('link')} ({m.group('href')})", {}))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], {}))
    return [(t.replace("<br>", "\n").replace("<br/>", "\n"), f) for t, f in runs if t]


# --------------------------------------------------------------------------- Word

def _add_runs(paragraph: Any, text: str) -> None:
    from docx.shared import Pt

    for chunk, fmt in inline_runs(text):
        run = paragraph.add_run(chunk)
        run.bold = fmt.get("bold") or None
        run.italic = fmt.get("italic") or None
        if fmt.get("code"):
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)


def _list_style(document: Any, kind: str, level: int) -> str:
    base = "List Bullet" if kind == "bullet" else "List Number"
    name = base if level == 0 else f"{base} {min(level + 1, 3)}"
    try:
        document.styles[name]
    except KeyError:
        return base
    return name


def markdown_to_docx(markdown: str, title: str | None = None) -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Pt

    document = Document()
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    if title:
        document.core_properties.title = title
    document.core_properties.author = "Estudio Turnos"

    for block in parse_blocks(markdown):
        if block.kind == "heading":
            heading = document.add_heading(level=min(block.level - 1, 4) if block.level > 1 else 0)
            _add_runs(heading, block.text)
        elif block.kind == "paragraph":
            _add_runs(document.add_paragraph(), block.text)
        elif block.kind in ("bullet", "number"):
            _add_runs(document.add_paragraph(style=_list_style(document, block.kind, block.level)), block.text)
        elif block.kind == "quote":
            _add_runs(document.add_paragraph(style="Quote"), block.text)
        elif block.kind == "code":
            p = document.add_paragraph()
            run = p.add_run(block.text)
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        elif block.kind == "rule":
            document.add_paragraph("―" * 20)
        elif block.kind == "table" and block.rows:
            width = max(len(r) for r in block.rows)
            table = document.add_table(rows=len(block.rows), cols=width)
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for r, row in enumerate(block.rows):
                for c in range(width):
                    cell = table.cell(r, c)
                    cell.text = ""
                    _add_runs(cell.paragraphs[0], row[c] if c < len(row) else "")
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            document.add_paragraph()

    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def export_bytes(fmt: str, markdown: str, title: str | None = None) -> bytes:
    if fmt == "md":
        return markdown.encode("utf-8")
    if fmt == "docx":
        return markdown_to_docx(markdown, title)
    raise ValueError("unsupported_format")


def write_export(target: Path, fmt: str, markdown: str, title: str | None = None) -> Path:
    data = export_bytes(fmt, markdown, title)
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    return target

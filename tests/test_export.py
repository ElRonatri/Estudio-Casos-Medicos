from __future__ import annotations

from io import BytesIO

from docx import Document

from export import export_bytes, inline_runs, markdown_to_docx, parse_blocks

SAMPLE = """# Análisis del turno — martes 15 de diciembre de 2026

_Generado el 15-12-2026 20:00 con Claude. Material docente._

## Resumen del turno
Turno de urgencia con **dos** casos y una *duda* sobre `PCR`.

## Análisis por caso
### caso_a
- **Puntos clave:** dolor en FID
  que se prolonga en una segunda línea
- **Diferenciales:**
  - Apendicitis aguda
  - Torsión anexial

## Temas a estudiar
| Prioridad | Tema | Por qué |
|:--|---|--:|
| Alta | Apendicitis en embarazo | Brecha en el caso A |
| Media | Escalas \\| scores | Duda frecuente |

## Preguntas de repaso
1. ¿Qué escala usas?
   **Respuesta:** Alvarado.
2. Segunda pregunta

> Nota: verificar.

---
Ver [guía MINSAL](https://www.minsal.cl).
"""


def test_parse_blocks_kinds() -> None:
    kinds = [b.kind for b in parse_blocks(SAMPLE)]
    assert kinds[:4] == ["heading", "paragraph", "heading", "paragraph"]
    assert kinds.count("table") == 1 and kinds.count("quote") == 1 and kinds.count("rule") == 1
    bullets = [b for b in parse_blocks(SAMPLE) if b.kind == "bullet"]
    assert [b.level for b in bullets] == [0, 0, 1, 1]
    assert bullets[0].text.endswith("que se prolonga en una segunda línea")
    numbers = [b for b in parse_blocks(SAMPLE) if b.kind == "number"]
    assert numbers[0].text == "¿Qué escala usas? **Respuesta:** Alvarado."
    table = next(b for b in parse_blocks(SAMPLE) if b.kind == "table")
    assert table.rows[0] == ["Prioridad", "Tema", "Por qué"]
    assert table.rows[2][1] == "Escalas | scores"


def test_inline_runs() -> None:
    runs = inline_runs("Turno con **dos** casos, *duda* y `PCR` ver [guía](https://x.cl)")
    assert ("dos", {"bold": True}) in runs and ("duda", {"italic": True}) in runs
    assert ("PCR", {"code": True}) in runs and ("guía (https://x.cl)", {}) in runs
    assert inline_runs("5*3 y 4*2") == [("5*3 y 4*2", {})]  # asteriscos sueltos no son cursiva


def test_docx_content() -> None:
    doc = Document(BytesIO(markdown_to_docx(SAMPLE, title="Análisis")))
    styles = [(p.style.name, p.text) for p in doc.paragraphs if p.text]
    assert styles[0] == ("Title", "Análisis del turno — martes 15 de diciembre de 2026")
    assert ("Heading 1", "Resumen del turno") in styles and ("Heading 2", "caso_a") in styles
    assert any(s.startswith("List Bullet") and t == "Torsión anexial" for s, t in styles)
    assert any(s.startswith("List Number") and t.startswith("¿Qué escala") for s, t in styles)
    resumen = next(p for p in doc.paragraphs if p.text.startswith("Turno de urgencia"))
    assert [r.text for r in resumen.runs if r.bold] == ["dos"]
    table = doc.tables[0]
    assert table.cell(0, 0).paragraphs[0].runs[0].bold and table.cell(1, 1).text == "Apendicitis en embarazo"
    assert doc.core_properties.title == "Análisis"
    assert "**" not in "\n".join(p.text for p in doc.paragraphs)


def test_export_bytes_md() -> None:
    assert export_bytes("md", "# Hola") == b"# Hola"
    assert markdown_to_docx("")[:2] == b"PK"

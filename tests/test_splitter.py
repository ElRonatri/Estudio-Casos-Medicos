"""Separación por día de historias de hospitalización (todas inventadas)."""

from __future__ import annotations

from datetime import date

import pytest

from splitter import (
    HEADER_KEY,
    MAX_SOURCE_CHARS,
    clean_source,
    find_date,
    fold,
    normalize_text,
    plain,
    split_history,
)

TODAY = date(2026, 12, 17)

# Como lo exporta Anonimize Medical: títulos ##, rótulos «- **X:** y», marcas de página.
MARKDOWN = """# HOSPITAL [ORGANIZACION]

- **Paciente:** [PACIENTE]
- **Fecha de ingreso:** 14/12/2026

## INGRESO MÉDICO

- **Fecha:** 14/12/2026 10:32

Mujer de 78 años con fiebre y tos. Control 20/12/2026 en policlínico.

---

*Página 2*

## EVOLUCIÓN MÉDICA

- **Servicio:** Medicina
- **Fecha:** 15/12/2026 08:10

Afebril. Mantiene ceftriaxona.

| Fecha | Hb |
| --- | --- |
| 15/12/2026 | 12 |
| 16/12/2026 | 12,4 |

## EVOLUCIÓN MÉDICA

- **Fecha:** 15/12/2026 19:40

Nota de tarde.

## EVOLUCIÓN MÉDICA

- **Fecha:** 16/12/2026 09:00

Mejor. Alta probable.
"""

# Texto plano, del más reciente al más antiguo, con fecha al inicio de la línea.
REVERSE = """Servicio de Medicina — Hoja de evolución
Página 1 de 3
17-12-2026 09:15 Evolución médica
Estable, sin fiebre.
Página 2 de 3
16-12-2026 08:40 Evolución médica
Persiste tos.
Página 3 de 3
15-12-2026 22:05 Ingreso a sala
Ingresa desde urgencia.
"""


def keys(result):
    return [p.key for p in result.parts]


def part(result, key):
    return next(p for p in result.parts if p.key == key)


# --------------------------------------------------------------------------- utilidades

def test_find_date_formats():
    assert find_date("Fecha: 15/12/2026 10:00") == (date(2026, 12, 15), 7)
    assert find_date("15-12-2026")[0] == date(2026, 12, 15)
    assert find_date("15.12.2026")[0] == date(2026, 12, 15)
    assert find_date("15/12/26")[0] == date(2026, 12, 15)
    assert find_date("2026-12-15 08:00")[0] == date(2026, 12, 15)
    assert find_date("Evolución 15 de diciembre de 2026")[0] == date(2026, 12, 15)
    assert find_date("el 3 de Septiembre del 2026")[0] == date(2026, 9, 3)


def test_find_date_takes_the_first_one():
    assert find_date("2026-12-16 control del 15/12/2026") == (date(2026, 12, 16), 0)
    assert find_date("Ingreso 14/12/2026, revisado 2026-12-15")[0] == date(2026, 12, 14)


@pytest.mark.parametrize("text", ["32/12/2026", "15/13/2026", "29/02/2026", "15/12/1890",
                                  "versión 1.2.3", "dosis 10/12 mg", "sin fecha", "12.345.678-5"])
def test_find_date_rejects_non_dates(text):
    assert find_date(text) is None


def test_fold_and_plain():
    assert fold("EVOLUCIÓN Médica") == "evolucion medica"
    assert plain("## **EVOLUCIÓN**  médica") == "EVOLUCIÓN médica"
    assert plain("- **Fecha:** 15/12/2026") == "Fecha: 15/12/2026"
    assert plain("> 1. nota") == "1. nota"


def test_clean_source_drops_page_marks():
    lines = clean_source("a\n\n---\n\n*Página 2*\n\nb\nPágina 3 de 9\nPág. 4/9\n===== Página 5 =====\nc\r\n")
    assert [line for line in lines if line] == ["a", "b", "c"]


def test_clean_source_keeps_a_rule_that_is_not_a_page_break():
    assert "---" in clean_source("a\n\n---\n\nb")


def test_normalize_text_ignores_spacing_only():
    assert normalize_text("a  b\r\n\n\nc  \n") == normalize_text("a b\nc")
    assert normalize_text("a b") != normalize_text("a c")


# --------------------------------------------------------------------------- separación

def test_markdown_export_is_split_by_day():
    result = split_history(MARKDOWN, today=TODAY)
    assert keys(result) == [HEADER_KEY, "2026-12-14", "2026-12-15", "2026-12-16"]
    assert result.warnings == []

    header = part(result, HEADER_KEY)
    assert "[PACIENTE]" in header.text and "INGRESO" not in header.text

    ingreso = part(result, "2026-12-14")
    assert ingreso.text.startswith("## INGRESO MÉDICO")
    assert ingreso.title == "INGRESO MÉDICO"
    assert "Control 20/12/2026" in ingreso.text  # una mención en el texto no corta la nota
    assert "Página" not in ingreso.text and "---" not in ingreso.text

    day15 = part(result, "2026-12-15")
    assert day15.notes == 2
    assert day15.text.startswith("## EVOLUCIÓN MÉDICA\n\n- **Servicio:** Medicina")
    assert "| 16/12/2026 | 12,4 |" in day15.text  # las filas de tablas no cortan
    assert "Nota de tarde." in day15.text
    assert day15.text.index("08:10") < day15.text.index("19:40")

    assert part(result, "2026-12-16").text.strip().endswith("Mejor. Alta probable.")


def test_nothing_is_lost():
    result = split_history(MARKDOWN, today=TODAY)
    joined = "\n".join(p.text for p in result.parts)
    for line in clean_source(MARKDOWN):
        assert line in joined


def test_reverse_chronological_plain_text():
    result = split_history(REVERSE, today=TODAY)
    assert keys(result) == [HEADER_KEY, "2026-12-15", "2026-12-16", "2026-12-17"]
    assert part(result, HEADER_KEY).text.strip() == "Servicio de Medicina — Hoja de evolución"
    assert part(result, "2026-12-15").text.startswith("15-12-2026 22:05 Ingreso a sala")
    assert "Página" not in "".join(p.text for p in result.parts)


def test_several_notes_on_one_day_are_merged_in_order():
    text = ("INGRESO 14/12/2026\nA\nEVOLUCIÓN 15/12/2026 08:00\nB\nINTERCONSULTA 15/12/2026 12:00\nC\n"
            "EVOLUCIÓN 15/12/2026 20:00\nD\n")
    result = split_history(text, today=TODAY)
    assert keys(result) == ["2026-12-14", "2026-12-15"]
    day = part(result, "2026-12-15")
    assert day.notes == 3
    assert [line for line in day.text.splitlines() if len(line) == 1] == ["B", "C", "D"]


def test_long_spanish_dates():
    text = "Evolución del 15 de diciembre de 2026\nA\nEvolución del 16 de diciembre de 2026\nB\n"
    assert keys(split_history(text, today=TODAY)) == ["2026-12-15", "2026-12-16"]


def test_birth_and_episode_dates_never_open_a_note():
    text = ("Fecha de nacimiento: 01/02/1950\nF. Nac.: 01/02/1950\nFecha de ingreso: 14/12/2026\n"
            "F. egreso: 16/12/2026\nEVOLUCIÓN 15/12/2026\nA\n")
    result = split_history(text, today=TODAY)
    assert keys(result) == [HEADER_KEY, "2026-12-15"]
    assert "01/02/1950" in part(result, HEADER_KEY).text


def test_a_repeated_identical_line_counts_once():
    text = "EVOLUCIÓN 15/12/2026\nA\nEVOLUCIÓN 15/12/2026\nB\nEVOLUCIÓN 16/12/2026\nC\n"
    result = split_history(text, today=TODAY)
    assert keys(result) == ["2026-12-15", "2026-12-16"]
    assert part(result, "2026-12-15").notes == 1
    assert "B" in part(result, "2026-12-15").text


def test_long_lines_and_late_dates_are_not_headers():
    text = ("EVOLUCIÓN 15/12/2026\n" + "Se conversa con familia y se acuerda control " * 4 + "el 20/12/2026.\n"
            "Paciente refiere que desde hace varias semanas (aprox. 10/11/2026) tiene tos\n")
    assert keys(split_history(text, today=TODAY)) == ["2026-12-15"]


def test_date_after_unrelated_text_is_ignored():
    text = "EVOLUCIÓN 15/12/2026\nHb de 12 el 16/12/2026\n"
    assert keys(split_history(text, today=TODAY)) == ["2026-12-15"]


def test_single_unique_formats_are_all_accepted():
    text = "Ingreso 14/12/2026\nA\nControl 15/12/2026\nB\n"
    assert keys(split_history(text, today=TODAY)) == ["2026-12-14", "2026-12-15"]


def test_no_dates_is_reported():
    result = split_history("Nota sin fechas.\nOtra línea.\n", today=TODAY)
    assert result.parts == [] and result.warnings == ["no_dates"]


def test_empty_document():
    result = split_history("\n\n*Página 1*\n", today=TODAY)
    assert result.parts == [] and result.warnings == []


def test_too_large_document():
    result = split_history("a" * (MAX_SOURCE_CHARS + 1), today=TODAY)
    assert result.parts == [] and result.warnings == ["too_large"]


def test_suspicious_dates_are_warned():
    result = split_history("EVOLUCIÓN 15/12/2026\nA\nEVOLUCIÓN 20/12/2026\nB\n", today=TODAY)
    assert result.warnings == ["future_dates"]
    result = split_history("EVOLUCIÓN 15/01/2026\nA\nEVOLUCIÓN 15/12/2026\nB\n", today=TODAY)
    assert result.warnings == ["wide_span"]


def test_to_json():
    data = split_history(REVERSE, today=TODAY).to_json()
    assert set(data) == {"parts", "warnings"}
    assert set(data["parts"][1]) == {"key", "text", "notes", "title"}
    assert [p.key for p in split_history(REVERSE, today=TODAY).days] == ["2026-12-15", "2026-12-16", "2026-12-17"]


@pytest.mark.parametrize("line", ["Radiografía 16/12/2026: sin condensación", "Anotar 16/12/2026",
                                  "Medicina 16/12/2026", "Diagnóstico 16/12/2026"])
def test_keywords_are_whole_words(line):
    assert keys(split_history(f"EVOLUCIÓN 15/12/2026\nA\n{line}\n", today=TODAY)) == ["2026-12-15"]

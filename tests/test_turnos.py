from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from turnos import (
    ANALYSIS_FILE,
    CONSULTAS_FILE,
    TurnosError,
    TurnosRepo,
    default_root,
    valid_case_name,
    valid_day,
)

from .conftest import CASE_TEXT


def test_default_root_is_documents_turnos() -> None:
    assert default_root().name == "Turnos"


@pytest.mark.parametrize("day,ok", [
    ("2026-12-16", True), ("2024-02-29", True), ("2026-02-30", False), ("2026-1-5", False),
    ("../2026-12-16", False), ("2026-12-16/..", False), ("", False), (None, False), (20261216, False),
])
def test_valid_day(day: object, ok: bool) -> None:
    assert valid_day(day) is ok


@pytest.mark.parametrize("name,ok", [
    ("caso_1.md", True), ("Caso 2 - dolor.MD", True), ("analisis.md", False), ("ANALISIS.md", False),
    ("../caso.md", False), ("sub/caso.md", False), ("sub\\caso.md", False), ("C:caso.md", False),
    (".oculto.md", False), ("caso.txt", False), (".md", False), ("caso.md ", False), ("caso\n.md", False),
    ("x" * 300 + ".md", False), (None, False),
])
def test_valid_case_name(name: object, ok: bool) -> None:
    assert valid_case_name(name) is ok


def test_list_days_sorted_and_filtered(repo: TurnosRepo) -> None:
    days = repo.list_days()
    assert [d.day for d in days] == ["2026-12-16", "2026-12-15"]
    assert days[1].cases == 2 and days[1].has_analysis
    assert days[0].cases == 1 and not days[0].has_analysis


def test_list_days_missing_root(tmp_path: Path) -> None:
    repo = TurnosRepo(tmp_path / "no-existe")
    assert not repo.exists()
    assert repo.list_days() == []


def test_list_and_read_cases(repo: TurnosRepo) -> None:
    names = [c.name for c in repo.list_cases("2026-12-15")]
    assert sorted(names) == ["caso_a.md", "caso_b.md"]  # sin analisis.md ni notas.txt
    assert repo.read_case("2026-12-15", "caso_a.md") == CASE_TEXT


def test_read_case_strips_bom(repo: TurnosRepo, root: Path) -> None:
    (root / "2026-12-16" / "bom.md").write_bytes("\ufeff# Con BOM\n".encode())
    assert repo.read_case("2026-12-16", "bom.md") == "# Con BOM\n"


@pytest.mark.parametrize("day,name,code", [
    ("2026-12-15", "../2026-12-16/caso_c.md", "invalid_case"),
    ("2026-12-15", "analisis.md", "invalid_case"),
    ("2026-12-15", "no_existe.md", "case_not_found"),
    ("2026-12-14", "caso_a.md", "day_not_found"),
    ("..", "caso_a.md", "invalid_day"),
])
def test_read_case_rejects_bad_paths(repo: TurnosRepo, day: str, name: str, code: str) -> None:
    with pytest.raises(TurnosError) as info:
        repo.read_case(day, name)
    assert info.value.code == code


def test_symlink_outside_day_is_rejected(repo: TurnosRepo, root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "fuera.md"
    outside.write_text("secreto", encoding="utf-8")
    link = root / "2026-12-15" / "enlace.md"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("sin permiso para crear enlaces simbólicos")
    with pytest.raises(TurnosError):
        repo.read_case("2026-12-15", "enlace.md")


def test_case_too_large(repo: TurnosRepo, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import turnos

    monkeypatch.setattr(turnos, "MAX_CASE_BYTES", 10)
    with pytest.raises(TurnosError) as info:
        repo.read_case("2026-12-15", "caso_a.md")
    assert info.value.code == "case_too_large"


def test_append_and_read_consultas(repo: TurnosRepo, root: Path) -> None:
    when = datetime(2026, 12, 15, 9, 30, 5)
    record = repo.append_consulta("2026-12-15", "caso_a.md", "¿Qué estudiar?", "Respuesta «con» tildes", when)
    repo.append_consulta("2026-12-15", "caso_b.md", "Otra", "Otra respuesta")
    assert record == {"hora": "2026-12-15T09:30:05", "archivo": "caso_a.md",
                      "pregunta": "¿Qué estudiar?", "respuesta": "Respuesta «con» tildes"}
    lines = (root / "2026-12-15" / CONSULTAS_FILE).read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0]) == record
    assert "tildes" in lines[0] and "\\u" not in lines[0]  # UTF-8 legible, no escapado
    assert repo.read_consultas("2026-12-15", "caso_a.md") == [record]
    assert len(repo.read_consultas("2026-12-15")) == 2
    cases = {c.name: c.consultas for c in repo.list_cases("2026-12-15")}
    assert cases == {"caso_a.md": 1, "caso_b.md": 1}
    assert repo.list_days()[1].consultas == 2


def test_consultas_tolerates_damaged_lines(repo: TurnosRepo, root: Path) -> None:
    path = root / "2026-12-15" / CONSULTAS_FILE
    path.write_text('{"hora": "x", "archivo": "caso_a.md"\nbasura\n[1, 2]\n', encoding="utf-8")
    assert repo.read_consultas("2026-12-15") == []
    # La línea a medias (sin salto final) no se mezcla con la nueva.
    repo.append_consulta("2026-12-15", "caso_a.md", "p", "r")
    assert [r["pregunta"] for r in repo.read_consultas("2026-12-15")] == ["p"]


def test_append_consulta_requires_existing_case(repo: TurnosRepo) -> None:
    with pytest.raises(TurnosError):
        repo.append_consulta("2026-12-15", "no_existe.md", "p", "r")


def test_analysis_roundtrip(repo: TurnosRepo, root: Path) -> None:
    assert repo.read_analysis("2026-12-16") is None
    repo.write_analysis("2026-12-16", "# Análisis\n\nTexto")
    assert repo.read_analysis("2026-12-16") == "# Análisis\n\nTexto"
    assert (root / "2026-12-16" / ANALYSIS_FILE).is_file()
    assert not list((root / "2026-12-16").glob("*.tmp"))
    assert repo.list_days()[0].has_analysis
    # el análisis no cuenta como caso
    assert [c.name for c in repo.list_cases("2026-12-16")] == ["caso_c.md"]

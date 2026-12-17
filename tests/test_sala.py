"""Casos de sala: carpeta por caso, importación y reimportación, estado y consultas."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from sala import (
    HEADER_FILE,
    SALA_DIR,
    STATE_DISCHARGED,
    STATE_OPEN,
    STATUS_CHANGED,
    STATUS_NEW,
    STATUS_SAME,
    SalaRepo,
    length_of_stay,
    valid_case_id,
    validate_parts,
)
from splitter import HEADER_KEY
from turnos import CONSULTAS_FILE, MAX_CASE_BYTES, TurnosError, TurnosRepo

FIRST = [
    {"key": HEADER_KEY, "text": "# Datos\n"},
    {"key": "2026-12-14", "text": "## INGRESO\n\nA\n"},
    {"key": "2026-12-15", "text": "## EVOLUCIÓN\n\nB\n"},
]


@pytest.fixture()
def repo(tmp_path):
    return SalaRepo(tmp_path)


def code(exc_info):
    return exc_info.value.code


# --------------------------------------------------------------------------- validación

@pytest.mark.parametrize("case_id", ["cama12_neumonia", "Cama 12", "caso-3", "ñandú", "a" * 80, "x.y"])
def test_valid_case_ids(case_id):
    assert valid_case_id(case_id)


@pytest.mark.parametrize("case_id", ["", " a", "a ", "a.", ".oculto", "..", "a/b", "a\\b", "a:b", "a*", "a\nb",
                                     "con", "CON.txt", "lpt1", "a" * 81, None, 3])
def test_invalid_case_ids(case_id):
    assert not valid_case_id(case_id)


def test_validate_parts():
    assert validate_parts([{"key": "2026-12-14", "text": "A"}]) == [("2026-12-14", "A\n")]
    # una parte vacía se ignora, pero al menos una debe tener texto
    assert validate_parts([{"key": HEADER_KEY, "text": "  "}, {"key": "2026-12-14", "text": "A\n"}]) == [
        ("2026-12-14", "A\n")]


@pytest.mark.parametrize("parts", [
    [], {}, "x", [1], [{"key": "2026-13-01", "text": "A"}], [{"key": "../x", "text": "A"}],
    [{"key": "2026-12-14", "text": 3}], [{"key": "2026-12-14", "text": "A"}, {"key": "2026-12-14", "text": "B"}],
    [{"key": HEADER_KEY, "text": " "}], [{"key": "2026-12-14", "text": "A"}] * 401,
])
def test_validate_parts_rejects(parts):
    with pytest.raises(TurnosError) as exc:
        validate_parts(parts)
    assert code(exc) == "invalid_parts"


def test_validate_parts_size_limit():
    with pytest.raises(TurnosError) as exc:
        validate_parts([{"key": "2026-12-14", "text": "a" * (MAX_CASE_BYTES + 1)}])
    assert code(exc) == "case_too_large"


def test_length_of_stay():
    assert length_of_stay(None, None, None) == 0
    assert length_of_stay("2026-12-14", "2026-12-14", None) == 1
    assert length_of_stay("2026-12-14", "2026-12-16", None) == 3
    assert length_of_stay("2026-12-14", "2026-12-16", "2026-12-20") == 7


# --------------------------------------------------------------------------- rutas

def test_case_dir_stays_inside_sala(repo, tmp_path):
    assert repo.case_dir("cama12") == tmp_path / SALA_DIR / "cama12"
    for bad in ["..", "../x", "a/b"]:
        with pytest.raises(TurnosError) as exc:
            repo.case_dir(bad)
        assert code(exc) == "invalid_case"


def test_missing_case(repo):
    for call in (repo.read_parts, repo.read_consultas, repo.read_analysis, repo.summary):
        with pytest.raises(TurnosError) as exc:
            call("nada")
        assert code(exc) == "case_not_found"


def test_sala_folder_is_not_a_turno(repo, tmp_path):
    repo.apply_import("cama12", FIRST)
    assert TurnosRepo(tmp_path).list_days() == []


# --------------------------------------------------------------------------- importación

def test_first_import_creates_the_case(repo, tmp_path):
    assert repo.compare_import("cama12", FIRST) == [
        {"key": HEADER_KEY, "status": STATUS_NEW},
        {"key": "2026-12-14", "status": STATUS_NEW},
        {"key": "2026-12-15", "status": STATUS_NEW},
    ]
    assert repo.apply_import("cama12", FIRST) == {"added": 3, "replaced": 0, "same": 0, "kept": 0}
    folder = tmp_path / SALA_DIR / "cama12"
    assert sorted(p.name for p in folder.iterdir()) == ["2026-12-14.md", "2026-12-15.md", HEADER_FILE]
    assert repo.read_parts("cama12") == {HEADER_KEY: "# Datos\n", "2026-12-14": "## INGRESO\n\nA\n",
                                         "2026-12-15": "## EVOLUCIÓN\n\nB\n"}


def test_reimport_adds_new_days_and_reports_changes(repo):
    repo.apply_import("cama12", FIRST)
    second = [
        {"key": HEADER_KEY, "text": "# Datos\n"},
        {"key": "2026-12-14", "text": "## INGRESO\n\n\nA   \n"},          # sólo cambian espacios
        {"key": "2026-12-15", "text": "## EVOLUCIÓN\n\nB completada\n"},  # nota completada después
        {"key": "2026-12-16", "text": "## EVOLUCIÓN\n\nC\n"},
    ]
    assert [r["status"] for r in repo.compare_import("cama12", second)] == [
        STATUS_SAME, STATUS_SAME, STATUS_CHANGED, STATUS_NEW]

    # Sin pedir reemplazo, lo distinto se conserva como estaba.
    assert repo.apply_import("cama12", second) == {"added": 1, "replaced": 0, "same": 2, "kept": 1}
    parts = repo.read_parts("cama12")
    assert parts["2026-12-15"] == "## EVOLUCIÓN\n\nB\n"
    assert parts["2026-12-16"] == "## EVOLUCIÓN\n\nC\n"
    assert parts["2026-12-14"] == "## INGRESO\n\nA\n"  # lo igual no se reescribe

    assert repo.apply_import("cama12", second, replace=["2026-12-15"]) == {
        "added": 0, "replaced": 1, "same": 3, "kept": 0}
    assert repo.read_parts("cama12")["2026-12-15"] == "## EVOLUCIÓN\n\nB completada\n"


def test_reimport_never_deletes_days(repo):
    repo.apply_import("cama12", FIRST)
    repo.apply_import("cama12", [{"key": "2026-12-16", "text": "C"}])
    assert list(repo.read_parts("cama12")) == [HEADER_KEY, "2026-12-14", "2026-12-15", "2026-12-16"]


def test_apply_import_validates_replace(repo):
    with pytest.raises(TurnosError):
        repo.apply_import("cama12", FIRST, replace="2026-12-15")
    with pytest.raises(TurnosError):
        repo.apply_import("cama12", FIRST, replace=[1])


# --------------------------------------------------------------------------- listado y estado

def test_list_cases(repo):
    assert repo.list_cases() == []
    repo.apply_import("antiguo", [{"key": "2026-11-01", "text": "A"}])
    repo.apply_import("cama12", FIRST)
    repo.apply_import("cama3", [{"key": "2026-12-10", "text": "A"}])
    repo.set_state("cama3", STATE_DISCHARGED, "2026-12-12")
    repo.append_consulta("cama12", "¿Diferenciales?", "Respuesta")
    repo.write_analysis("cama12", "# Análisis\n")

    cases = repo.list_cases()
    assert [c.id for c in cases] == ["cama12", "antiguo", "cama3"]  # en curso primero
    cama12 = cases[0].to_json()
    assert {k: cama12[k] for k in ("estado", "alta", "dias", "primero", "ultimo", "estadia", "consultas",
                                   "has_analysis")} == {
        "estado": STATE_OPEN, "alta": None, "dias": 2, "primero": "2026-12-14", "ultimo": "2026-12-15",
        "estadia": 2, "consultas": 1, "has_analysis": True}
    assert cases[2].estado == STATE_DISCHARGED and cases[2].alta == "2026-12-12" and cases[2].estadia == 3


def test_list_ignores_invalid_folders_and_files(repo, tmp_path):
    repo.apply_import("cama12", FIRST)
    (tmp_path / SALA_DIR / ".oculto").mkdir()
    (tmp_path / SALA_DIR / "suelto.md").write_text("x")
    (tmp_path / SALA_DIR / "cama12" / "notas.md").write_text("x")
    (tmp_path / SALA_DIR / "cama12" / "2026-13-01.md").write_text("x")
    assert [c.id for c in repo.list_cases()] == ["cama12"]
    assert repo.summary("cama12").dias == 2
    assert list(repo.read_parts("cama12")) == [HEADER_KEY, "2026-12-14", "2026-12-15"]


def test_empty_case(repo):
    repo.create_case("nuevo")
    summary = repo.summary("nuevo")
    assert (summary.dias, summary.primero, summary.estadia) == (0, None, 0)
    with pytest.raises(TurnosError) as exc:
        repo.create_case("nuevo")
    assert code(exc) == "case_exists"


def test_state(repo, tmp_path):
    repo.apply_import("cama12", FIRST)
    assert repo.set_state("cama12", STATE_DISCHARGED, "2026-12-16").alta == "2026-12-16"
    assert repo.set_state("cama12", STATE_OPEN, "2026-12-16").alta is None
    for estado, alta in [("otro", None), (STATE_DISCHARGED, None), (STATE_DISCHARGED, "16/12/2026")]:
        with pytest.raises(TurnosError):
            repo.set_state("cama12", estado, alta)


def test_damaged_state_file_means_open(repo, tmp_path):
    repo.apply_import("cama12", FIRST)
    state = tmp_path / SALA_DIR / "cama12" / "caso.json"
    for content in ["{no json", "[]", json.dumps({"estado": "alta", "alta": "ayer"}), json.dumps({"estado": 3})]:
        state.write_text(content)
        summary = repo.summary("cama12")
        assert (summary.estado, summary.alta) in [(STATE_OPEN, None), (STATE_DISCHARGED, None)]
    state.write_text(json.dumps({"estado": "alta", "alta": "ayer"}))
    assert repo.summary("cama12").alta is None


# --------------------------------------------------------------------------- edición, consultas, análisis

def test_write_part(repo):
    repo.apply_import("cama12", FIRST)
    repo.write_part("cama12", "2026-12-15", "B editada\n")
    repo.write_part("cama12", "2026-12-16", "agregada a mano\n")
    parts = repo.read_parts("cama12")
    assert parts["2026-12-15"] == "B editada\n" and parts["2026-12-16"] == "agregada a mano\n"
    with pytest.raises(TurnosError):
        repo.write_part("cama12", "notas", "x")
    with pytest.raises(TurnosError):
        repo.write_part("cama12", "2026-12-15", None)
    with pytest.raises(TurnosError) as exc:
        repo.write_part("cama12", "2026-12-15", "a" * (MAX_CASE_BYTES + 1))
    assert code(exc) == "case_too_large"


def test_oversized_part_is_not_read(repo, tmp_path):
    repo.apply_import("cama12", FIRST)
    (tmp_path / SALA_DIR / "cama12" / "2026-12-15.md").write_text("a" * (MAX_CASE_BYTES + 1))
    with pytest.raises(TurnosError) as exc:
        repo.read_parts("cama12")
    assert code(exc) == "case_too_large"


def test_consultas(repo, tmp_path):
    repo.apply_import("cama12", FIRST)
    when = datetime(2026, 12, 15, 10, 30)
    record = repo.append_consulta("cama12", "¿Cambio antibiótico?", "Respuesta", when=when)
    assert record == {"hora": "2026-12-15T10:30:00", "pregunta": "¿Cambio antibiótico?", "respuesta": "Respuesta"}
    path = tmp_path / SALA_DIR / "cama12" / CONSULTAS_FILE
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"hora": "cortada')  # cierre abrupto
    repo.append_consulta("cama12", "Otra", "R2", when=when)
    assert [r["pregunta"] for r in repo.read_consultas("cama12")] == ["¿Cambio antibiótico?", "Otra"]


def test_analysis(repo):
    repo.apply_import("cama12", FIRST)
    assert repo.read_analysis("cama12") is None
    repo.write_analysis("cama12", "# Análisis\n")
    assert repo.read_analysis("cama12") == "# Análisis\n"

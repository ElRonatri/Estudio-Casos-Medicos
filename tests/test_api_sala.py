"""API de los casos de sala: vista previa, importación, lectura, edición y estado."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import api as api_module
from api import MAX_HISTORY_FILE_BYTES, Api
from appdata import PrefStore
from splitter import HEADER_KEY, MAX_SOURCE_CHARS

HISTORY = """# HOSPITAL [ORGANIZACION]

- **Paciente:** [PACIENTE]
- **RUT:** 12.345.678-5

## INGRESO MÉDICO

- **Fecha:** 14/12/2026 10:32

Fiebre y tos.

## EVOLUCIÓN MÉDICA

- **Fecha:** 15/12/2026 08:10

Afebril.
"""


@pytest.fixture
def api(root: Path, tmp_path: Path) -> Api:
    prefs = PrefStore(tmp_path / "prefs.json")
    prefs.set("turnosRoot", str(root))
    return Api(prefs)


class FakeWindow:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def create_file_dialog(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((args, kwargs))
        return self.result


def parts_of(preview: dict[str, Any]) -> list[dict[str, str]]:
    return [{"key": p["key"], "text": p["text"]} for p in preview["parts"]]


def test_preview_history(api: Api) -> None:
    res = api.preview_history(HISTORY)
    assert res["ok"] and res["warnings"] == []
    assert [p["key"] for p in res["parts"]] == [HEADER_KEY, "2026-12-14", "2026-12-15"]
    assert [p["findings"] for p in res["parts"]] == [1, 0, 0]  # el RUT del encabezado
    assert res["parts"][1]["title"] == "INGRESO MÉDICO"


def test_preview_history_errors(api: Api) -> None:
    assert api.preview_history(None) == {"ok": False, "error": "invalid_text"}
    assert api.preview_history("a" * (MAX_SOURCE_CHARS + 1)) == {"ok": False, "error": "history_too_large"}
    assert api.preview_history("sin fechas") == {"ok": True, "parts": [], "warnings": ["no_dates"],
                                                  "whole": "sin fechas\n"}


def test_choose_history_file(api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "_dialog_type", lambda name: name)
    assert api.choose_history_file() == {"ok": False, "error": "no_window"}

    source = tmp_path / "historia.md"
    source.write_text("\ufeff" + HISTORY, encoding="utf-8")
    window = FakeWindow([str(source)])
    api._set_window(window)
    res = api.choose_history_file()
    assert res["ok"] and res["file_name"] == "historia.md" and len(res["parts"]) == 3
    assert res["parts"][0]["text"].startswith("# HOSPITAL")  # sin BOM
    args, kwargs = window.calls[0]
    assert args == ("OPEN",) and kwargs["allow_multiple"] is False

    window.result = None
    assert api.choose_history_file() == {"ok": False, "cancelled": True}


def test_read_history_file_errors(api: Api, tmp_path: Path) -> None:
    assert api.read_history_file(tmp_path / "no-existe.md") == {"ok": False, "error": "read_error"}
    big = tmp_path / "grande.md"
    big.write_bytes(b"a" * (MAX_HISTORY_FILE_BYTES + 1))
    assert api.read_history_file(big) == {"ok": False, "error": "history_too_large"}


def test_import_flow(api: Api, root: Path) -> None:
    parts = parts_of(api.preview_history(HISTORY))
    res = api.compare_import("cama12", parts)
    assert res["ok"] and res["exists"] is False and res["id_findings"] == []
    assert [i["status"] for i in res["items"]] == ["new", "new", "new"]

    counts = {"added": 3, "replaced": 0, "same": 0, "kept": 0}
    assert api.apply_import("cama12", parts) == {"ok": True, "counts": counts}
    assert (root / "Sala" / "cama12" / "2026-12-15.md").is_file()

    # Al día siguiente: el documento trae una nota más y la del 15 completada.
    updated = HISTORY.replace("Afebril.", "Afebril. Buena respuesta.") + (
        "\n## EVOLUCIÓN MÉDICA\n\n- **Fecha:** 16/12/2026 09:00\n\nMejor.\n")
    parts = parts_of(api.preview_history(updated))
    res = api.compare_import("cama12", parts)
    assert res["exists"] and [i["status"] for i in res["items"]] == ["same", "same", "changed", "new"]
    assert api.apply_import("cama12", parts, ["2026-12-15"])["counts"] == {
        "added": 1, "replaced": 1, "same": 2, "kept": 0}

    case = api.read_sala_case("cama12")
    assert case["ok"] and [p["key"] for p in case["parts"]] == [HEADER_KEY, "2026-12-14", "2026-12-15", "2026-12-16"]
    assert "Buena respuesta" in case["parts"][2]["text"]
    assert case["case"]["dias"] == 3 and case["case"]["estadia"] == 3 and case["consultas"] == []

    listed = api.list_sala()
    assert listed["ok"] and listed["root_exists"] and [c["id"] for c in listed["cases"]] == ["cama12"]
    # La carpeta Sala no aparece como un día de turnos.
    assert "Sala" not in [d["day"] for d in api.list_days()["days"]]


def test_case_id_with_identifiable_data_is_flagged(api: Api) -> None:
    res = api.compare_import("12.345.678-5", [{"key": "2026-12-14", "text": "A"}])
    assert res["ok"] and res["id_findings"][0]["kind"] == "rut"


def test_import_errors(api: Api) -> None:
    good = [{"key": "2026-12-14", "text": "A"}]
    assert api.compare_import("../x", good) == {"ok": False, "error": "invalid_case"}
    assert api.compare_import("cama12", []) == {"ok": False, "error": "invalid_parts"}
    assert api.apply_import("cama12", [{"key": "hoy", "text": "A"}]) == {"ok": False, "error": "invalid_parts"}
    assert api.apply_import("cama12", good, "2026-12-14") == {"ok": False, "error": "invalid_parts"}
    assert api.read_sala_case("nada") == {"ok": False, "error": "case_not_found"}


def test_edit_state_and_folder(api: Api, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    api.apply_import("cama12", [{"key": "2026-12-14", "text": "A"}])
    assert api.save_sala_part("cama12", "2026-12-14", "A editada\n") == {"ok": True}
    assert api.save_sala_part("cama12", "notas", "x") == {"ok": False, "error": "invalid_day"}
    assert api.read_sala_case("cama12")["parts"][0]["text"] == "A editada\n"

    res = api.set_sala_state("cama12", "alta", "2026-12-16")
    assert res["ok"] and res["case"]["estado"] == "alta" and res["case"]["estadia"] == 3
    assert api.set_sala_state("cama12", "alta", None) == {"ok": False, "error": "invalid_day"}
    assert api.set_sala_state("cama12", "otro") == {"ok": False, "error": "invalid_state"}
    assert api.set_sala_state("cama12", "en_curso")["case"]["alta"] is None

    opened: list[Path] = []
    monkeypatch.setattr(Api, "_open_in_explorer", lambda self, folder: opened.append(folder) or {"ok": True})
    assert api.open_sala_folder("cama12") == {"ok": True}
    assert opened == [root / "Sala" / "cama12"]
    assert api.open_sala_folder("nada") == {"ok": False, "error": "case_not_found"}
    assert api.open_sala_folder("../x") == {"ok": False, "error": "invalid_case"}


def test_list_sala_without_root(api: Api, tmp_path: Path) -> None:
    api._prefs.set("turnosRoot", str(tmp_path / "no-existe"))
    assert api.list_sala() == {"ok": True, "root_exists": False, "cases": []}

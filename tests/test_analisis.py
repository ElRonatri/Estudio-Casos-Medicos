"""Análisis de la jornada: prompt, control previo, streaming, analisis.md y exportación."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from docx import Document

import prompts
from api import Api
from appdata import PrefStore

from .fake_sdk import FakeQuery, reply

DAY = "2026-12-15"
ANALYSIS = """## Resumen del turno
Turno con 2 casos.

## Temas a estudiar
| Prioridad | Tema | Por qué |
|---|---|---|
| Alta | Apendicitis | Brecha |
"""


@pytest.fixture
def api(root: Path, tmp_path: Path) -> Api:
    prefs = PrefStore(tmp_path / "prefs.json")
    prefs.set("turnosRoot", str(root))
    instance = Api(prefs)
    instance._query_fn = FakeQuery(reply("## Resumen del turno\n", "Turno con 2 casos.\n"))
    return instance


def finish(api: Api, stream_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = api.get_stream(stream_id)
        if state["done"]:
            return state
        time.sleep(0.01)
    raise AssertionError("no terminó")


# --------------------------------------------------------------------------- prompt

def test_analysis_system_prompt_structure() -> None:
    text = prompts.ANALISIS_SYSTEM
    sections = ["## Resumen del turno", "## Análisis por caso", "## Temas a estudiar", "## Esquemas de estudio",
                "## Preguntas de repaso", "## Referencias sugeridas"]
    positions = [text.index(s) for s in sections]
    assert positions == sorted(positions)
    for needed in ("Chile", "urgencia", "pediatría", "gineco-obstetricia", "DOCENTE", "Alta / Media / Baja",
                   "Lo que estuvo bien", "Brechas o dudas", "Diagnósticos diferenciales", "MINSAL", "GES",
                   "Entre 5 y 10", "Verifica estas referencias", "No es una indicación clínica"):
        assert needed in text, needed


def test_build_analisis_prompt_groups_consultas_by_case() -> None:
    cases = [("a.md", "Caso A"), ("b.md", "Caso B")]
    consultas = [{"hora": "2026-12-15T09:30:00", "archivo": "a.md", "pregunta": "¿P1?", "respuesta": "R1"},
                 {"hora": "2026-12-15T11:00:00", "archivo": "otro.md", "pregunta": "¿Huérfana?", "respuesta": "x"}]
    prompt = prompts.build_analisis_prompt(DAY, cases, consultas)
    assert prompt.startswith("Jornada: 2026-12-15. Casos atendidos: 2.")
    a, b = prompt.index("Archivo: a.md"), prompt.index("Archivo: b.md")
    assert a < prompt.index("[09:30] Pregunta: ¿P1?") < b
    assert prompt.count("<caso>") == 2 and prompt.count("<consultas_del_dia>") == 1
    assert "Huérfana" not in prompt


def test_day_label_and_document() -> None:
    assert prompts.day_label("2026-12-16") == "miércoles 16 de diciembre de 2026"
    doc = prompts.analysis_document("lunes 1 de enero de 2027", "## Resumen del turno\nX", "01-01-2027 08:00")
    assert doc.startswith("# Análisis del turno — lunes 1 de enero de 2027\n")
    assert "Material docente" in doc and doc.endswith("X\n")


# --------------------------------------------------------------------------- API

def test_analysis_is_streamed_and_saved(api: Api, root: Path) -> None:
    res = api.start_analisis(DAY)
    assert res["ok"] and res["cases"] == 2
    state = finish(api, res["stream_id"])
    assert state["error"] is None
    saved = (root / DAY / "analisis.md").read_text(encoding="utf-8")
    assert saved == state["result"]["analysis"]
    assert saved.startswith("# Análisis del turno — martes 15 de diciembre de 2026")
    assert "Turno con 2 casos." in saved
    assert api.get_analysis(DAY)["text"] == saved
    call = api._query_fn.calls[0]  # type: ignore[union-attr]
    assert call["options"].system_prompt == prompts.ANALISIS_SYSTEM
    assert "Mujer de 34 años" in call["prompt"] and "# Caso 2" in call["prompt"]


def test_analysis_overwrites_previous(api: Api, root: Path) -> None:
    finish(api, api.start_analisis(DAY)["stream_id"])
    api._query_fn = FakeQuery(reply("## Resumen del turno\nNueva versión"))
    finish(api, api.start_analisis(DAY)["stream_id"])
    assert "Nueva versión" in (root / DAY / "analisis.md").read_text(encoding="utf-8")


def test_analysis_blocked_by_sensitive_data(api: Api, root: Path) -> None:
    (root / DAY / "caso_b.md").write_text("Contacto madre +56 9 8765 4321\n", encoding="utf-8")
    blocked = api.start_analisis(DAY)
    assert blocked["error"] == "sensitive"
    assert [(f["case"], f["segment"], f["kind"]) for f in blocked["findings"]] == [("caso_b.md", "case", "phone")]
    assert api._query_fn.calls == []  # type: ignore[union-attr]
    ok = api.start_analisis(DAY, blocked["token"])
    assert ok["ok"]
    finish(api, ok["stream_id"])


def test_analysis_checks_consultas(api: Api) -> None:
    api._repo().append_consulta(DAY, "caso_a.md", "correo de la paciente: x@y.cl", "No lo uses.")
    blocked = api.start_analisis(DAY)
    assert [(f["segment"], f["kind"]) for f in blocked["findings"]] == [("history", "email")]


def test_analysis_errors(api: Api, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (root / "2026-12-17").mkdir()
    assert api.start_analisis("2026-12-17") == {"ok": False, "error": "no_cases"}
    assert api.start_analisis("2026-12-18") == {"ok": False, "error": "day_not_found"}
    assert api.start_analisis("x") == {"ok": False, "error": "invalid_day"}
    monkeypatch.setattr(prompts, "MAX_ANALYSIS_CHARS", 10)
    assert api.start_analisis(DAY) == {"ok": False, "error": "day_too_large"}


def test_failed_analysis_keeps_previous_file(api: Api, root: Path) -> None:
    from .fake_sdk import result

    api._query_fn = FakeQuery([result(is_error=True, status=500)])
    state = finish(api, api.start_analisis(DAY)["stream_id"])
    assert state["error"] == "server_error"
    assert (root / DAY / "analisis.md").read_text(encoding="utf-8") == "# Análisis\n"


# --------------------------------------------------------------------------- exportación

class FakeWindow:
    def __init__(self, target: Path | None) -> None:
        self.target = target
        self.kwargs: dict[str, Any] = {}

    def create_file_dialog(self, *_: Any, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return (str(self.target),) if self.target else None


def test_export_md_and_docx(api: Api, root: Path, tmp_path: Path) -> None:
    api._repo().write_analysis(DAY, "# Análisis\n\n" + ANALYSIS)
    window = FakeWindow(tmp_path / "salida")
    api._set_window(window)
    res = api.export_analysis(DAY, "md")
    assert res == {"ok": True, "path": str(tmp_path / "salida.md")}
    assert window.kwargs["save_filename"] == f"analisis_{DAY}.md"
    assert window.kwargs["directory"] == str(root / DAY)  # por defecto, la carpeta del día
    assert (tmp_path / "salida.md").read_text(encoding="utf-8").startswith("# Análisis")

    window.target = tmp_path / "salida.docx"
    assert api.export_analysis(DAY, "docx")["ok"]
    doc = Document(str(tmp_path / "salida.docx"))
    assert doc.paragraphs[0].text == "Análisis" and doc.paragraphs[0].style.name == "Title"
    assert doc.tables[0].cell(1, 1).text == "Apendicitis"


def test_export_errors(api: Api) -> None:
    assert api.export_analysis(DAY, "pdf") == {"ok": False, "error": "unsupported_format"}
    assert api.export_analysis(DAY, "md") == {"ok": False, "error": "no_window"}
    api._set_window(FakeWindow(None))
    assert api.export_analysis("2026-12-16", "md") == {"ok": False, "error": "no_analysis"}
    assert api.export_analysis(DAY, "md") == {"ok": False, "cancelled": True}

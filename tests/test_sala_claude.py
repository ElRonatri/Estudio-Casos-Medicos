"""Casos de sala con Claude (SDK simulado, sin red): prompts, consultas, análisis y exportación."""
from __future__ import annotations

import time
import zipfile
from pathlib import Path
from typing import Any

import pytest

import api as api_module
import prompts
from api import Api
from appdata import PrefStore
from splitter import HEADER_KEY

from .fake_sdk import FakeQuery, reply

CASE = "cama12_neumonia"
PARTS = [
    {"key": HEADER_KEY, "text": "# Datos\n\n- **Servicio:** Medicina\n"},
    {"key": "2026-12-14", "text": "## INGRESO\n\nNeumonía. Inicia ceftriaxona.\n"},
    {"key": "2026-12-15", "text": "## EVOLUCIÓN\n\nAfebril.\n"},
    {"key": "2026-12-16", "text": "## EVOLUCIÓN\n\nMejor. Alta probable.\n"},
]
ANALYSIS = ("## Resumen del caso\n\nNeumonía con buena respuesta.\n\n## Temas a estudiar\n\n"
            "| Prioridad | Tema | Por qué |\n|---|---|---|\n| Alta | NAC | Frecuente |\n")


@pytest.fixture
def api(root: Path, tmp_path: Path) -> Api:
    prefs = PrefStore(tmp_path / "prefs.json")
    prefs.set("turnosRoot", str(root))
    instance = Api(prefs)
    instance._query_fn = FakeQuery(reply("Mantén ", "ceftriaxona."))
    instance.apply_import(CASE, PARTS)
    return instance


def finish(api: Api, stream_id: str, timeout: float = 5.0) -> dict[str, Any]:
    offset, text = 0, ""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = api.get_stream(stream_id, offset)
        assert state["ok"]
        text += state["text"]
        offset = state["offset"]
        if state["done"]:
            return {**state, "full": text}
        time.sleep(0.01)
    raise AssertionError("la respuesta no terminó")


# --------------------------------------------------------------------------- prompts

def test_sala_system_prompts() -> None:
    assert "hospitalizados" in prompts.SALA_CONSULTA_SYSTEM and "DATOS" in prompts.SALA_CONSULTA_SYSTEM
    sections = [line for line in prompts.SALA_ANALISIS_SYSTEM.splitlines() if line.startswith("## ")]
    assert sections == ["## Resumen del caso", "## Línea de tiempo", "## Decisiones clave",
                        "## Respuesta al tratamiento", "## Qué vigilar y anticipar",
                        "## Brechas o dudas detectadas", "## Diagnósticos diferenciales",
                        "## Temas a estudiar", "## Esquemas de estudio", "## Preguntas de repaso",
                        "## Referencias sugeridas"]
    assert "DOCENTE" in prompts.SALA_ANALISIS_SYSTEM and "no los inventes" in prompts.SALA_ANALISIS_SYSTEM


def test_fit_days_keeps_admission_and_latest() -> None:
    days = [(f"2026-12-{d:02d}", "x" * 100) for d in range(1, 6)]
    kept, omitted = prompts.fit_days("h" * 50, days, budget=360)
    assert [k for k, _ in kept] == ["2026-12-01", "2026-12-04", "2026-12-05"]
    assert omitted == ["2026-12-02", "2026-12-03"]
    assert prompts.fit_days(None, days) == (days, [])
    assert prompts.fit_days(None, []) == ([], [])
    # Aunque no quepa nada, el ingreso siempre va.
    assert prompts.fit_days(None, days, budget=0) == (days[:1], [k for k, _ in days[1:]])


def test_build_sala_consulta_prompt() -> None:
    history = [{"hora": f"2026-12-15T10:{i:02d}:00", "pregunta": f"P{i}", "respuesta": f"R{i}"} for i in range(12)]
    days = [("2026-12-14", "A"), ("2026-12-16", "C")]
    prompt = prompts.build_sala_consulta_prompt(CASE, "en_curso", None, "# Datos", days, ["2026-12-15"], history,
                                                "¿Y hoy?")
    assert prompt.startswith("<caso>\nCaso: cama12_neumonia\nEstado: hospitalizado (en curso)")
    assert "Días omitidos por extensión (no se envían): 2026-12-15" in prompt
    assert '<dia fecha="2026-12-14" numero="1">\nA\n</dia>' in prompt
    assert '<dia fecha="2026-12-16" numero="3">\nC\n</dia>' in prompt
    assert "<encabezado>\n# Datos\n</encabezado>" in prompt
    assert "P1\n" not in prompt and "[2026-12-15 10:11] Pregunta: P11" in prompt  # sólo las 10 últimas
    assert prompt.endswith("<pregunta>\n¿Y hoy?\n</pregunta>")


def test_build_sala_analisis_prompt_states() -> None:
    days = [("2026-12-14", "A")]
    discharged = prompts.build_sala_analisis_prompt(CASE, "alta", "2026-12-16", None, days, [], [])
    assert "Estado: dado de alta el 2026-12-16" in discharged
    assert "Estado: dado de alta\n" in prompts.build_sala_analisis_prompt(CASE, "alta", None, None, days, [], [])
    prompt = prompts.build_sala_analisis_prompt(
        CASE, "en_curso", None, None, days, [], [{"hora": "2026-12-14T09:00:00", "pregunta": "¿P?", "respuesta": "R"}])
    assert "<encabezado>" not in prompt and "<consultas>\n[2026-12-14 09:00] Pregunta: ¿P?" in prompt
    assert prompt.endswith("Analiza el caso siguiendo exactamente la estructura indicada.")


def test_analysis_document_with_note() -> None:
    doc = prompts.analysis_document(CASE, "## Resumen del caso\n\nX", "17-12-2026 10:00", title="Análisis del caso",
                                    note="Días omitidos por extensión: 2026-12-15.")
    assert doc.startswith("# Análisis del caso — cama12_neumonia\n\n_Generado el 17-12-2026 10:00")
    assert "Verifica las referencias. Días omitidos por extensión: 2026-12-15._" in doc


# --------------------------------------------------------------------------- consultas

def test_sala_consulta_streams_and_is_saved(api: Api) -> None:
    res = api.start_sala_consulta(CASE, "¿Paso a oral?")
    assert res["ok"] and res["omitted"] == []
    state = finish(api, res["stream_id"])
    assert state["full"] == "Mantén ceftriaxona." and state["error"] is None
    record = state["result"]["record"]
    assert set(record) == {"hora", "pregunta", "respuesta"} and record["pregunta"] == "¿Paso a oral?"
    case = api.read_sala_case(CASE)
    assert case["consultas"] == [record] and case["case"]["consultas"] == 1
    call = api._query_fn.calls[0]  # type: ignore[union-attr]
    assert call["options"].system_prompt == prompts.SALA_CONSULTA_SYSTEM and call["options"].tools == []
    for text in ("Inicia ceftriaxona", "Afebril", "Alta probable", "Servicio:** Medicina", "¿Paso a oral?"):
        assert text in call["prompt"]
    # La segunda consulta lleva la primera como contexto.
    finish(api, api.start_sala_consulta(CASE, "¿Y el alta?")["stream_id"])
    assert "Pregunta: ¿Paso a oral?" in api._query_fn.calls[1]["prompt"]  # type: ignore[union-attr]


def test_sala_consulta_blocks_sensitive_data_per_day(api: Api) -> None:
    api.save_sala_part(CASE, "2026-12-15", "## EVOLUCIÓN\n\nContacto: +56 9 8765 4321\n")
    blocked = api.start_sala_consulta(CASE, "¿Qué hago?")
    assert blocked["error"] == "sensitive"
    assert [(f["segment"], f["case"], f["kind"]) for f in blocked["findings"]] == [("case", "2026-12-15", "phone")]
    assert api._query_fn.calls == []  # type: ignore[union-attr]
    res = api.start_sala_consulta(CASE, "¿Qué hago?", blocked["token"])
    assert res["ok"]
    finish(api, res["stream_id"])
    # Si cambia el texto, la confirmación anterior ya no sirve.
    assert api.start_sala_consulta(CASE, "¿Otra?", blocked["token"])["error"] == "sensitive"


def test_sala_consulta_flags_case_name_header_and_question(api: Api) -> None:
    api.save_sala_part(CASE, HEADER_KEY, "RUT: 12.345.678-5\n")
    blocked = api.start_sala_consulta(CASE, "correo x@y.cl")
    assert [(f["segment"], f.get("case")) for f in blocked["findings"]] == [("case", HEADER_KEY), ("question", None)]


def test_sala_consulta_omits_middle_days_when_too_long(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prompts, "MAX_SALA_CHARS", 120)
    res = api.start_sala_consulta(CASE, "¿?")
    assert res["ok"] and res["omitted"] == ["2026-12-15"]
    finish(api, res["stream_id"])
    prompt = api._query_fn.calls[0]["prompt"]  # type: ignore[union-attr]
    assert "Afebril" not in prompt and "Días omitidos por extensión (no se envían): 2026-12-15" in prompt


def test_sala_consulta_errors(api: Api) -> None:
    assert api.start_sala_consulta(CASE, "  ") == {"ok": False, "error": "empty_question"}
    assert api.start_sala_consulta(CASE, "x" * 20_001) == {"ok": False, "error": "question_too_long"}
    assert api.start_sala_consulta("nada", "¿?") == {"ok": False, "error": "case_not_found"}
    assert api.start_sala_consulta("../x", "¿?") == {"ok": False, "error": "invalid_case"}
    api._sala().create_case("vacio")
    assert api.start_sala_consulta("vacio", "¿?") == {"ok": False, "error": "no_days"}


# --------------------------------------------------------------------------- análisis

def test_sala_analysis_is_streamed_and_saved(api: Api, root: Path) -> None:
    api._query_fn = FakeQuery(reply(ANALYSIS))
    assert api.get_sala_analysis(CASE) == {"ok": True, "id": CASE, "text": None}
    res = api.start_sala_analisis(CASE)
    assert res["ok"] and res["omitted"] == []
    state = finish(api, res["stream_id"])
    document = state["result"]["analysis"]
    assert document.startswith("# Análisis del caso — cama12_neumonia\n\n_Generado el")
    assert (root / "Sala" / CASE / "analisis.md").read_text(encoding="utf-8") == document
    assert api.get_sala_analysis(CASE)["text"] == document
    assert api.list_sala()["cases"][0]["has_analysis"] is True
    call = api._query_fn.calls[0]  # type: ignore[union-attr]
    assert call["options"].system_prompt == prompts.SALA_ANALISIS_SYSTEM
    assert '<dia fecha="2026-12-16" numero="3">' in call["prompt"]


def test_sala_analysis_notes_omitted_days(api: Api, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    api._query_fn = FakeQuery(reply(ANALYSIS))
    monkeypatch.setattr(prompts, "MAX_SALA_CHARS", 120)
    res = api.start_sala_analisis(CASE)
    assert res["omitted"] == ["2026-12-15"]
    document = finish(api, res["stream_id"])["result"]["analysis"]
    assert "Días omitidos por extensión: 2026-12-15." in document


def test_sala_analysis_sensitive_and_errors(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    api.save_sala_part(CASE, "2026-12-14", "Ficha 123456\n")
    blocked = api.start_sala_analisis(CASE)
    assert blocked["error"] == "sensitive" and blocked["findings"][0]["case"] == "2026-12-14"
    assert api.start_sala_analisis(CASE, blocked["token"])["ok"]
    assert api.start_sala_analisis("nada") == {"ok": False, "error": "case_not_found"}
    monkeypatch.setattr(prompts, "MAX_ANALYSIS_CHARS", 10)
    assert api.start_sala_analisis(CASE) == {"ok": False, "error": "case_too_large_for_analysis"}


def test_export_sala_analysis(api: Api, root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "_dialog_type", lambda name: name)
    assert api.export_sala_analysis(CASE, "pdf") == {"ok": False, "error": "unsupported_format"}
    assert api.export_sala_analysis(CASE, "md") == {"ok": False, "error": "no_window"}

    class Window:
        def __init__(self) -> None:
            self.kwargs: dict[str, Any] = {}

        def create_file_dialog(self, *args: Any, **kwargs: Any) -> Any:
            self.kwargs = kwargs
            return [str(tmp_path / "copia")]

    window = Window()
    api._set_window(window)
    assert api.export_sala_analysis(CASE, "md") == {"ok": False, "error": "no_analysis"}
    api._query_fn = FakeQuery(reply(ANALYSIS))
    finish(api, api.start_sala_analisis(CASE)["stream_id"])

    res = api.export_sala_analysis(CASE, "docx")
    assert res == {"ok": True, "path": str(tmp_path / "copia.docx")}
    assert window.kwargs["directory"] == str(root / "Sala" / CASE)
    assert window.kwargs["save_filename"] == f"analisis_{CASE}.docx"
    with zipfile.ZipFile(tmp_path / "copia.docx") as z:
        assert "Neumonía con buena respuesta" in z.read("word/document.xml").decode("utf-8")
    assert api.export_sala_analysis_to(CASE, tmp_path / "a.md", "md")["ok"]
    assert (tmp_path / "a.md").read_text(encoding="utf-8").startswith("# Análisis del caso")
    assert api.export_sala_analysis("../x", "md") == {"ok": False, "error": "invalid_case"}

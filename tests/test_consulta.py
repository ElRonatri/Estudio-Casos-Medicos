"""Flujo completo de una consulta por caso: control previo, streaming y consultas.jsonl."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from api import Api
from appdata import PrefStore
from claude_client import ClaudeError
from sensitive import confirmation_token
from streams import StreamRegistry

from .fake_sdk import FakeQuery, assistant, reply

DAY = "2026-12-15"


@pytest.fixture
def api(root: Path, tmp_path: Path) -> Api:
    prefs = PrefStore(tmp_path / "prefs.json")
    prefs.set("turnosRoot", str(root))
    instance = Api(prefs)
    instance._query_fn = FakeQuery(reply("Considera ", "**apendicitis**."))
    return instance


def finish(api: Api, stream_id: str, timeout: float = 5.0) -> dict[str, Any]:
    """Lee el stream como la interfaz: por desplazamiento, hasta que termina."""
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


def test_consulta_streams_and_is_saved(api: Api, root: Path) -> None:
    res = api.start_consulta(DAY, "caso_a.md", "¿Qué diferenciales?")
    assert res["ok"], res
    state = finish(api, res["stream_id"])
    assert state["error"] is None and state["full"] == "Considera **apendicitis**."
    record = state["result"]["record"]
    assert record["pregunta"] == "¿Qué diferenciales?" and record["respuesta"] == "Considera **apendicitis**."
    assert api.read_case(DAY, "caso_a.md")["consultas"] == [record]
    # El prompt enviado lleva el caso y la pregunta; las opciones, sin herramientas.
    call = api._query_fn.calls[0]  # type: ignore[union-attr]
    assert "Mujer de 34 años" in call["prompt"] and "¿Qué diferenciales?" in call["prompt"]
    assert call["options"].tools == []


def test_history_is_sent_on_followup(api: Api) -> None:
    finish(api, api.start_consulta(DAY, "caso_a.md", "Primera")["stream_id"])
    finish(api, api.start_consulta(DAY, "caso_a.md", "Segunda")["stream_id"])
    second_prompt = api._query_fn.calls[1]["prompt"]  # type: ignore[union-attr]
    assert "<consultas_previas>" in second_prompt and "Pregunta: Primera" in second_prompt


def test_sensitive_question_is_blocked_until_confirmed(api: Api, root: Path) -> None:
    question = "Su RUT es 12.345.678-5, ¿importa?"
    blocked = api.start_consulta(DAY, "caso_a.md", question)
    assert blocked["ok"] is False and blocked["error"] == "sensitive"
    assert [(f["segment"], f["kind"], f["match"]) for f in blocked["findings"]] == [("question", "rut", "12.345.678-5")]
    assert blocked["findings"][0]["before"] == "Su RUT es "
    assert api._query_fn.calls == []  # type: ignore[union-attr]  # nada se envió
    # Un token de otro texto no sirve
    assert api.start_consulta(DAY, "caso_a.md", question, "0" * 64)["error"] == "sensitive"
    # Confirmación explícita de ESE texto exacto
    ok = api.start_consulta(DAY, "caso_a.md", question, blocked["token"])
    assert ok["ok"]
    finish(api, ok["stream_id"])
    # Si el texto cambia, el token anterior ya no vale
    assert api.start_consulta(DAY, "caso_a.md", question + " ", blocked["token"])["error"] == "sensitive"


def test_sensitive_data_in_case_is_detected(api: Api, root: Path) -> None:
    (root / DAY / "caso_a.md").write_text("Paciente fono +56 9 8765 4321, ficha 445566\n", encoding="utf-8")
    blocked = api.start_consulta(DAY, "caso_a.md", "¿Diagnóstico?")
    assert [(f["segment"], f["kind"]) for f in blocked["findings"]] == [("case", "phone"), ("case", "record")]
    # Editar el caso para quitarlos desbloquea el envío
    assert api.save_case(DAY, "caso_a.md", "Paciente sin datos de contacto\n") == {"ok": True}
    assert api.start_consulta(DAY, "caso_a.md", "¿Diagnóstico?")["ok"]


def test_token_matches_exact_prompt(api: Api) -> None:
    blocked = api.start_consulta(DAY, "caso_a.md", "correo a@b.cl")
    prompt, _ = api._consulta_payload(DAY, "caso_a.md", "correo a@b.cl")
    assert blocked["token"] == confirmation_token(prompt)


def test_check_text_live() -> None:
    res = Api(PrefStore(Path("/nonexistent/prefs.json"))).check_text("llamar al 9 8765 4321")
    assert res["ok"] and res["findings"][0]["kind"] == "phone"


@pytest.mark.parametrize("question,error", [("", "empty_question"), ("   ", "empty_question"),
                                            ("x" * 20_001, "question_too_long"), (None, "empty_question")])
def test_invalid_questions(api: Api, question: Any, error: str) -> None:
    assert api.start_consulta(DAY, "caso_a.md", question) == {"ok": False, "error": error}


def test_invalid_case(api: Api) -> None:
    assert api.start_consulta(DAY, "../x.md", "hola") == {"ok": False, "error": "invalid_case"}


def test_claude_error_is_reported_and_nothing_saved(api: Api) -> None:
    api._query_fn = FakeQuery([assistant("", error="authentication_failed")])
    state = finish(api, api.start_consulta(DAY, "caso_a.md", "hola")["stream_id"])
    assert state["error"] == "auth_failed" and state["result"] is None
    assert api.read_case(DAY, "caso_a.md")["consultas"] == []


def test_cancel_stream(api: Api) -> None:
    api._query_fn = FakeQuery(reply("a", "b", "c", "d"), delay=0.2)
    stream_id = api.start_consulta(DAY, "caso_a.md", "hola")["stream_id"]
    time.sleep(0.05)
    assert api.cancel_stream(stream_id)["ok"]
    state = finish(api, stream_id)
    assert state["error"] == "cancelled"
    assert api.read_case(DAY, "caso_a.md")["consultas"] == []


def test_unknown_stream(api: Api) -> None:
    assert api.get_stream("nope") == {"ok": False, "error": "stream_not_found"}


def test_shutdown_cancels_running(api: Api) -> None:
    api._query_fn = FakeQuery(reply("a", "b"), delay=1.0)
    stream_id = api.start_consulta(DAY, "caso_a.md", "hola")["stream_id"]
    api.shutdown()
    assert api.get_stream(stream_id)["done"]


def test_open_url_only_http(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    import webbrowser

    opened: list[str] = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    assert api.open_url("javascript:alert(1)") == {"ok": False, "error": "invalid_url"}
    assert api.open_url("file:///C:/x") == {"ok": False, "error": "invalid_url"}
    assert api.open_url("https://www.minsal.cl") == {"ok": True}
    assert opened == ["https://www.minsal.cl"]


def test_claude_status_uses_prefs(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    import claude_client

    seen: list[Any] = []
    monkeypatch.setattr(claude_client, "auth_status", lambda s: seen.append(s) or {"ok": True})
    api.set_pref("authMode", "api_key")
    api.set_pref("model", "claude-sonnet-5-5")
    status = api.claude_status()
    assert status["auth_mode"] == "api_key" and seen[0].model == "claude-sonnet-5-5"


# --------------------------------------------------------------------------- registro de streams

def test_registry_generic_error_code() -> None:
    registry = StreamRegistry()

    async def boom(_on_text: Any) -> dict[str, Any]:
        raise RuntimeError("detalle con datos")

    stream_id = registry.start(boom, lambda exc: exc.code if isinstance(exc, ClaudeError) else None)
    registry.wait(stream_id)
    state = registry.poll(stream_id)
    assert state is not None and state["error"] == "generic"

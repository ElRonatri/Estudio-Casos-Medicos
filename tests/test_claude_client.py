"""Integración con claude-agent-sdk usando un SDK simulado (sin red ni CLI)."""
from __future__ import annotations

import asyncio
import json
import subprocess
from typing import Any

import pytest
from claude_agent_sdk import CLINotFoundError, ProcessError
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport

import claude_client
from claude_client import ClaudeError, ClaudeSettings, ask, auth_status, build_options, cli_env

from .fake_sdk import FakeQuery, assistant, delta, reply, result

SESSION = ClaudeSettings()


def run(coro: Any) -> Any:
    return asyncio.run(coro)


# --------------------------------------------------------------------------- opciones blindadas

def test_options_disable_tools_settings_and_persistence(tmp_path: Any) -> None:
    opts = build_options("SISTEMA", SESSION, str(tmp_path))
    assert opts.tools == [] and opts.allowed_tools == []
    assert opts.mcp_servers == {} and opts.strict_mcp_config
    assert opts.setting_sources == []
    assert opts.permission_mode == "dontAsk" and opts.max_turns == 1
    assert opts.include_partial_messages
    assert opts.cwd == str(tmp_path)
    assert opts.system_prompt == "SISTEMA"
    assert "no-session-persistence" in opts.extra_args and "disable-slash-commands" in opts.extra_args
    assert opts.env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"


def test_cli_command_line(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lo que el SDK realmente pasa al CLI con estas opciones."""
    monkeypatch.setattr(claude_client, "find_cli", lambda: "/usr/bin/claude")
    cmd = SubprocessCLITransport(prompt="x", options=build_options("S", SESSION, str(tmp_path)))._build_command()
    for flag in ("--tools=", "--setting-sources=", "--strict-mcp-config", "--no-session-persistence",
                 "--disable-slash-commands", "--max-turns=1", "--permission-mode=dontAsk",
                 "--include-partial-messages"):
        assert flag in cmd, flag
    assert not any(c.startswith("--allowedTools") or c.startswith("--allowed-tools") for c in cmd)
    assert not any(c.startswith("--model") for c in cmd)  # modelo por defecto de la sesión


def test_model_pref(tmp_path: Any) -> None:
    opts = build_options("S", ClaudeSettings(model="claude-opus-5-5"), str(tmp_path))
    assert opts.model == "claude-opus-5-5"


def test_cli_env_session_hides_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_client, "_ORIGINAL_API_KEY", "sk-ant-secreta")
    assert cli_env(SESSION)["ANTHROPIC_API_KEY"] == ""  # vacía = ausente: manda la sesión
    assert cli_env(ClaudeSettings(auth_mode="api_key"))["ANTHROPIC_API_KEY"] == "sk-ant-secreta"


# --------------------------------------------------------------------------- respuestas

def test_streaming_reply() -> None:
    fake = FakeQuery(reply("Hola, ", "esto es ", "**Markdown**."))
    chunks: list[str] = []
    out = run(ask("SYS", "PROMPT", SESSION, chunks.append, query_fn=fake))
    assert chunks == ["Hola, ", "esto es ", "**Markdown**."]
    assert out.text == "Hola, esto es **Markdown**." and out.model == "claude-test" and out.cost_usd == 0.001
    assert fake.calls[0]["prompt"] == "PROMPT"
    assert fake.calls[0]["options"].tools == []


def test_reply_without_partial_messages() -> None:
    chunks: list[str] = []
    out = run(ask("S", "P", SESSION, chunks.append, query_fn=FakeQuery([assistant("Todo junto"), result()])))
    assert chunks == ["Todo junto"] and out.text == "Todo junto"


def test_non_text_events_ignored() -> None:
    from claude_agent_sdk import StreamEvent

    other = StreamEvent(uuid="u", session_id="s", event={"type": "message_start", "message": {}})
    out = run(ask("S", "P", SESSION, lambda _t: None, query_fn=FakeQuery([other, *reply("ok")])))
    assert out.text == "ok"


@pytest.mark.parametrize("messages,code", [
    ([assistant("", error="authentication_failed")], "auth_failed"),
    ([assistant("", error="billing_error")], "billing"),
    ([assistant("", error="rate_limit")], "rate_limit"),
    ([assistant("", error="unknown")], "api_error"),
    ([result(is_error=True, status=401)], "auth_failed"),
    ([result(is_error=True, status=429)], "rate_limit"),
    ([result(is_error=True, status=529)], "server_error"),
    ([result(is_error=True)], "api_error"),
    ([result()], "empty_reply"),
])
def test_error_codes(messages: list[Any], code: str) -> None:
    with pytest.raises(ClaudeError) as info:
        run(ask("S", "P", SESSION, lambda _t: None, query_fn=FakeQuery(messages)))
    assert info.value.code == code


@pytest.mark.parametrize("exc,code", [
    (CLINotFoundError("no está"), "cli_not_found"),
    (ProcessError("falló", exit_code=1), "cli_error"),
])
def test_sdk_exceptions(exc: BaseException, code: str) -> None:
    with pytest.raises(ClaudeError) as info:
        run(ask("S", "P", SESSION, lambda _t: None, query_fn=FakeQuery([delta("a")], raises=exc)))
    assert info.value.code == code


def test_idle_timeout() -> None:
    with pytest.raises(ClaudeError) as info:
        run(ask("S", "P", SESSION, lambda _t: None, query_fn=FakeQuery(reply("x"), delay=0.5), idle_timeout=0.05))
    assert info.value.code == "timeout"


def test_api_key_mode_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_client, "_ORIGINAL_API_KEY", None)
    with pytest.raises(ClaudeError) as info:
        run(ask("S", "P", ClaudeSettings(auth_mode="api_key"), lambda _t: None, query_fn=FakeQuery(reply("x"))))
    assert info.value.code == "api_key_missing"


def test_cli_not_found_before_launch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_client, "find_cli", lambda: None)
    with pytest.raises(ClaudeError) as info:
        run(ask("S", "P", SESSION, lambda _t: None))
    assert info.value.code == "cli_not_found"


def test_workdir_is_temporary_and_removed() -> None:
    fake = FakeQuery(reply("x"))
    run(ask("S", "P", SESSION, lambda _t: None, query_fn=fake))
    import os

    workdir = fake.calls[0]["options"].cwd
    assert "estudio-turnos-" in workdir and not os.path.exists(workdir)


# --------------------------------------------------------------------------- estado de la sesión

class FakeRun:
    def __init__(self, stdout: str = "", exc: BaseException | None = None) -> None:
        self.stdout, self.exc = stdout, exc
        self.kwargs: dict[str, Any] = {}

    def __call__(self, cmd: list[str], **kwargs: Any) -> Any:
        self.cmd, self.kwargs = cmd, kwargs
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(cmd, 0, stdout=self.stdout)


def test_auth_status_logged_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_client, "find_cli", lambda: "/x/claude")
    fake = FakeRun(json.dumps({"loggedIn": True, "authMethod": "oauth_token"}))
    status = auth_status(SESSION, run=fake)
    assert status == {"ok": True, "cli": "/x/claude", "logged_in": True, "method": "oauth_token", "error": None}
    assert fake.cmd[1:] == ["auth", "status", "--json"]
    assert fake.kwargs["env"]["ANTHROPIC_API_KEY"] == ""


@pytest.mark.parametrize("fake,error", [
    (FakeRun(json.dumps({"loggedIn": False})), "not_logged_in"),
    (FakeRun("no es json"), "cli_error"),
    (FakeRun(exc=subprocess.TimeoutExpired("claude", 20)), "timeout"),
    (FakeRun(exc=FileNotFoundError()), "cli_error"),
])
def test_auth_status_errors(monkeypatch: pytest.MonkeyPatch, fake: FakeRun, error: str) -> None:
    monkeypatch.setattr(claude_client, "find_cli", lambda: "/x/claude")
    assert auth_status(SESSION, run=fake)["error"] == error


def test_auth_status_cli_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_client, "find_cli", lambda: None)
    assert auth_status(SESSION, run=FakeRun())["error"] == "cli_not_found"


def test_auth_status_api_key_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claude_client, "_ORIGINAL_API_KEY", None)
    assert auth_status(ClaudeSettings(auth_mode="api_key"), run=FakeRun())["error"] == "api_key_missing"


# --------------------------------------------------------------------------- Windows

def test_hide_console_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    import anyio

    seen: dict[str, Any] = {}

    async def fake_open_process(*args: Any, **kwargs: Any) -> str:
        seen.update(kwargs)
        return "proc"

    monkeypatch.setattr(anyio, "open_process", fake_open_process)
    monkeypatch.setattr(claude_client, "is_windows", lambda: True)
    claude_client.hide_console_windows()
    claude_client.hide_console_windows()  # idempotente: no envuelve dos veces
    assert run(anyio.open_process(["claude"], creationflags=0x10)) == "proc"
    assert seen["creationflags"] == 0x10 | claude_client.CREATE_NO_WINDOW


def test_find_cli_prefers_installed(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/local/bin/claude")
    assert claude_client.find_cli() == "/usr/local/bin/claude"

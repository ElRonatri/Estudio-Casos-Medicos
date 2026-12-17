"""Conversación con Claude a través de claude-agent-sdk, sin herramientas y sin dejar rastros en disco.

Garantías (verificadas en tests/test_claude_client.py):

* **Sin herramientas**: ``tools=[]`` (``allowed_tools`` sólo auto-aprueba; no restringe), sin
  servidores MCP (``strict_mcp_config``), sin configuración del usuario ni del proyecto
  (``setting_sources=[]``: no carga CLAUDE.md, hooks, skills ni plugins), sin comandos
  (``--disable-slash-commands``), un solo turno y ``permission_mode="dontAsk"`` (niega todo lo
  que no esté pre-aprobado). El directorio de trabajo es una carpeta temporal vacía.
* **Sin transcripciones**: ``--no-session-persistence``. Sin esa opción el CLI guarda cada
  conversación en ``~/.claude/projects``, es decir, contenido clínico fuera de la carpeta de
  turnos. ``--name`` evita la petición extra que el CLI hace para titular la sesión y
  ``CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`` corta telemetría y otras conexiones accesorias.
* **Sin ventanas de consola** en Windows: el SDK lanza ``claude.exe`` sin ``CREATE_NO_WINDOW``;
  desde el .exe (sin consola) eso abriría una ventana negra en cada consulta.
* **Autenticación**: por defecto, la sesión ya iniciada de Claude Code. Con ``auth_mode=api_key``
  se usa la variable de entorno ``ANTHROPIC_API_KEY`` (nunca se guarda una clave en disco).
  En modo sesión la variable se pasa vacía al CLI (la trata como ausente) para que no tenga
  prioridad sobre la sesión.

Nada de este módulo registra prompts ni respuestas.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from privacy import is_windows

API_KEY_ENV = "ANTHROPIC_API_KEY"
SESSION_NAME = "estudio-turnos"
IDLE_TIMEOUT_S = 180.0  # sin ningún mensaje del CLI durante este tiempo => error "timeout"
STATUS_TIMEOUT_S = 20.0
CREATE_NO_WINDOW = 0x08000000

# Variable leída al iniciar; el entorno de cada CLI se arma con cli_env() sin tocar os.environ.
_ORIGINAL_API_KEY = os.environ.get(API_KEY_ENV)

QueryFn = Callable[..., AsyncIterator[Any]]


class ClaudeError(Exception):
    """Error con un código estable que la interfaz traduce (sin contenido en el mensaje)."""

    def __init__(self, code: str, status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class ClaudeSettings:
    model: str = ""  # "" = el modelo por defecto de la sesión de Claude Code
    auth_mode: str = "session"  # "session" | "api_key"
    cli_path: str | None = None


@dataclass
class Reply:
    text: str
    model: str | None = None
    cost_usd: float | None = None
    usage: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- CLI

def find_cli() -> str | None:
    """Ruta del CLI de Claude Code instalado (claude.exe nativo en Windows) o del incluido en el SDK.

    En Windows sólo sirve el ``claude.exe`` nativo: el SDK rechaza el ``claude.cmd`` de npm.
    """
    if sys.platform == "win32":
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            exe = Path(directory) / "claude.exe"
            if Path(directory).is_absolute() and exe.is_file():
                return str(exe)
        candidates = [Path.home() / ".local" / "bin" / "claude.exe"]
    else:
        found = shutil.which("claude")
        if found:
            return found
        candidates = [Path.home() / ".local" / "bin" / "claude", Path.home() / ".claude" / "local" / "claude"]
    for path in candidates:
        if path.is_file():
            return str(path)
    return _bundled_cli()


def _bundled_cli() -> str | None:
    """CLI incluido en el wheel del SDK (desarrollo). El .exe no lo empaqueta (~300 MB)."""
    try:
        import claude_agent_sdk
    except ImportError:
        return None
    name = "claude.exe" if sys.platform == "win32" else "claude"
    path = Path(claude_agent_sdk.__file__).parent / "_bundled" / name
    return str(path) if path.is_file() else None


def hide_console_windows() -> None:
    """Agrega CREATE_NO_WINDOW a los procesos que lanza anyio (el SDK no lo hace). Idempotente."""
    if not is_windows():
        return
    import anyio

    original = anyio.open_process
    if getattr(original, "_estudio_no_window", False):
        return

    @functools.wraps(original)
    async def open_process(*args: Any, **kwargs: Any) -> Any:
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | CREATE_NO_WINDOW
        return await original(*args, **kwargs)

    setattr(open_process, "_estudio_no_window", True)  # noqa: B010
    setattr(anyio, "open_process", open_process)  # noqa: B010


def cli_env(settings: ClaudeSettings) -> dict[str, str]:
    """Variables que se agregan al entorno del CLI (el SDK las mezcla con os.environ).

    Una ANTHROPIC_API_KEY vacía equivale a no tenerla: en modo sesión manda la sesión iniciada.
    """
    key = _ORIGINAL_API_KEY if settings.auth_mode == "api_key" and _ORIGINAL_API_KEY else ""
    return {API_KEY_ENV: key, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def auth_status(settings: ClaudeSettings, run: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    """Estado de la conexión: CLI encontrado y sesión iniciada (``claude auth status --json``).

    No envía contenido a Claude. Devuelve ``{"ok", "cli", "logged_in", "method", "error"}``.
    """
    cli = settings.cli_path or find_cli()
    if settings.auth_mode == "api_key" and not _ORIGINAL_API_KEY:
        return {"ok": False, "cli": cli, "logged_in": False, "method": None, "error": "api_key_missing"}
    if cli is None:
        return {"ok": False, "cli": None, "logged_in": False, "method": None, "error": "cli_not_found"}
    env = {**os.environ, **cli_env(settings)}
    try:
        proc = run([cli, "auth", "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                   errors="replace", timeout=STATUS_TIMEOUT_S, env=env, cwd=tempfile.gettempdir(),
                   creationflags=CREATE_NO_WINDOW if is_windows() else 0)
        data = json.loads(proc.stdout or "{}")
    except subprocess.TimeoutExpired:
        return {"ok": False, "cli": cli, "logged_in": False, "method": None, "error": "timeout"}
    except (OSError, ValueError):
        return {"ok": False, "cli": cli, "logged_in": False, "method": None, "error": "cli_error"}
    logged_in = bool(isinstance(data, dict) and data.get("loggedIn"))
    method = data.get("authMethod") if isinstance(data, dict) else None
    return {"ok": logged_in, "cli": cli, "logged_in": logged_in,
            "method": method if isinstance(method, str) else None,
            "error": None if logged_in else "not_logged_in"}


# --------------------------------------------------------------------------- consulta

def build_options(system_prompt: str, settings: ClaudeSettings, workdir: str) -> Any:
    from claude_agent_sdk import ClaudeAgentOptions

    return ClaudeAgentOptions(
        tools=[],
        allowed_tools=[],
        mcp_servers={},
        strict_mcp_config=True,
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=1,
        system_prompt=system_prompt,
        model=settings.model or None,
        cwd=workdir,
        cli_path=settings.cli_path or find_cli(),
        include_partial_messages=True,
        extra_args={"no-session-persistence": None, "name": SESSION_NAME, "disable-slash-commands": None},
        env=cli_env(settings),
        stderr=lambda _line: None,  # el CLI puede repetir contenido en stderr: se descarta
    )


_ASSISTANT_ERRORS = {
    "authentication_failed": "auth_failed",
    "billing_error": "billing",
    "rate_limit": "rate_limit",
    "invalid_request": "invalid_request",
    "server_error": "server_error",
}


def _result_error(status: int | None) -> str:
    if status in (401, 403):
        return "auth_failed"
    if status == 429:
        return "rate_limit"
    if status == 402:
        return "billing"
    if status is not None and status >= 500:
        return "server_error"
    return "api_error"


async def _next_with_timeout(it: AsyncIterator[Any], timeout: float) -> Any:
    return await asyncio.wait_for(it.__anext__(), timeout)


async def ask(system_prompt: str, prompt: str, settings: ClaudeSettings,
              on_text: Callable[[str], None], query_fn: QueryFn | None = None,
              idle_timeout: float = IDLE_TIMEOUT_S) -> Reply:
    """Envía `prompt` y llama a `on_text` con cada fragmento de la respuesta (streaming).

    Lanza :class:`ClaudeError` con un código estable si algo falla.
    """
    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeSDKError,
        CLIConnectionError,
        CLINotFoundError,
        ProcessError,
        ResultMessage,
        StreamEvent,
        TextBlock,
    )

    if settings.auth_mode == "api_key" and not _ORIGINAL_API_KEY:
        raise ClaudeError("api_key_missing")
    if query_fn is None:
        from claude_agent_sdk import query as sdk_query

        query_fn = sdk_query
        if (settings.cli_path or find_cli()) is None:
            raise ClaudeError("cli_not_found")
    hide_console_windows()

    streamed: list[str] = []
    final_text: str | None = None
    reply = Reply(text="")
    with tempfile.TemporaryDirectory(prefix="estudio-turnos-") as workdir:
        options = build_options(system_prompt, settings, workdir)
        stream = query_fn(prompt=prompt, options=options)
        try:
            while True:
                try:
                    message = await _next_with_timeout(stream, idle_timeout)
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError as exc:
                    raise ClaudeError("timeout") from exc
                if isinstance(message, StreamEvent):
                    event = message.event
                    delta = event.get("delta") if event.get("type") == "content_block_delta" else None
                    if isinstance(delta, dict) and delta.get("type") == "text_delta" and delta.get("text"):
                        streamed.append(delta["text"])
                        on_text(delta["text"])
                elif isinstance(message, AssistantMessage):
                    if message.error:
                        raise ClaudeError(_ASSISTANT_ERRORS.get(message.error, "api_error"))
                    text = "".join(b.text for b in message.content if isinstance(b, TextBlock))
                    if text and not streamed:  # sin streaming parcial: llega todo junto
                        streamed.append(text)
                        on_text(text)
                    final_text = (final_text or "") + text
                    reply.model = message.model
                elif isinstance(message, ResultMessage):
                    if message.is_error:
                        raise ClaudeError(_result_error(message.api_error_status), message.api_error_status)
                    reply.cost_usd = message.total_cost_usd
                    reply.usage = dict(message.usage or {})
                    if final_text is None and message.result:
                        final_text = message.result
        except CLINotFoundError as exc:
            raise ClaudeError("cli_not_found") from exc
        except (ProcessError, CLIConnectionError) as exc:
            raise ClaudeError("cli_error") from exc
        except ClaudeSDKError as exc:
            raise ClaudeError("api_error") from exc
        finally:
            aclose = getattr(stream, "aclose", None)
            if aclose is not None:
                try:
                    await aclose()
                except Exception:  # noqa: S110  (el proceso ya terminó o fue cancelado)
                    pass
    reply.text = final_text if final_text is not None else "".join(streamed)
    if not reply.text.strip():
        raise ClaudeError("empty_reply")
    return reply

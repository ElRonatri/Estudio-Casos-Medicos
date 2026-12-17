"""Sonda del CLI de Claude Code contra una API simulada en 127.0.0.1 (autoprueba y tests, sin red).

Verifica de punta a punta, con el CLI real, que:

* la respuesta llega en streaming a través del SDK (también dentro del ejecutable congelado);
* la petición sale sin herramientas y con nuestro prompt de sistema, en UNA sola petición;
* el CLI no deja el contenido en disco (``--no-session-persistence``): se busca una palabra
  centinela en el directorio de configuración temporal del CLI y en el HOME temporal.

Sólo se usa con ``--self-test --probe-cli RUTA`` o desde las pruebas. No toca la configuración
real del usuario: CLAUDE_CONFIG_DIR y HOME/USERPROFILE apuntan a una carpeta temporal.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CHUNKS = ("Respuesta ", "simulada ", "en streaming.")
SYSTEM = "PROMPT DE SISTEMA DE LA SONDA"


def _sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


class FakeAnthropic(BaseHTTPRequestHandler):
    """Imita /v1/messages con streaming (SSE). Registra las peticiones en `server.requests`."""

    def log_message(self, *_: Any) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        getattr(self.server, "requests").append({"path": self.path, "body": body})  # noqa: B009
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        w = self.wfile.write
        w(_sse("message_start", {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": body.get("model", "m"), "content": [],
            "stop_reason": None, "usage": {"input_tokens": 5, "output_tokens": 0}}}))
        w(_sse("content_block_start", {"type": "content_block_start", "index": 0,
                                       "content_block": {"type": "text", "text": ""}}))
        for part in CHUNKS:
            w(_sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                           "delta": {"type": "text_delta", "text": part}}))
            self.wfile.flush()
        w(_sse("content_block_stop", {"type": "content_block_stop", "index": 0}))
        w(_sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                                 "usage": {"output_tokens": 6}}))
        w(_sse("message_stop", {"type": "message_stop"}))
        self.wfile.flush()


@contextmanager
def fake_api_env(base: Path) -> Iterator[ThreadingHTTPServer]:
    """API simulada + entorno aislado (HOME, USERPROFILE y CLAUDE_CONFIG_DIR en `base`)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAnthropic)
    server.requests = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    home = base / "home"
    home.mkdir(parents=True, exist_ok=True)
    overrides = {
        "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_address[1]}",
        "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
    }
    removed = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY", "all_proxy")
    saved = {k: os.environ.get(k) for k in (*overrides, *removed)}
    os.environ.update(overrides)
    for key in removed:
        os.environ.pop(key, None)
    try:
        yield server
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        server.shutdown()


def leaked_files(folder: Path, token: str) -> list[str]:
    needles = (token.encode("utf-8"), token.encode("utf-16-le"))
    out = []
    for path in folder.rglob("*"):
        try:
            if path.is_file() and any(n in path.read_bytes() for n in needles):
                out.append(str(path))
        except OSError:
            continue
    return out


def run(cli_path: str, timeout: float = 120.0) -> dict[str, Any]:
    """Ejecuta la sonda y devuelve un informe con ``ok`` y los detalles (sin contenido real)."""
    import claude_client

    token = "Centinela" + secrets.token_hex(6)
    with tempfile.TemporaryDirectory(prefix="estudio-turnos-sonda-") as tmp:
        base = Path(tmp)
        with fake_api_env(base) as server:
            original = claude_client._ORIGINAL_API_KEY
            claude_client._ORIGINAL_API_KEY = "sk-ant-sonda-local"
            chunks: list[str] = []
            error = None
            try:
                settings = claude_client.ClaudeSettings(auth_mode="api_key", cli_path=cli_path)
                prompt = f"<caso>\nPaciente {token} con cefalea.\n</caso>\n\n<pregunta>\n¿Diferenciales?\n</pregunta>"
                reply = asyncio.run(claude_client.ask(SYSTEM, prompt, settings, chunks.append, idle_timeout=timeout))
                text = reply.text
            except claude_client.ClaudeError as exc:
                text, error = "", exc.code
            finally:
                claude_client._ORIGINAL_API_KEY = original
            requests: list[dict[str, Any]] = getattr(server, "requests")  # noqa: B009
        leaks = leaked_files(base, token)
    body = requests[0]["body"] if requests else {}
    checks = {
        "reply": text == "".join(CHUNKS),
        "streamed": chunks == list(CHUNKS),
        "single_request": len(requests) == 1,
        "no_tools": bool(requests) and not body.get("tools"),
        "system_prompt": SYSTEM in json.dumps(body.get("system")),
        "no_transcripts": not leaks,
    }
    return {"ok": all(checks.values()), "checks": checks, "error": error, "requests": len(requests),
            "leaked_files": [Path(p).name for p in leaks]}

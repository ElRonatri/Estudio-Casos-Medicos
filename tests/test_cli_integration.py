"""El CLI real de Claude Code (el incluido en el SDK) contra una API simulada en 127.0.0.1.

Sin red externa. Verifica de punta a punta que la respuesta llega en streaming, que la petición
sale sin herramientas y con nuestro prompt de sistema, y que el CLI NO deja el contenido en el
disco (``--no-session-persistence``): se busca una palabra centinela en todo el HOME temporal.
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import claude_client
from claude_client import ClaudeSettings, ask

SENTINEL = "Zxqwerty Centinela Qwmzk"
pytestmark = pytest.mark.skipif(sys.platform == "win32" or claude_client._bundled_cli() is None,
                                reason="requiere el CLI incluido en el wheel de Linux/macOS")


def _sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


class FakeAnthropic(BaseHTTPRequestHandler):
    requests: list[dict[str, Any]] = []

    def log_message(self, *_: Any) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        FakeAnthropic.requests.append({"path": self.path, "body": body})
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        w = self.wfile.write
        w(_sse("message_start", {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": body.get("model", "m"), "content": [],
            "stop_reason": None, "usage": {"input_tokens": 5, "output_tokens": 0}}}))
        w(_sse("content_block_start", {"type": "content_block_start", "index": 0,
                                       "content_block": {"type": "text", "text": ""}}))
        for part in ("Respuesta ", "simulada ", "en streaming."):
            w(_sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                           "delta": {"type": "text_delta", "text": part}}))
            self.wfile.flush()
        w(_sse("content_block_stop", {"type": "content_block_stop", "index": 0}))
        w(_sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                                 "usage": {"output_tokens": 6}}))
        w(_sse("message_stop", {"type": "message_stop"}))
        self.wfile.flush()


@pytest.fixture
def fake_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    FakeAnthropic.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAnthropic)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    for var in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "CLAUDE_CONFIG_DIR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(claude_client, "_ORIGINAL_API_KEY", "sk-ant-prueba-local")
    try:
        yield home
    finally:
        server.shutdown()


def test_real_cli_streams_without_tools_or_transcripts(fake_api: Path, tmp_path: Path) -> None:
    settings = ClaudeSettings(auth_mode="api_key", cli_path=claude_client._bundled_cli())
    chunks: list[str] = []
    prompt = f"<caso>\nPaciente {SENTINEL} con cefalea.\n</caso>\n\n<pregunta>\n¿Diferenciales?\n</pregunta>"
    out = asyncio.run(ask("PROMPT DE SISTEMA DE PRUEBA", prompt, settings, chunks.append, idle_timeout=60))

    assert out.text == "Respuesta simulada en streaming."
    assert chunks == ["Respuesta ", "simulada ", "en streaming."]

    # Una sola petición (sin la de "titular la sesión"), sin herramientas y con nuestro sistema.
    assert len(FakeAnthropic.requests) == 1, [r["path"] for r in FakeAnthropic.requests]
    body = FakeAnthropic.requests[0]["body"]
    assert not body.get("tools")
    assert "PROMPT DE SISTEMA DE PRUEBA" in json.dumps(body.get("system"))
    assert SENTINEL in json.dumps(body["messages"])

    # Nada del contenido quedó en el disco del usuario (HOME temporal) ni en el directorio de trabajo.
    leaked = [p for p in fake_api.rglob("*") if p.is_file() and SENTINEL.encode() in p.read_bytes()]
    assert leaked == []

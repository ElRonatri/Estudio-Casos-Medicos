"""El CLI real de Claude Code (el incluido en el SDK) contra una API simulada en 127.0.0.1.

Sin red externa. Ver backend/cli_probe.py: streaming, una sola petición sin herramientas, nuestro
prompt de sistema y NINGÚN rastro del contenido en el disco (--no-session-persistence).
"""
from __future__ import annotations

import sys

import pytest

import claude_client
import cli_probe

pytestmark = pytest.mark.skipif(sys.platform == "win32" or claude_client._bundled_cli() is None,
                                reason="requiere el CLI incluido en el wheel de Linux/macOS")


def test_real_cli_streams_without_tools_or_transcripts() -> None:
    report = cli_probe.run(str(claude_client._bundled_cli()), timeout=60)
    assert report["ok"], report


def test_probe_detects_transcripts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: sin --no-session-persistence el CLI guarda la conversación y la sonda lo detecta."""
    original = claude_client.build_options

    def with_persistence(*args: object, **kwargs: object) -> object:
        options = original(*args, **kwargs)  # type: ignore[arg-type]
        options.extra_args.pop("no-session-persistence", None)
        return options

    monkeypatch.setattr(claude_client, "build_options", with_persistence)
    report = cli_probe.run(str(claude_client._bundled_cli()), timeout=60)
    assert report["checks"]["no_transcripts"] is False and report["leaked_files"]

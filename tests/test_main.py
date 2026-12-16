from __future__ import annotations

import json
from pathlib import Path

import main


def test_dev_mode_never_in_frozen() -> None:
    assert main.dev_mode_allowed(True, frozen=False)
    assert not main.dev_mode_allowed(True, frozen=True)


def test_self_test_report(tmp_path: Path, monkeypatch: object) -> None:
    report = tmp_path / "informe.json"
    code = main.main(["--self-test", "--self-test-report", str(report)])
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["checks"]["turnos_roundtrip"] and data["checks"]["prefs_validated"]
    # frontend_bundled depende de haber compilado la interfaz
    assert code == (0 if data["checks"]["frontend_bundled"] else 1)

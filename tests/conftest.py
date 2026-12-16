from __future__ import annotations

from pathlib import Path

import pytest

from turnos import TurnosRepo

CASE_TEXT = "# Caso 1\n\nMujer de 34 años, dolor abdominal.\n"


@pytest.fixture(autouse=True)
def isolated_appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Las pruebas nunca tocan las preferencias ni el perfil reales del usuario."""
    folder = tmp_path / "appdata"
    monkeypatch.setenv("ESTUDIO_TURNOS_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Carpeta de turnos ficticia con dos días."""
    base = tmp_path / "Turnos"
    day1 = base / "2026-12-15"
    day2 = base / "2026-12-16"
    day1.mkdir(parents=True)
    day2.mkdir()
    (day1 / "caso_a.md").write_text(CASE_TEXT, encoding="utf-8")
    (day1 / "caso_b.md").write_text("# Caso 2\n", encoding="utf-8")
    (day1 / "analisis.md").write_text("# Análisis\n", encoding="utf-8")
    (day1 / "notas.txt").write_text("no es un caso", encoding="utf-8")
    (day2 / "caso_c.md").write_text("# Caso 3\n", encoding="utf-8")
    (base / "no-es-un-dia").mkdir()
    (base / "2026-02-30").mkdir()  # fecha imposible
    return base


@pytest.fixture
def repo(root: Path) -> TurnosRepo:
    return TurnosRepo(root)

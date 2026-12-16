"""Estudio Turnos — punto de entrada de la aplicación de escritorio.

Uso:
    python backend/main.py               # usa la interfaz compilada en frontend/dist
    python backend/main.py --dev         # servidor de Vite (npm run dev) + DevTools (sólo desde el código)
    EstudioTurnos.exe --self-test --self-test-report informe.json
                                         # verificación sin ventana (usada por el CI de Windows)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

APP_TITLE = "Estudio Turnos"
DEV_URL = "http://localhost:5173"


def is_frozen() -> bool:
    """True dentro del ejecutable generado por PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    """Ruta a recursos tanto en desarrollo como dentro del ejecutable de PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


def find_frontend() -> Path | None:
    candidates = [resource_path("web", "index.html"), resource_path("frontend", "dist", "index.html")]
    return next((c for c in candidates if c.is_file()), None)


# --------------------------------------------------------------------------- argumentos

@dataclass(frozen=True)
class Config:
    dev: bool
    url: str
    self_test: bool
    self_test_report: Path | None
    probe_cli: str | None = None


def dev_mode_allowed(requested: bool, frozen: bool) -> bool:
    """DevTools sólo desde el código fuente (run-dev.bat), nunca en el ejecutable distribuido.

    En el .exe, `--dev` se ignora: abriría las herramientas de desarrollo (consola con acceso al
    texto de los casos) y apuntaría a un servidor local de Vite.
    """
    return requested and not frozen


def parse_args(argv: list[str] | None = None) -> Config:
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--dev", action="store_true", help="servidor de desarrollo de Vite + DevTools")
    parser.add_argument("--url", default=DEV_URL, help="URL del servidor de desarrollo")
    parser.add_argument("--self-test", action="store_true", help="verificar la instalación sin abrir la ventana")
    parser.add_argument("--self-test-report", type=Path, help="archivo JSON donde escribir el resultado")
    parser.add_argument("--probe-cli", metavar="RUTA",
                        help="(autoprueba) consultar con este claude.exe a una API simulada en 127.0.0.1")
    args = parser.parse_args(argv)
    return Config(dev=dev_mode_allowed(args.dev, is_frozen()), url=args.url, self_test=args.self_test,
                  self_test_report=args.self_test_report, probe_cli=args.probe_cli)


# --------------------------------------------------------------------------- autoprueba

SELF_TEST_CASE = "# Caso ficticio\n\nPaciente de 30 años con cefalea. Hemoglobina 13.1 g/dL.\n"


def _turnos_roundtrip() -> bool:
    """Crea una carpeta de turnos ficticia en un directorio temporal y la lee de vuelta."""
    from turnos import TurnosRepo

    with tempfile.TemporaryDirectory(prefix="estudio-turnos-selftest-") as tmp:
        repo = TurnosRepo(Path(tmp))
        (repo.root / "2026-01-02").mkdir()
        (repo.root / "2026-01-02" / "caso_1.md").write_text(SELF_TEST_CASE, encoding="utf-8")
        repo.append_consulta("2026-01-02", "caso_1.md", "¿Pregunta?", "Respuesta.")
        repo.write_analysis("2026-01-02", "# Análisis\n")
        days = repo.list_days()
        return (len(days) == 1 and days[0].cases == 1 and days[0].consultas == 1 and days[0].has_analysis
                and repo.read_case("2026-01-02", "caso_1.md") == SELF_TEST_CASE)


def _prefs_validated() -> bool:
    from appdata import sanitize_pref

    return sanitize_pref("theme", "dark") == "dark" and sanitize_pref("notas", "texto clínico") is None


def _sensitive_detector_works() -> bool:
    from sensitive import scan

    found = [f.kind for f in scan("RUT 12.345.678-5, fono +56 9 8765 4321, Hb 13.1 g/dL")]
    return found == ["rut", "phone"] and scan(SELF_TEST_CASE) == []


def _claude_sdk_configured() -> bool:
    """El SDK está empaquetado y las opciones salen sin herramientas ni persistencia (sin red)."""
    import claude_client

    with tempfile.TemporaryDirectory() as tmp:
        options = claude_client.build_options("autoprueba", claude_client.ClaudeSettings(), tmp)
    return (options.tools == [] and options.setting_sources == []
            and "no-session-persistence" in options.extra_args)


def _docx_export_works() -> bool:
    """python-docx empaquetado con sus plantillas: un análisis ficticio con título, lista y tabla."""
    import io

    from docx import Document

    from export import markdown_to_docx

    data = markdown_to_docx("# Análisis\n\n- punto\n\n| A | B |\n|---|---|\n| 1 | 2 |\n")
    doc = Document(io.BytesIO(data))
    return doc.paragraphs[0].text == "Análisis" and doc.tables[0].cell(1, 1).text == "2"


def _webview_runtime_loads() -> bool:
    """Carga el motor de la ventana (pythonnet + WebView2 vía WinForms) sin abrir ninguna ventana.

    Falla, por ejemplo, si Windows bloqueó las DLL de un ZIP descargado de internet.
    """
    try:
        import webview.platforms.winforms  # noqa: F401  (carga Python.Runtime.dll y WebView2)
    except Exception as exc:
        from privacy import log_exception

        log_exception(logging.getLogger(__name__), "El motor de la ventana no carga", exc)
        return False
    return True


def self_test(probe_cli: str | None = None) -> dict[str, Any]:
    """Verifica que los módulos y la interfaz empaquetada funcionen. Sólo datos ficticios, sin red."""
    from version import __version__

    checks: dict[str, bool] = {}
    checks["frontend_bundled"] = find_frontend() is not None
    checks["turnos_roundtrip"] = _turnos_roundtrip()
    checks["prefs_validated"] = _prefs_validated()
    checks["sensitive_detector"] = _sensitive_detector_works()
    checks["claude_sdk"] = _claude_sdk_configured()
    checks["export_docx"] = _docx_export_works()
    if sys.platform == "win32":
        checks["webview_runtime"] = _webview_runtime_loads()
    report: dict[str, Any] = {"version": __version__, "frozen": is_frozen()}
    if probe_cli:
        import cli_probe

        report["cli_probe"] = cli_probe.run(probe_cli)
        checks["cli_probe"] = bool(report["cli_probe"]["ok"])
    return {"ok": all(checks.values()), **report, "checks": checks}


# --------------------------------------------------------------------------- aplicación

def run_window(config: Config) -> None:
    import webview

    import appdata
    from api import Api

    dev = config.dev
    url = config.url if dev else str(find_frontend() or "")
    if not dev and not url:
        raise SystemExit("No se encontró la interfaz compilada. Ejecuta: cd frontend && npm install && npm run build")

    # Perfil de WebView2 en una carpeta propia, en modo privado: nada de la página (caché,
    # Local Storage, IndexedDB, volcados de Crashpad) sobrevive al cierre. Se limpia también al
    # iniciar, por si un cierre por error dejó restos. Las preferencias van a prefs.json (backend).
    profile = appdata.webview_profile_dir()
    appdata.cleanup_webview_profile(profile)
    appdata.configure_webview2_environment()
    if sys.platform == "win32":
        try:  # el mismo módulo que usará webview.start() (queda en caché)
            import webview.platforms.winforms as winforms

            chromium = getattr(winforms, "Chromium", None)
            if chromium is None or not appdata.harden_edgechromium(chromium):
                logging.getLogger(__name__).warning("WebView2 sin argumentos de privacidad (motor no Chromium)")
        except Exception as exc:
            logging.getLogger(__name__).warning("No se pudo preparar WebView2 (%s)", type(exc).__name__)

    api = Api()
    window = webview.create_window(
        APP_TITLE,
        url=url,
        js_api=api,
        width=1280,
        height=820,
        min_size=(900, 600),
        background_color="#0f172a",
        text_select=True,
    )
    if window is None:  # pywebview devuelve None si no pudo crear la ventana
        raise SystemExit("No se pudo crear la ventana de la aplicación")
    api._set_window(window)

    # En Windows pywebview usa Edge WebView2 (incluido en Windows 10/11).
    # debug=True (DevTools, menú "Inspeccionar") sólo en desarrollo; ver dev_mode_allowed().
    try:
        webview.start(debug=dev, http_server=not dev, private_mode=True, storage_path=str(profile))
    finally:
        api.shutdown()
        appdata.cleanup_webview_profile(profile)


def main(argv: list[str] | None = None) -> int:
    from privacy import configure_logging, limit_crash_dumps

    config = parse_args(argv)
    configure_logging(dev=config.dev)
    # A diferencia de Anonimize Medical no se bloquea la red: hace falta para hablar con Claude
    # (sólo a través de claude_client.py; ver README, "Privacidad").
    limit_crash_dumps()  # informes de error de Windows sin el heap (texto de los casos)
    if is_frozen() and sys.platform == "win32":
        import winstart

        # ZIP descargado de internet: .NET no cargaría las DLL marcadas (ver winstart.py).
        winstart.unblock_own_files(Path(sys.executable).parent)
    if "--dev" in (argv if argv is not None else sys.argv[1:]) and not config.dev:
        logging.getLogger(__name__).warning("--dev se ignora en el ejecutable distribuido")

    if config.self_test:
        try:
            report = self_test(config.probe_cli)
        except Exception as exc:  # el informe debe escribirse incluso si algo falla
            report = {"ok": False, "error": type(exc).__name__}
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        if config.self_test_report:
            config.self_test_report.write_text(payload, encoding="utf-8")
        else:
            print(payload)
        return 0 if report.get("ok") else 1

    try:
        run_window(config)
    except Exception as exc:
        from privacy import log_exception

        log_exception(logging.getLogger(__name__), "No se pudo abrir la ventana", exc)
        if is_frozen():
            import winstart

            winstart.show_startup_error(exc)
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())

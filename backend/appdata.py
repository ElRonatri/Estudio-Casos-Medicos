"""Qué deja la aplicación en el disco del usuario fuera de la carpeta de turnos, y nada más.

* **Preferencias** (``prefs.json``): idioma, tema, carpeta raíz de turnos y modelo, validadas
  contra una lista cerrada de claves y tipos. Lo que no está en la lista se descarta, de modo que
  ningún texto clínico puede terminar ahí aunque la interfaz lo enviara por error.
* **Perfil de WebView2** (caché, Local Storage, IndexedDB, Crashpad...): la ventana se abre en modo
  privado con un perfil en una carpeta propia que se borra al cerrar y, si quedó de un cierre por
  error, al volver a abrir la aplicación (:func:`cleanup_webview_profile`).

El contenido clínico (casos, consultas y análisis) vive SÓLO en la carpeta de turnos (ver
``turnos.py``).

Rutas en Windows: ``%APPDATA%\\EstudioTurnos\\prefs.json`` y
``%LOCALAPPDATA%\\EstudioTurnos\\WebView2`` (sesión). La variable ``ESTUDIO_TURNOS_DATA_DIR``
reemplaza ambas raíces (pruebas y CI).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

APP_DIR_NAME = "EstudioTurnos"
ENV_DATA_DIR = "ESTUDIO_TURNOS_DATA_DIR"
PREFS_FILE = "prefs.json"
PROFILE_DIR = "WebView2"

# Argumentos para el navegador de WebView2: sin informes de fallos (los volcados de memoria
# podrían contener la página, es decir, texto clínico). pywebview fija su propio argumento;
# se repite aquí porque la variable de entorno de WebView2 lo reemplaza.
WEBVIEW2_ARGS_ENV = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"
WEBVIEW2_ARGS = (
    "--disable-features=ElasticOverscroll",
    "--disable-breakpad",
    "--disable-crash-reporter",
)

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- rutas

def _roots() -> tuple[Path, Path]:
    """(raíz de preferencias, raíz de datos locales)."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        base = Path(override)
        return base, base
    if sys.platform == "win32":
        roaming = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(roaming) / APP_DIR_NAME, Path(local) / APP_DIR_NAME
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "estudio-turnos"
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "estudio-turnos"
    return config, cache


def prefs_path() -> Path:
    return _roots()[0] / PREFS_FILE


def webview_profile_dir() -> Path:
    return _roots()[1] / PROFILE_DIR


# --------------------------------------------------------------------------- perfil de WebView2

def cleanup_webview_profile(path: Path | None = None, attempts: int = 10, delay: float = 0.3) -> bool:
    """Borra el perfil de sesión de WebView2. Reintenta: el navegador tarda en soltar los archivos.

    Devuelve True si la carpeta ya no existe.
    """
    path = path or webview_profile_dir()
    for attempt in range(attempts):
        if not path.exists():
            return True
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return True
        if attempt < attempts - 1:
            time.sleep(delay)
    log.warning("No se pudo borrar por completo el perfil temporal de la ventana")
    return False


# Estado observable de la configuración de WebView2 (lo informa la sonda de privacidad).
WEBVIEW2_STATUS: dict[str, Any] = {"hooked": False, "applied": False}


def _append_args(props: Any) -> None:
    current = str(props.AdditionalBrowserArguments or "")
    missing = [a for a in WEBVIEW2_ARGS if a not in current.split()]
    if missing:
        props.AdditionalBrowserArguments = " ".join([current, *missing]).strip()
    WEBVIEW2_STATUS["applied"] = True


def harden_edgechromium(module: Any) -> bool:
    """Añade WEBVIEW2_ARGS a las propiedades de creación que arma pywebview para WebView2.

    pywebview fija `AdditionalBrowserArguments` en el código, ese valor tiene prioridad sobre la
    variable de entorno, y WebView2 lo lee al llamar a `EnsureCoreWebView2Async` al final de
    `EdgeChrome.__init__` (lo mostró la sonda en el CI: modificarlo después no surte efecto).
    El primer punto entre `self.webview.CreationProperties = props` y esa llamada es
    `self.form = form`: se instala una propiedad `form` que completa los argumentos al asignarse.
    `tests/test_disk_privacy.py` verifica ese orden en el código de pywebview instalado.
    """
    cls = getattr(module, "EdgeChrome", None)
    if cls is None:
        return False
    if WEBVIEW2_STATUS.get("hooked_class") is cls:
        return True

    def get_form(self: Any) -> Any:
        return self.__dict__.get("_estudio_form")

    def set_form(self: Any, value: Any) -> None:
        self.__dict__["_estudio_form"] = value
        try:
            _append_args(self.webview.CreationProperties)
        except Exception as exc:  # nunca impedir que la ventana abra
            WEBVIEW2_STATUS["error"] = type(exc).__name__
            log.warning("No se pudieron fijar los argumentos de WebView2 (%s)", type(exc).__name__)

    cls.form = property(get_form, set_form)
    WEBVIEW2_STATUS.update(hooked=True, hooked_class=cls)
    return True


def configure_webview2_environment(env: dict[str, str] | None = None) -> None:
    """Fija los argumentos del navegador de WebView2 (sin informes de fallos)."""
    target = os.environ if env is None else env
    target[WEBVIEW2_ARGS_ENV] = " ".join(WEBVIEW2_ARGS)


# --------------------------------------------------------------------------- preferencias

_MODEL = re.compile(r"^[A-Za-z0-9._\[\]-]{1,64}$")
MAX_PATH_CHARS = 1024


def _root_folder(value: Any) -> Any:
    """Carpeta raíz de turnos: ruta absoluta, de una línea y de largo razonable ("" = por defecto)."""
    if not isinstance(value, str) or len(value) > MAX_PATH_CHARS or any(c in value for c in "\r\n\0"):
        return None
    if value == "":
        return value
    return value if Path(value).is_absolute() or re.match(r"^[A-Za-z]:[\\/]", value) else None


def _model(value: Any) -> Any:
    """Identificador de modelo (p. ej. "claude-opus-5-5", "sonnet") o "" para el de la sesión."""
    return value if isinstance(value, str) and (value == "" or _MODEL.match(value)) else None


PREF_RULES: dict[str, Any] = {
    "uiLanguage": lambda v: v if v in ("es", "en") else None,
    "theme": lambda v: v if v in ("light", "dark") else None,
    "turnosRoot": _root_folder,
    "model": _model,
    "authMode": lambda v: v if v in ("session", "api_key") else None,
}


def sanitize_pref(key: str, value: Any) -> Any:
    """Valor aceptado para la preferencia, o None si la clave o el valor no están permitidos."""
    rule = PREF_RULES.get(key)
    return None if rule is None else rule(value)


class PrefStore:
    """Preferencias en un JSON pequeño, escrito de forma atómica y validado al leer y al escribir."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or prefs_path()
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        clean = {k: sanitize_pref(k, v) for k, v in raw.items()}
        return {k: v for k, v in clean.items() if v is not None}

    def set(self, key: str, value: Any) -> bool:
        clean = sanitize_pref(key, value)
        if clean is None:
            return False
        with self._lock:
            data = self.load()
            data[key] = clean
            self._write(data)
        return True

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)  # atómico: nunca queda un archivo a medias

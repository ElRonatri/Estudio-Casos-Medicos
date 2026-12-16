"""Privacidad operativa: logging sin contenido clínico y sin volcados de memoria con el heap.

Reglas (heredadas de Anonimize Medical):
* Los mensajes de log nunca incluyen texto de casos, preguntas, respuestas de Claude, nombres de
  archivo de casos ni hallazgos del detector de datos sensibles.
* De las excepciones sólo se registra el TIPO y la pila de llamadas (archivo, línea, función).
  El mensaje se omite: algunas lo construyen con fragmentos del contenido.
* Las librerías que procesan contenido (o lo reciben por la red) quedan en WARNING incluso en
  modo desarrollo.

A diferencia de Anonimize Medical, esta aplicación SÍ usa la red, pero sólo para hablar con
Claude a través de claude-agent-sdk (ver claude_client.py). No hay bloqueo de red global.
"""

from __future__ import annotations

import logging
import sys
import traceback

# Librerías de terceros que ven contenido clínico (documentos, prompts o respuestas).
QUIET_LOGGERS = ("docx", "bottle", "urllib3", "httpx", "httpcore", "anyio", "claude_agent_sdk", "markdown")


def exception_summary(exc: BaseException) -> str:
    """Tipo de la excepción y pila de llamadas, SIN el mensaje (que puede contener datos)."""
    frames = traceback.extract_tb(exc.__traceback__)
    stack = " <- ".join(f"{f.filename.rsplit('/', 1)[-1].rsplit(chr(92), 1)[-1]}:{f.lineno}:{f.name}"
                        for f in reversed(frames[-6:]))
    return f"{type(exc).__module__}.{type(exc).__qualname__} at {stack or '?'}"


def log_exception(logger: logging.Logger, message: str, exc: BaseException, *args: object) -> None:
    """Registra un error sin contenido clínico. `message` y `args` no deben llevar datos de casos."""
    logger.error(message + " [%s]", *args, exception_summary(exc))


def configure_logging(dev: bool = False) -> None:
    level = logging.DEBUG if dev else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    if sys.stderr is None:  # ejecutable sin consola (PyInstaller --windowed)
        root.addHandler(logging.NullHandler())
    else:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(handler)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


# --------------------------------------------------------------------------- volcados de memoria

WER_FAULT_REPORTING_FLAG_NOHEAP = 1  # werapi.h


def is_windows() -> bool:
    return sys.platform == "win32"


def limit_crash_dumps() -> bool:
    """Excluye el heap (donde viven los casos y las respuestas) de los informes de error de Windows.

    Afecta sólo a este proceso y no cambia la configuración del sistema. Devuelve True si se aplicó.
    """
    if not is_windows():
        return False
    try:
        import ctypes

        wer = getattr(ctypes, "WinDLL")("wer.dll")  # noqa: B009 (sólo existe en Windows)
        return int(wer.WerSetFlags(WER_FAULT_REPORTING_FLAG_NOHEAP)) == 0  # S_OK
    except (OSError, AttributeError):
        return False

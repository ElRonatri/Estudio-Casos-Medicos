"""Carpeta de turnos: el ÚNICO lugar donde la aplicación guarda contenido clínico.

Estructura (la raíz es configurable; por defecto ``Documentos\\Turnos``)::

    Turnos\\
      AAAA-MM-DD\\
        *.md              casos ya anonimizados (los exporta Anonimize Medical)
        consultas.jsonl   una línea JSON por pregunta/respuesta: hora, archivo, pregunta, respuesta
        analisis.md       análisis de la jornada

Todas las rutas que llegan desde la interfaz (día y nombre de archivo) se validan aquí: un día
es una fecha ISO real y un caso es un nombre de archivo ``.md`` sin separadores que, una vez
resuelto, queda dentro de la carpeta del día. Nada de este módulo registra nombres ni contenido.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

CASE_SUFFIX = ".md"
ANALYSIS_FILE = "analisis.md"
CONSULTAS_FILE = "consultas.jsonl"
DEFAULT_FOLDER_NAME = "Turnos"
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_CASE_BYTES = 2 * 1024 * 1024  # un caso anonimizado son unos pocos KB
MAX_NAME_CHARS = 200
_FORBIDDEN_NAME_CHARS = set('/\\:*?"<>|') | {chr(c) for c in range(32)}
CONSULTA_FIELDS = ("hora", "archivo", "pregunta", "respuesta")


class TurnosError(Exception):
    """Error con un código estable que la interfaz traduce (sin datos en el mensaje)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --------------------------------------------------------------------------- raíz por defecto

def documents_dir() -> Path:
    """Carpeta «Documentos» del usuario (respeta la redirección a OneDrive en Windows)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            shell32 = getattr(ctypes, "windll").shell32  # noqa: B009 (sólo existe en Windows)
            if shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # CSIDL_PERSONAL
                return Path(buf.value)
        except (OSError, AttributeError):
            pass
    return Path.home() / "Documents"


def default_root() -> Path:
    return documents_dir() / DEFAULT_FOLDER_NAME


# --------------------------------------------------------------------------- modelos

@dataclass(frozen=True)
class DaySummary:
    day: str
    cases: int
    consultas: int
    has_analysis: bool

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CaseInfo:
    name: str
    size: int
    modified: float
    consultas: int

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def valid_day(day: Any) -> bool:
    if not isinstance(day, str) or not DAY_RE.match(day):
        return False
    try:
        date.fromisoformat(day)
    except ValueError:
        return False
    return True


def valid_case_name(name: Any) -> bool:
    """Nombre de archivo .md simple, que no sea el análisis ni un archivo oculto."""
    return (isinstance(name, str) and 0 < len(name) <= MAX_NAME_CHARS
            and name.lower().endswith(CASE_SUFFIX) and len(name) > len(CASE_SUFFIX)
            and name.lower() != ANALYSIS_FILE and not name.startswith(".")
            and not name.endswith((" ", ".")) and name.strip() == name
            and not any(c in _FORBIDDEN_NAME_CHARS for c in name))


def _is_case_file(path: Path) -> bool:
    return path.is_file() and valid_case_name(path.name)


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)  # nunca queda un archivo a medias


def read_jsonl(path: Path, fields: tuple[str, ...]) -> list[dict[str, str]]:
    """Lectura tolerante: se ignoran líneas dañadas o incompletas (p. ej. un corte de luz)."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    records = []
    for line in lines:
        try:
            raw = json.loads(line)
        except ValueError:
            continue
        if isinstance(raw, dict) and all(isinstance(raw.get(k), str) for k in fields):
            records.append({k: raw[k] for k in fields})
    return records


def append_jsonl(path: Path, record: dict[str, str], lock: threading.Lock) -> None:
    """Agrega una línea JSON (una sola escritura, con fsync)."""
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with lock:
        # Si la última línea quedó a medias (cierre abrupto), se empieza en una línea nueva.
        prefix = ""
        try:
            if path.stat().st_size > 0:
                with path.open("rb") as fh:
                    fh.seek(-1, os.SEEK_END)
                    prefix = "" if fh.read(1) == b"\n" else "\n"
        except FileNotFoundError:
            pass
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(prefix + line)
            fh.flush()
            os.fsync(fh.fileno())


# --------------------------------------------------------------------------- repositorio

class TurnosRepo:
    """Acceso a la carpeta de turnos con rutas validadas."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._lock = threading.Lock()

    # ----------------------------------------------------------------- rutas

    def exists(self) -> bool:
        return self.root.is_dir()

    def day_dir(self, day: Any) -> Path:
        if not valid_day(day):
            raise TurnosError("invalid_day")
        return self.root / str(day)

    def _existing_day_dir(self, day: Any) -> Path:
        folder = self.day_dir(day)
        if not folder.is_dir():
            raise TurnosError("day_not_found")
        return folder

    def case_path(self, day: Any, name: Any) -> Path:
        folder = self._existing_day_dir(day)
        if not valid_case_name(name):
            raise TurnosError("invalid_case")
        path = folder / str(name)
        try:
            inside = path.resolve().parent == folder.resolve()
        except OSError:
            inside = False
        if not inside:
            raise TurnosError("invalid_case")
        if not path.is_file():
            raise TurnosError("case_not_found")
        return path

    # ----------------------------------------------------------------- lectura

    def list_days(self) -> list[DaySummary]:
        """Días con carpeta válida, del más reciente al más antiguo."""
        if not self.exists():
            return []
        days: list[DaySummary] = []
        for entry in self.root.iterdir():
            if not entry.is_dir() or not valid_day(entry.name):
                continue
            cases = sum(1 for p in entry.iterdir() if _is_case_file(p))
            days.append(DaySummary(day=entry.name, cases=cases,
                                   consultas=len(self._read_consultas_file(entry)),
                                   has_analysis=(entry / ANALYSIS_FILE).is_file()))
        days.sort(key=lambda d: d.day, reverse=True)
        return days

    def list_cases(self, day: Any) -> list[CaseInfo]:
        folder = self._existing_day_dir(day)
        counts: dict[str, int] = {}
        for record in self._read_consultas_file(folder):
            counts[record["archivo"]] = counts.get(record["archivo"], 0) + 1
        cases = []
        for path in folder.iterdir():
            if not _is_case_file(path):
                continue
            stat = path.stat()
            cases.append(CaseInfo(name=path.name, size=stat.st_size, modified=stat.st_mtime,
                                  consultas=counts.get(path.name, 0)))
        cases.sort(key=lambda c: (c.modified, c.name))
        return cases

    def read_case(self, day: Any, name: Any) -> str:
        path = self.case_path(day, name)
        if path.stat().st_size > MAX_CASE_BYTES:
            raise TurnosError("case_too_large")
        return path.read_text(encoding="utf-8-sig", errors="replace")

    def read_consultas(self, day: Any, name: Any | None = None) -> list[dict[str, str]]:
        """Consultas del día (o sólo las de un caso), en orden de registro."""
        records = self._read_consultas_file(self._existing_day_dir(day))
        if name is None:
            return records
        if not valid_case_name(name):
            raise TurnosError("invalid_case")
        return [r for r in records if r["archivo"] == name]

    @staticmethod
    def _read_consultas_file(folder: Path) -> list[dict[str, str]]:
        return read_jsonl(folder / CONSULTAS_FILE, CONSULTA_FIELDS)

    def read_analysis(self, day: Any) -> str | None:
        path = self._existing_day_dir(day) / ANALYSIS_FILE
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        except FileNotFoundError:
            return None

    # ----------------------------------------------------------------- escritura

    def append_consulta(self, day: Any, name: Any, pregunta: str, respuesta: str,
                        when: datetime | None = None) -> dict[str, str]:
        """Agrega una línea a consultas.jsonl (una sola escritura por línea, con fsync)."""
        self.case_path(day, name)  # el caso debe existir en ese día
        record = {
            "hora": (when or datetime.now()).isoformat(timespec="seconds"),
            "archivo": str(name),
            "pregunta": pregunta,
            "respuesta": respuesta,
        }
        append_jsonl(self.day_dir(day) / CONSULTAS_FILE, record, self._lock)
        return record

    def write_case(self, day: Any, name: Any, text: str) -> Path:
        """Reemplaza el texto de un caso existente (p. ej. para quitar un dato identificable)."""
        path = self.case_path(day, name)
        if len(text.encode("utf-8")) > MAX_CASE_BYTES:
            raise TurnosError("case_too_large")
        with self._lock:
            atomic_write(path, text)
        return path

    def write_analysis(self, day: Any, text: str) -> Path:
        path = self._existing_day_dir(day) / ANALYSIS_FILE
        with self._lock:
            atomic_write(path, text)
        return path

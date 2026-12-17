"""Casos de sala (hospitalizados): un caso que se sigue varios días.

Viven dentro de la misma carpeta raíz que los turnos, así que todo el contenido clínico sigue en
un solo lugar::

    Turnos\\
      Sala\\
        cama12_neumonia\\
          encabezado.md     texto previo a la primera nota (datos generales ya anonimizados)
          2026-12-14.md     notas de ese día (ingreso, evoluciones, interconsultas…)
          2026-12-15.md
          consultas.jsonl   una línea JSON por pregunta: hora, pregunta, respuesta
          analisis.md       análisis del caso
          caso.json         estado: {"estado": "en_curso" | "alta", "alta": "AAAA-MM-DD" | null}

La historia llega como un solo documento (el PDF completo del sistema de salud, anonimizado).
``splitter`` propone las partes; ``compare_import`` dice cuáles son nuevas, iguales o distintas
a lo guardado y ``apply_import`` guarda las nuevas y, sólo si se pide, reemplaza las distintas.
Ningún día guardado se borra al reimportar.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from splitter import HEADER_KEY, normalize_text
from turnos import (
    ANALYSIS_FILE,
    CONSULTAS_FILE,
    MAX_CASE_BYTES,
    TurnosError,
    append_jsonl,
    atomic_write,
    read_jsonl,
    valid_day,
)

SALA_DIR = "Sala"
HEADER_FILE = f"{HEADER_KEY}.md"
STATE_FILE = "caso.json"
STATE_OPEN = "en_curso"
STATE_DISCHARGED = "alta"
STATES = (STATE_OPEN, STATE_DISCHARGED)
SALA_CONSULTA_FIELDS = ("hora", "pregunta", "respuesta")
MAX_CASE_ID_CHARS = 80
MAX_PARTS = 400
_FORBIDDEN = set('/\\:*?"<>|') | {chr(c) for c in range(32)}
_RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}

STATUS_NEW = "new"
STATUS_SAME = "same"
STATUS_CHANGED = "changed"


def valid_case_id(case_id: Any) -> bool:
    """Nombre de carpeta simple y portable (Windows), sin rutas ni nombres reservados."""
    return (isinstance(case_id, str) and 0 < len(case_id) <= MAX_CASE_ID_CHARS
            and case_id.strip() == case_id and not case_id.startswith(".")
            and not case_id.endswith((" ", ".")) and not any(c in _FORBIDDEN for c in case_id)
            and case_id.split(".")[0].lower() not in _RESERVED)


def valid_part_key(key: Any) -> bool:
    return key == HEADER_KEY or valid_day(key)


def _file_for(key: str) -> str:
    return f"{key}.md"


@dataclass(frozen=True)
class SalaCaseSummary:
    id: str
    estado: str
    alta: str | None
    dias: int
    primero: str | None
    ultimo: str | None
    estadia: int          # días de hospitalización (del primer día al alta o al último registrado)
    consultas: int
    has_analysis: bool
    modified: float

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def length_of_stay(first: str | None, last: str | None, alta: str | None) -> int:
    if not first:
        return 0
    end = alta or last or first
    return max(1, (date.fromisoformat(end) - date.fromisoformat(first)).days + 1)


def validate_parts(parts: Any) -> list[tuple[str, str]]:
    """Partes que llegan desde la interfaz: [{key, text}], sin claves repetidas."""
    if not isinstance(parts, list) or not 0 < len(parts) <= MAX_PARTS:
        raise TurnosError("invalid_parts")
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for part in parts:
        if not isinstance(part, dict):
            raise TurnosError("invalid_parts")
        key, text = part.get("key"), part.get("text")
        if not valid_part_key(key) or not isinstance(text, str) or key in seen:
            raise TurnosError("invalid_parts")
        if len(text.encode("utf-8")) > MAX_CASE_BYTES:
            raise TurnosError("case_too_large")
        seen.add(str(key))
        if text.strip():
            out.append((str(key), text if text.endswith("\n") else text + "\n"))
    if not out:
        raise TurnosError("invalid_parts")
    return out


class SalaRepo:
    """Acceso a ``<raíz>\\Sala`` con rutas validadas."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.base = self.root / SALA_DIR
        self._lock = threading.Lock()

    # ----------------------------------------------------------------- rutas

    def case_dir(self, case_id: Any) -> Path:
        if not valid_case_id(case_id):
            raise TurnosError("invalid_case")
        folder = self.base / str(case_id)
        try:
            inside = folder.resolve().parent == self.base.resolve()
        except OSError:
            inside = False
        if not inside:
            raise TurnosError("invalid_case")
        return folder

    def _existing(self, case_id: Any) -> Path:
        folder = self.case_dir(case_id)
        if not folder.is_dir():
            raise TurnosError("case_not_found")
        return folder

    def _part_path(self, case_id: Any, key: Any) -> Path:
        if not valid_part_key(key):
            raise TurnosError("invalid_day")
        return self._existing(case_id) / _file_for(str(key))

    # ----------------------------------------------------------------- lectura

    @staticmethod
    def _day_keys(folder: Path) -> list[str]:
        return sorted(p.stem for p in folder.iterdir()
                      if p.is_file() and p.suffix == ".md" and valid_day(p.stem))

    def _state(self, folder: Path) -> dict[str, Any]:
        try:
            raw = json.loads((folder / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        estado = raw.get("estado") if isinstance(raw, dict) else None
        alta = raw.get("alta") if isinstance(raw, dict) else None
        if estado not in STATES:
            estado = STATE_OPEN
        if estado != STATE_DISCHARGED or not valid_day(alta):
            alta = None
        return {"estado": estado, "alta": alta}

    def _summary(self, folder: Path) -> SalaCaseSummary:
        days = self._day_keys(folder)
        state = self._state(folder)
        first, last = (days[0], days[-1]) if days else (None, None)
        modified = max([p.stat().st_mtime for p in folder.iterdir() if p.is_file()] or [folder.stat().st_mtime])
        return SalaCaseSummary(
            id=folder.name, estado=state["estado"], alta=state["alta"], dias=len(days),
            primero=first, ultimo=last, estadia=length_of_stay(first, last, state["alta"]),
            consultas=len(read_jsonl(folder / CONSULTAS_FILE, SALA_CONSULTA_FIELDS)),
            has_analysis=(folder / ANALYSIS_FILE).is_file(), modified=modified)

    def list_cases(self) -> list[SalaCaseSummary]:
        """Casos en curso primero; dentro de cada grupo, el de actividad más reciente primero."""
        if not self.base.is_dir():
            return []
        cases = [self._summary(p) for p in self.base.iterdir() if p.is_dir() and valid_case_id(p.name)]
        cases.sort(key=lambda c: (c.estado != STATE_OPEN, -(date.fromisoformat(c.ultimo).toordinal()
                                                           if c.ultimo else 0), -c.modified, c.id))
        return cases

    def summary(self, case_id: Any) -> SalaCaseSummary:
        return self._summary(self._existing(case_id))

    def read_parts(self, case_id: Any) -> dict[str, str]:
        """Encabezado (si existe) y días, en orden cronológico."""
        folder = self._existing(case_id)
        parts: dict[str, str] = {}
        for key in [HEADER_KEY, *self._day_keys(folder)]:
            path = folder / _file_for(key)
            if path.is_file():
                if path.stat().st_size > MAX_CASE_BYTES:
                    raise TurnosError("case_too_large")
                parts[key] = path.read_text(encoding="utf-8-sig", errors="replace")
        return parts

    def read_consultas(self, case_id: Any) -> list[dict[str, str]]:
        return read_jsonl(self._existing(case_id) / CONSULTAS_FILE, SALA_CONSULTA_FIELDS)

    def read_analysis(self, case_id: Any) -> str | None:
        try:
            return (self._existing(case_id) / ANALYSIS_FILE).read_text(encoding="utf-8-sig", errors="replace")
        except FileNotFoundError:
            return None

    # ----------------------------------------------------------------- importación

    def compare_import(self, case_id: Any, parts: Any) -> list[dict[str, str]]:
        """Estado de cada parte propuesta frente a lo guardado: new / same / changed."""
        proposed = validate_parts(parts)
        folder = self.case_dir(case_id)
        out = []
        for key, text in proposed:
            path = folder / _file_for(key)
            if not path.is_file():
                status = STATUS_NEW
            else:
                current = path.read_text(encoding="utf-8-sig", errors="replace")
                status = STATUS_SAME if normalize_text(current) == normalize_text(text) else STATUS_CHANGED
            out.append({"key": key, "status": status})
        return out

    def apply_import(self, case_id: Any, parts: Any, replace: Any = ()) -> dict[str, int]:
        """Guarda las partes nuevas y reemplaza sólo las distintas que estén en ``replace``.

        Crea el caso si no existe. Los días guardados que no vienen en la importación se conservan.
        """
        proposed = validate_parts(parts)
        if not isinstance(replace, (list, tuple)) or not all(isinstance(k, str) for k in replace):
            raise TurnosError("invalid_parts")
        to_replace = set(replace)
        folder = self.case_dir(case_id)
        counts = {"added": 0, "replaced": 0, "same": 0, "kept": 0}
        with self._lock:
            folder.mkdir(parents=True, exist_ok=True)
            for key, text in proposed:
                path = folder / _file_for(key)
                if not path.is_file():
                    atomic_write(path, text)
                    counts["added"] += 1
                    continue
                current = path.read_text(encoding="utf-8-sig", errors="replace")
                if normalize_text(current) == normalize_text(text):
                    counts["same"] += 1
                elif key in to_replace:
                    atomic_write(path, text)
                    counts["replaced"] += 1
                else:
                    counts["kept"] += 1
        return counts

    # ----------------------------------------------------------------- escritura

    def create_case(self, case_id: Any) -> Path:
        folder = self.case_dir(case_id)
        with self._lock:
            if folder.exists():
                raise TurnosError("case_exists")
            folder.mkdir(parents=True)
        return folder

    def write_part(self, case_id: Any, key: Any, text: Any) -> Path:
        """Edita (o agrega a mano) el encabezado o un día."""
        path = self._part_path(case_id, key)
        if not isinstance(text, str):
            raise TurnosError("invalid_parts")
        if len(text.encode("utf-8")) > MAX_CASE_BYTES:
            raise TurnosError("case_too_large")
        with self._lock:
            atomic_write(path, text)
        return path

    def set_state(self, case_id: Any, estado: Any, alta: Any = None) -> SalaCaseSummary:
        folder = self._existing(case_id)
        if estado not in STATES:
            raise TurnosError("invalid_state")
        if estado == STATE_DISCHARGED:
            if not valid_day(alta):
                raise TurnosError("invalid_day")
        else:
            alta = None
        with self._lock:
            atomic_write(folder / STATE_FILE, json.dumps({"estado": estado, "alta": alta}) + "\n")
        return self._summary(folder)

    def append_consulta(self, case_id: Any, pregunta: str, respuesta: str,
                        when: datetime | None = None) -> dict[str, str]:
        folder = self._existing(case_id)
        record = {"hora": (when or datetime.now()).isoformat(timespec="seconds"),
                  "pregunta": pregunta, "respuesta": respuesta}
        append_jsonl(folder / CONSULTAS_FILE, record, self._lock)
        return record

    def write_analysis(self, case_id: Any, text: str) -> Path:
        path = self._existing(case_id) / ANALYSIS_FILE
        with self._lock:
            atomic_write(path, text)
        return path

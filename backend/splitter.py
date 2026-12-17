"""Separación por día de una historia de hospitalización exportada como un solo documento.

El sistema de salud entrega un PDF con todo el episodio (ingreso, evoluciones, interconsultas…);
Anonimize Medical lo convierte en un ``.md``. Aquí se corta ese texto en una parte por fecha:

* Se quitan las marcas de página que agrega Anonimize (``*Página 3*``, ``---``) y las líneas tipo
  «Página 3 de 10».
* Un **encabezado de nota** es una línea corta con una fecha cerca del comienzo, ya sea al inicio
  de la línea o precedida de un rótulo («Evolución», «Ingreso», «Fecha:»…). Las filas de tablas
  y las fechas de nacimiento nunca cuentan.
* Si varios encabezados comparten el mismo rótulo (el formato del sistema), sólo se aceptan esos
  y los rótulos principales (ingreso, evolución, epicrisis…): así una mención suelta como
  «Control 20/12/2026» dentro del texto no corta la nota.
* Los datos del episodio («Fecha de ingreso: 14/12/2026», «F. egreso: …») no abren notas, y una
  línea idéntica que se repite cuenta sólo la primera vez.
* El corte incluye el título que antecede al encabezado (``## EVOLUCIÓN MÉDICA``) y los rótulos
  pegados a él («Servicio: …»).
* El texto previo a la primera nota es el *encabezado* del caso. Las notas de un mismo día se
  juntan en orden de aparición; los días quedan en orden cronológico aunque el documento venga
  del más reciente al más antiguo.

El resultado es sólo una propuesta: la interfaz la muestra antes de guardar y permite corregirla.
Este módulo no registra contenido.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

HEADER_KEY = "encabezado"
MAX_HEADER_CHARS = 140
MAX_PREFIX_CHARS = 60
MAX_SOURCE_CHARS = 3_000_000
WIDE_SPAN_DAYS = 180

PRIMARY_KEYWORDS = ("evolucion", "ingreso", "egreso", "epicrisis", "interconsulta", "nota medica",
                    "nota de", "visita", "ronda", "anamnesis", "protocolo operatorio")
KEYWORDS = PRIMARY_KEYWORDS + ("fecha", "nota", "control", "registro", "atencion", "procedimiento",
                               "indicaciones", "alta", "hospitalizacion", "turno", "dia")
_PRIMARY_RE = re.compile(r"\b(" + "|".join(PRIMARY_KEYWORDS) + r")(es|s)?\b")
_KEYWORD_RE = re.compile(r"\b(" + "|".join(KEYWORDS) + r")(es|s)?\b")
_BIRTH_RE = re.compile(r"\b(nacimiento|nac\b|f\.?\s?nac|fnac|naci[oó])", re.IGNORECASE)
# Datos del episodio («Fecha de ingreso: …»): describen el caso, no abren una nota.
_META_RE = re.compile(r"\b(f|fecha)\.?\s*(de\s+|del\s+)?(ingreso|hospitalizacion|admision|egreso|alta)\b")

_MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
           "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11,
           "diciembre": 12}
_DMY_RE = re.compile(r"(?<![\d/.\-])(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?![\d/\-]|\.\d)")
_YMD_RE = re.compile(r"(?<![\d/.\-])(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})(?![\d/\-])")
_LONG_RE = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(_MONTHS) + r")\s+(?:de|del)\s+(\d{4})\b",
                      re.IGNORECASE)

_PAGE_MARK_RE = re.compile(r"^\s*(\*(p[aá]gina|page)\s+\d+\*|=+\s*(p[aá]gina|page)\s+\d+\s*=+)\s*$",
                           re.IGNORECASE)
_PAGE_OF_RE = re.compile(r"^\s*(p[aá]g(ina)?\.?|page)\s*\d+\s*((de|of|/)\s*\d+)?\s*$", re.IGNORECASE)
_RULE_RE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
_KV_LINE_RE = re.compile(r"^\s*[-*]\s+\*\*[^*]{1,45}:\*\*")
_BOLD_LINE_RE = re.compile(r"^\s*\*\*[^*]+\*\*\s*$")
_HEADING_RE = re.compile(r"^\s*#{1,6}\s+\S")


@dataclass(frozen=True)
class Part:
    """Una parte propuesta: el encabezado del caso o las notas de un día."""

    key: str          # "encabezado" o "AAAA-MM-DD"
    text: str
    notes: int        # notas juntadas en este día (0 para el encabezado)
    title: str        # primera línea del encabezado de la primera nota, para la vista previa

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SplitResult:
    parts: list[Part] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def days(self) -> list[Part]:
        return [p for p in self.parts if p.key != HEADER_KEY]

    def to_json(self) -> dict[str, Any]:
        return {"parts": [p.to_json() for p in self.parts], "warnings": list(self.warnings)}


# --------------------------------------------------------------------------- utilidades de texto

def fold(text: str) -> str:
    """Minúsculas sin tildes, para comparar rótulos."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def plain(line: str) -> str:
    """Texto de una línea Markdown sin marcas (#, >, viñetas, negritas)."""
    text = re.sub(r"^\s*(#{1,6}|>|[-*+]|\d{1,3}[.)])\s+", "", line)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    return " ".join(text.split())


def _valid(year: int, month: int, day: int) -> date | None:
    if year < 100:
        year += 2000
    if not 1990 <= year <= 2100:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def find_date(text: str) -> tuple[date, int] | None:
    """Primera fecha válida del texto y su posición."""
    found: list[tuple[int, date]] = []
    for m in _DMY_RE.finditer(text):
        d = _valid(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if d:
            found.append((m.start(), d))
            break
    for m in _YMD_RE.finditer(text):
        d = _valid(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            found.append((m.start(), d))
            break
    for m in _LONG_RE.finditer(text):
        d = _valid(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
        if d:
            found.append((m.start(), d))
            break
    if not found:
        return None
    pos, d = min(found, key=lambda item: item[0])
    return d, pos


def clean_source(text: str) -> list[str]:
    """Líneas del documento sin marcas de página (ni la regla ``---`` que las antecede)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").split("\n")
    out: list[str] = []
    for line in lines:
        if _PAGE_MARK_RE.match(line) or _PAGE_OF_RE.match(line):
            while out and not out[-1].strip():
                out.pop()
            if out and _RULE_RE.match(out[-1]):
                out.pop()
            continue
        out.append(line.rstrip())
    return out


def normalize_text(text: str) -> str:
    """Forma canónica para comparar dos versiones de una nota (espacios y saltos de línea)."""
    lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


# --------------------------------------------------------------------------- detección

@dataclass(frozen=True)
class _Candidate:
    index: int
    day: date
    signature: str
    exact: str
    primary: bool


def _signature(prefix: str) -> str:
    return re.sub(r"[^a-z]+", " ", fold(prefix)).strip()


def _candidates(lines: list[str]) -> list[_Candidate]:
    found: list[_Candidate] = []
    for index, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith("|"):
            continue  # filas de tablas (exámenes) nunca abren una nota
        text = plain(line)
        if not text or len(text) > MAX_HEADER_CHARS:
            continue
        hit = find_date(text)
        if hit is None:
            continue
        day, pos = hit
        if pos > MAX_PREFIX_CHARS or _BIRTH_RE.search(text):
            continue
        prefix = fold(text[:pos])
        context = fold(text)
        if _META_RE.search(prefix):
            continue
        if pos > 0 and not _KEYWORD_RE.search(prefix):
            continue
        previous = fold(_previous_heading(lines, index))
        primary = bool(_PRIMARY_RE.search(prefix) or _PRIMARY_RE.search(previous)
                       or (pos == 0 and _PRIMARY_RE.search(context)))
        found.append(_Candidate(index=index, day=day, signature=_signature(text[:pos]),
                                exact=fold(text), primary=primary))
    return found


def _previous_heading(lines: list[str], index: int) -> str:
    """Título inmediatamente anterior (saltando rótulos pegados y líneas en blanco)."""
    i = index - 1
    while i >= 0 and lines[i].strip() and _KV_LINE_RE.match(lines[i]) and index - i <= 3:
        i -= 1
    while i >= 0 and not lines[i].strip():
        i -= 1
    if i >= 0 and (_HEADING_RE.match(lines[i]) or _BOLD_LINE_RE.match(lines[i])):
        return plain(lines[i])
    return ""


def _select(candidates: list[_Candidate]) -> list[_Candidate]:
    # Una línea idéntica repetida (p. ej. un encabezado de página) cuenta una sola vez.
    seen: set[str] = set()
    unique: list[_Candidate] = []
    for c in candidates:
        if c.exact in seen:
            continue
        seen.add(c.exact)
        unique.append(c)
    # Si hay un formato de encabezado que se repite, se usa ése (y los rótulos principales).
    counts = Counter(c.signature for c in unique)
    if any(n >= 2 for n in counts.values()):
        return [c for c in unique if counts[c.signature] >= 2 or c.primary]
    return unique


def _cut_start(lines: list[str], index: int, floor: int) -> int:
    """Primera línea de la nota: incluye rótulos pegados y el título que la antecede."""
    start = index
    i = index - 1
    while i > floor and lines[i].strip() and (_KV_LINE_RE.match(lines[i]) or _BOLD_LINE_RE.match(lines[i])) \
            and index - i <= 3:
        start = i
        i -= 1
    j = i
    while j > floor and not lines[j].strip():
        j -= 1
    if j > floor and lines[j].strip() and (_HEADING_RE.match(lines[j]) or _BOLD_LINE_RE.match(lines[j])):
        start = j
    return start


def _join(lines: list[str]) -> str:
    text = "\n".join(lines).strip("\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    while True:  # una regla suelta al final (separador de páginas) no aporta
        stripped = text.rstrip()
        last = stripped.rsplit("\n", 1)[-1] if stripped else ""
        if stripped and _RULE_RE.match(last):
            text = stripped[: len(stripped) - len(last)]
            continue
        return stripped.strip("\n") + "\n" if stripped.strip() else ""


def split_history(text: str, today: date | None = None) -> SplitResult:
    """Propuesta de partes (encabezado + un día por fecha) para un documento completo."""
    result = SplitResult()
    if len(text) > MAX_SOURCE_CHARS:
        result.warnings.append("too_large")
        return result
    lines = clean_source(text)
    chosen = _select(_candidates(lines))
    if not chosen:
        body = _join(lines)
        if body:
            result.warnings.append("no_dates")
        return result

    starts: list[tuple[int, _Candidate]] = []
    floor = -1
    for c in chosen:
        start = _cut_start(lines, c.index, floor)
        starts.append((start, c))
        floor = c.index

    preamble = _join(lines[: starts[0][0]])
    if preamble.strip():
        result.parts.append(Part(key=HEADER_KEY, text=preamble, notes=0, title=""))

    by_day: dict[date, list[str]] = {}
    titles: dict[date, str] = {}
    notes: Counter[date] = Counter()
    for n, (start, c) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
        chunk = _join(lines[start:end])
        if not chunk:
            continue
        by_day.setdefault(c.day, []).append(chunk)
        titles.setdefault(c.day, plain(lines[start]) or plain(lines[c.index]))
        notes[c.day] += 1

    for day in sorted(by_day):
        result.parts.append(Part(key=day.isoformat(), text="\n".join(by_day[day]), notes=notes[day],
                                 title=titles[day][:MAX_HEADER_CHARS]))

    days = sorted(by_day)
    today = today or date.today()
    if days and days[-1] > today:
        result.warnings.append("future_dates")
    if days and (days[-1] - days[0]).days > WIDE_SPAN_DAYS:
        result.warnings.append("wide_span")
    return result

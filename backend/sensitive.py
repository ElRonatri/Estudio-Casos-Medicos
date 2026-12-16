"""Control previo al envío: segunda capa que busca datos identificables antes de hablar con Claude.

Los casos ya vienen anonimizados por Anonimize Medical; esta revisión es una red de seguridad
rápida (expresiones regulares) sobre TODO el texto que se enviará: caso, consultas previas y
pregunta. Si encuentra algo, el envío se bloquea hasta que el usuario edite el texto o confirme
explícitamente ese texto exacto (ver :func:`confirmation_token`).

Detecta:

* **RUT/RUN chileno**: con puntos o guion y dígito verificador (módulo 11) válido. Con la
  etiqueta «RUT»/«RUN» delante se marca aunque el dígito verificador no cuadre (un RUT mal
  escrito sigue siendo un dato del paciente).
* **Teléfonos**: con prefijo +56 (o 0056) y 9 dígitos, o celulares de 9 dígitos que empiezan
  en 9 (``9 1234 5678``).
* **Correos electrónicos**.
* **Fecha de nacimiento**: una fecha precedida de una etiqueta («fecha de nacimiento», «F. nac.»,
  «FN», «nacido el», «DOB»...). Las fechas sin etiqueta son normales en un caso clínico.
* **N.º de ficha**: 4 a 10 dígitos precedidos de «ficha», «n.º de ficha», «FC», «HC», «NHC» o
  «historia clínica».

Nada de este módulo registra el texto ni los hallazgos.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from typing import Any

KINDS = ("rut", "phone", "email", "birthdate", "record")


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int
    match: str

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- RUT

def rut_check_digit(body: int | str) -> str:
    """Dígito verificador (módulo 11) de un RUT: '0'-'9' o 'K'."""
    digits = str(body)
    total = 0
    factor = 2
    for d in reversed(digits):
        total += int(d) * factor
        factor = 2 if factor == 7 else factor + 1
    rest = 11 - total % 11
    return "0" if rest == 11 else "K" if rest == 10 else str(rest)


def valid_rut(text: str) -> bool:
    """True si `text` (con o sin puntos y guion) es un RUT con dígito verificador correcto."""
    clean = re.sub(r"[.\s-]", "", text).upper()
    if not re.fullmatch(r"\d{6,8}[\dK]", clean):
        return False
    return rut_check_digit(clean[:-1].lstrip("0") or "0") == clean[-1]


# 12.345.678-5 · 12345678-5 · 1.234.567-K · 12.345.678K (con puntos el guion es opcional)
_RUT = re.compile(
    r"(?<![\w.,/-])"
    r"(?P<rut>\d{1,2}\.\d{3}\.\d{3}(?:\s?-\s?|)[\dkK]|\d{6,8}\s?-\s?[\dkK])"
    r"(?![\w-]|[.,]\d)"
)
# Con etiqueta: cualquier número con forma de RUT, aunque el dígito verificador no cuadre.
_RUT_LABELED = re.compile(
    r"\b(?:RUT|R\.U\.T\.?|RUN|R\.U\.N\.?)\s*(?:N[°ºo]\.?\s*)?[:#]?\s*"
    r"(?P<rut>\d{1,2}\.?\d{3}\.?\d{3}\s?-?\s?[\dkK])(?![\w-])",
    re.IGNORECASE,
)


def _find_ruts(text: str) -> list[Finding]:
    found: dict[tuple[int, int], Finding] = {}
    for m in _RUT.finditer(text):
        if valid_rut(m.group("rut")):
            found[m.span("rut")] = Finding("rut", m.start("rut"), m.end("rut"), m.group("rut"))
    for m in _RUT_LABELED.finditer(text):
        found[m.span("rut")] = Finding("rut", m.start("rut"), m.end("rut"), m.group("rut"))
    return list(found.values())


# --------------------------------------------------------------------------- teléfonos

_SEP = r"[\s.\-]?"
_PHONE = re.compile(
    r"(?<![\w+])"
    r"(?:"
    # +56 / 0056 + 9 dígitos (celular 9XXXXXXXX o fijo con código de área)
    r"(?P<intl>(?:\+\s?|00)56" + _SEP + r"\(?\d\)?" + _SEP + r"\d{4}" + _SEP + r"\d{4}"
    r"|(?:\+\s?|00)56" + _SEP + r"\(?\d{2}\)?" + _SEP + r"\d{3}" + _SEP + r"\d{4})"
    # 56 9XXXX XXXX sin "+" (11 dígitos seguidos o con separadores)
    r"|(?P<bare>56" + _SEP + r"9" + _SEP + r"\d{4}" + _SEP + r"\d{4})"
    # celular nacional: 9 XXXX XXXX
    r"|(?P<mobile>9" + _SEP + r"\d{4}" + _SEP + r"\d{4})"
    r")"
    r"(?![\w]|[.,]\d|-\d)"
)


def _find_phones(text: str) -> list[Finding]:
    out = []
    for m in _PHONE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        local = digits[-9:]
        if len(local) != 9:
            continue
        if m.group("mobile") is not None and len(digits) != 9:
            continue
        out.append(Finding("phone", m.start(), m.end(), m.group(0)))
    return out


# --------------------------------------------------------------------------- correo

_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}(?![\w-])")


# --------------------------------------------------------------------------- fecha de nacimiento

_MONTHS = (r"(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre"
           r"|ene|feb|mar|abr|may|jun|jul|ago|sept?|oct|nov|dic)\.?")
_DATE = (r"(?:\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4}"
         r"|\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2}"
         r"|\d{1,2}\s+(?:de\s+)?" + _MONTHS + r"\s+(?:de(?:l)?\s+)?\d{4})")
_BIRTH_LABEL = (r"\b(?:fecha\s+de\s+nacimiento|f(?:echa|ec)?\.?\s*(?:de\s+)?nac(?:imiento|\.)?|f\.\s?n\.?|\bfn\b"
                r"|nacid[oa]\s+(?:el|en\s+fecha)|naci[oó]\s+el|\bdob\b|date\s+of\s+birth)")
_BIRTHDATE = re.compile(_BIRTH_LABEL + r"\s*[:\-]?\s*(?P<date>" + _DATE + r")", re.IGNORECASE)


def _find_birthdates(text: str) -> list[Finding]:
    return [Finding("birthdate", m.start("date"), m.end("date"), m.group("date")) for m in _BIRTHDATE.finditer(text)]


# --------------------------------------------------------------------------- n.º de ficha

_RECORD = re.compile(
    r"(?:\b(?:n[°ºo]\.?\s*(?:de\s+)?)?(?:ficha(?:\s+cl[ií]nica)?|historia\s+cl[ií]nica)"
    r"|\b(?:n[°ºo]\.?\s*)?(?:FC|HC|NHC)\b)"
    r"\s*(?:n[°ºo]\.?|n[uú]m(?:ero)?\.?|#)?\s*[:\-]?\s*"
    r"(?P<num>\d(?:[\d.\-]{2,12})\d)(?![\w])",
    re.IGNORECASE,
)


def _find_records(text: str) -> list[Finding]:
    out = []
    for m in _RECORD.finditer(text):
        num = m.group("num")
        digits = re.sub(r"\D", "", num)
        if 4 <= len(digits) <= 10:
            out.append(Finding("record", m.start("num"), m.end("num"), num))
    return out


# --------------------------------------------------------------------------- API

def scan(text: str) -> list[Finding]:
    """Hallazgos ordenados por posición, sin solapamientos (gana el que empieza antes y es más largo)."""
    if not text:
        return []
    candidates = (_find_ruts(text) + _find_phones(text)
                  + [Finding("email", m.start(), m.end(), m.group(0)) for m in _EMAIL.finditer(text)]
                  + _find_birthdates(text) + _find_records(text))
    candidates.sort(key=lambda f: (f.start, -(f.end - f.start), KINDS.index(f.kind)))
    result: list[Finding] = []
    for f in candidates:
        if result and f.start < result[-1].end:
            continue
        result.append(f)
    return result


def confirmation_token(text: str) -> str:
    """Huella del texto exacto que el usuario confirmó enviar pese a los hallazgos."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

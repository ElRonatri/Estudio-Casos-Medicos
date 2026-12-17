"""Detector de datos sensibles (segunda capa antes de enviar a Claude)."""
from __future__ import annotations

import pytest

from sensitive import confirmation_token, rut_check_digit, scan, valid_rut


def kinds(text: str) -> list[tuple[str, str]]:
    return [(f.kind, f.match) for f in scan(text)]


# --------------------------------------------------------------------------- RUT

@pytest.mark.parametrize("body,dv", [(12345678, "5"), (11111111, "1"), (7654321, "6"), (10000013, "K"), (5126663, "3")])
def test_rut_check_digit(body: int, dv: str) -> None:
    assert rut_check_digit(body) == dv


@pytest.mark.parametrize("rut,ok", [
    ("12.345.678-5", True), ("12345678-5", True), ("12.345.678-4", False), ("1.000.001-3", False),
    ("10.000.013-K", True), ("10000013-k", True), ("7.654.321-6", True), ("12345", False), ("abc", False),
])
def test_valid_rut(rut: str, ok: bool) -> None:
    assert valid_rut(rut) is ok


@pytest.mark.parametrize("text,match", [
    ("Paciente 12.345.678-5 consulta", "12.345.678-5"),
    ("rut 12345678-5.", "12345678-5"),
    ("ID: 10.000.013-K", "10.000.013-K"),
    ("(7.654.321-6)", "7.654.321-6"),
    ("12.345.678 - 5", "12.345.678 - 5"),
])
def test_rut_valid_detected(text: str, match: str) -> None:
    assert kinds(text) == [("rut", match)]


@pytest.mark.parametrize("text", [
    "Paciente 12.345.678-4 consulta",  # dígito verificador inválido, sin etiqueta
    "Plaquetas 245.000/mm3, leucocitos 12.300",
    "Hb 12.3 g/dL, PCR 45-50 mg/L",
    "versión 1.234.567-8 del protocolo",  # DV inválido
])
def test_rut_invalid_or_not_rut_ignored(text: str) -> None:
    assert [k for k, _ in kinds(text) if k == "rut"] == []


def test_rut_with_label_flagged_even_if_dv_invalid() -> None:
    assert kinds("RUT: 12.345.678-4") == [("rut", "12.345.678-4")]
    assert kinds("RUN N° 12345678-4") == [("rut", "12345678-4")]


# --------------------------------------------------------------------------- teléfonos

@pytest.mark.parametrize("text,match", [
    ("Contacto +56 9 8765 4321 (madre)", "+56 9 8765 4321"),
    ("tel +56987654321", "+56987654321"),
    ("fono 0056 9 8765 4321", "0056 9 8765 4321"),
    ("fijo +56 2 2345 6789", "+56 2 2345 6789"),
    ("fijo +56 (41) 234 5678", "+56 (41) 234 5678"),
    ("cel 9 8765 4321", "9 8765 4321"),
    ("cel 987654321.", "987654321"),
    ("cel 9-8765-4321", "9-8765-4321"),
    ("56987654321", "56987654321"),
])
def test_phone_detected(text: str, match: str) -> None:
    assert kinds(text) == [("phone", match)]


@pytest.mark.parametrize("text", [
    "FC 98 lpm, PA 120/80, SatO2 96%",
    "Leucocitos 9.800, plaquetas 350.000",
    "Peso 9 kg, talla 75 cm",
    "código 12345678",
    "98765432",  # 8 dígitos
    "+56 9 8765 432",  # incompleto
    "9876543210",  # 10 dígitos
])
def test_phone_negatives(text: str) -> None:
    assert [k for k, _ in kinds(text) if k == "phone"] == []


# --------------------------------------------------------------------------- correo

def test_email() -> None:
    assert kinds("escribir a juan.perez+t@correo.cl hoy") == [("email", "juan.perez+t@correo.cl")]
    assert kinds("dosis 5 mg@kg") == []


# --------------------------------------------------------------------------- fecha de nacimiento

@pytest.mark.parametrize("text,match", [
    ("Fecha de nacimiento: 03/04/1985", "03/04/1985"),
    ("F. nac. 3-4-85", "3-4-85"),
    ("FN: 1985-04-03", "1985-04-03"),
    ("nacida el 3 de abril de 1985", "3 de abril de 1985"),
    ("DOB 03.04.1985", "03.04.1985"),
    ("fec. nac 3 abr 1985", "3 abr 1985"),
])
def test_birthdate_labeled(text: str, match: str) -> None:
    assert kinds(text) == [("birthdate", match)]


@pytest.mark.parametrize("text", [
    "Ingresa el 03/04/2026 por dolor abdominal",
    "Última regla: 01/12/2026",
    "Control el 15 de enero de 2027",
])
def test_unlabeled_dates_ignored(text: str) -> None:
    assert kinds(text) == []


# --------------------------------------------------------------------------- n.º de ficha

@pytest.mark.parametrize("text,match", [
    ("Ficha: 1234567", "1234567"),
    ("N° ficha 00123456", "00123456"),
    ("nº de ficha clínica: 123.456", "123.456"),
    ("HC 987654", "987654"),
    ("NHC: 4455667", "4455667"),
    ("historia clínica #20231234", "20231234"),
])
def test_record_detected(text: str, match: str) -> None:
    assert kinds(text) == [("record", match)]


@pytest.mark.parametrize("text", [
    "FC 120 lpm",  # FC = frecuencia cardiaca
    "FC: 88",
    "se revisa la ficha del paciente",
    "Ficha 123",  # menos de 4 dígitos
    "HC 12345678901",  # más de 10 dígitos
])
def test_record_negatives(text: str) -> None:
    assert kinds(text) == []


# --------------------------------------------------------------------------- texto completo

CLEAN_CASE = """# Caso: dolor abdominal

Mujer de 34 años, G2P1, FUR 01/11/2026. Consulta por dolor en FID de 12 h de evolución.
Signos vitales: PA 118/76, FC 96 lpm, T° 38,1 °C, SatO2 98%.
Exámenes: leucocitos 14.500/mm3, PCR 87 mg/L, β-hCG negativa.
Se indica ecografía; se plantea apendicitis aguda vs. patología anexial.
"""


def test_clean_anonymized_case_has_no_findings() -> None:
    assert scan(CLEAN_CASE) == []


def test_multiple_findings_sorted_with_positions() -> None:
    text = "RUT 12.345.678-5, fono +56 9 8765 4321, mail a@b.cl, FN 01/02/1990, ficha 445566"
    found = scan(text)
    assert [f.kind for f in found] == ["rut", "phone", "email", "birthdate", "record"]
    for f in found:
        assert text[f.start:f.end] == f.match
    assert found[0].to_json() == {"kind": "rut", "start": 4, "end": 16, "match": "12.345.678-5"}


def test_empty() -> None:
    assert scan("") == []


def test_confirmation_token_is_exact() -> None:
    assert confirmation_token("a") == confirmation_token("a")
    assert confirmation_token("a") != confirmation_token("a ")

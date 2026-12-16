"""Los textos de la interfaz existen en todos los idiomas, con los mismos marcadores."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

LOCALES = Path(__file__).resolve().parent.parent / "frontend" / "src" / "locales"


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, dict) and "other" not in value:
            out.update(_flatten(value, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = value
    return out


def test_locales_have_same_keys_and_placeholders() -> None:
    es = _flatten(json.loads((LOCALES / "es.json").read_text(encoding="utf-8")))
    en = _flatten(json.loads((LOCALES / "en.json").read_text(encoding="utf-8")))
    assert es.keys() == en.keys()
    for key in es:
        assert set(re.findall(r"\{\d+\}", json.dumps(es[key]))) == set(re.findall(r"\{\d+\}", json.dumps(en[key]))), key

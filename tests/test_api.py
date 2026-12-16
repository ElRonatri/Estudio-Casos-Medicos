from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from api import Api
from appdata import PrefStore


@pytest.fixture
def api(root: Path, tmp_path: Path) -> Api:
    prefs = PrefStore(tmp_path / "prefs.json")
    prefs.set("turnosRoot", str(root))
    return Api(prefs)


def test_app_info(api: Api, root: Path) -> None:
    info = api.get_app_info()
    assert info["ok"] and info["root"] == str(root) and info["root_exists"]


def test_list_days(api: Api) -> None:
    res = api.list_days()
    assert res["ok"] and [d["day"] for d in res["days"]] == ["2026-12-16", "2026-12-15"]
    assert res["days"][1] == {"day": "2026-12-15", "cases": 2, "consultas": 0, "has_analysis": True}


def test_list_cases_and_read(api: Api) -> None:
    res = api.list_cases("2026-12-15")
    assert res["ok"] and res["has_analysis"] and len(res["cases"]) == 2
    case = api.read_case("2026-12-15", "caso_a.md")
    assert case["ok"] and case["text"].startswith("# Caso 1") and case["consultas"] == []


def test_errors_are_codes_without_content(api: Api) -> None:
    assert api.read_case("2026-12-15", "../../secreto.md") == {"ok": False, "error": "invalid_case"}
    assert api.list_cases("2026-13-01") == {"ok": False, "error": "invalid_day"}


def test_prefs_roundtrip(api: Api) -> None:
    assert api.set_pref("theme", "dark") == {"ok": True}
    assert api.set_pref("caso", "texto") == {"ok": False, "error": "invalid_pref"}
    assert api.get_prefs()["prefs"]["theme"] == "dark"


def test_reset_and_create_root(api: Api, tmp_path: Path) -> None:
    new_root = tmp_path / "otra" / "Turnos"
    api._prefs.set("turnosRoot", str(new_root))
    assert api.list_days() == {"ok": True, "root": str(new_root), "root_exists": False, "days": []}
    assert api.create_root_folder() == {"ok": True}
    assert new_root.is_dir()
    assert api.reset_root_folder()["ok"]
    assert api._prefs.load()["turnosRoot"] == ""


class FakeWindow:
    def __init__(self, result: Any) -> None:
        self.result = result

    def create_file_dialog(self, *_: Any, **__: Any) -> Any:
        return self.result


def test_choose_root_folder(api: Api, tmp_path: Path) -> None:
    assert api.choose_root_folder() == {"ok": False, "error": "no_window"}
    api._set_window(FakeWindow(None))
    assert api.choose_root_folder() == {"ok": False, "cancelled": True}
    api._set_window(FakeWindow((str(tmp_path),)))
    assert api.choose_root_folder() == {"ok": True, "root": str(tmp_path)}
    assert api.get_app_info()["root"] == str(tmp_path)


def test_open_folder_rejects_bad_day(api: Api) -> None:
    assert api.open_folder("..") == {"ok": False, "error": "invalid_day"}
    assert api.open_folder("2026-01-01") == {"ok": False, "error": "day_not_found"}

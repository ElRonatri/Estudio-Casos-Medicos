from __future__ import annotations

import json
from pathlib import Path

import pytest

import appdata
from appdata import PrefStore, sanitize_pref


@pytest.mark.parametrize("key,value,expected", [
    ("theme", "dark", "dark"), ("theme", "rosa", None),
    ("uiLanguage", "es", "es"), ("uiLanguage", "fr", None),
    ("turnosRoot", "", ""), ("turnosRoot", "C:\\Users\\yo\\Documents\\Turnos", "C:\\Users\\yo\\Documents\\Turnos"),
    ("turnosRoot", "/home/yo/Turnos", "/home/yo/Turnos"), ("turnosRoot", "relativa/Turnos", None),
    ("turnosRoot", "C:\\a\nb", None), ("turnosRoot", "C:\\" + "x" * 2000, None), ("turnosRoot", 3, None),
    ("model", "claude-opus-5-5", "claude-opus-5-5"), ("model", "", ""), ("model", "un modelo con espacios", None),
    ("notas", "Paciente Juan Pérez", None), ("consulta", {"pregunta": "x"}, None),
])
def test_sanitize_pref(key: str, value: object, expected: object) -> None:
    assert sanitize_pref(key, value) == expected


def test_prefstore_rejects_unknown_and_cleans_file(tmp_path: Path) -> None:
    store = PrefStore(tmp_path / "prefs.json")
    assert store.set("theme", "dark")
    assert not store.set("caso", "texto clínico")
    # Un prefs.json manipulado a mano: lo no permitido se descarta al leer.
    data = json.loads(store.path.read_text(encoding="utf-8"))
    data["caso"] = "texto clínico"
    store.path.write_text(json.dumps(data), encoding="utf-8")
    assert store.load() == {"theme": "dark"}


def test_prefstore_corrupt_file(tmp_path: Path) -> None:
    path = tmp_path / "prefs.json"
    path.write_text("{no es json", encoding="utf-8")
    assert PrefStore(path).load() == {}


def test_paths_use_override(isolated_appdata: Path) -> None:
    assert appdata.prefs_path() == isolated_appdata / "prefs.json"
    assert appdata.webview_profile_dir() == isolated_appdata / "WebView2"


def test_cleanup_webview_profile(tmp_path: Path) -> None:
    profile = tmp_path / "WebView2" / "EBWebView" / "Default"
    profile.mkdir(parents=True)
    (profile / "Cache").write_text("x", encoding="utf-8")
    assert appdata.cleanup_webview_profile(tmp_path / "WebView2")
    assert not (tmp_path / "WebView2").exists()


def test_configure_webview2_environment() -> None:
    env: dict[str, str] = {}
    appdata.configure_webview2_environment(env)
    assert "--disable-crash-reporter" in env[appdata.WEBVIEW2_ARGS_ENV]


def test_harden_edgechromium_appends_args() -> None:
    class Props:
        AdditionalBrowserArguments = "--foo"

    class WebView:
        CreationProperties = Props()

    class EdgeChrome:
        def __init__(self) -> None:
            self.webview = WebView()
            self.form = object()

    class Module:
        pass

    Module.EdgeChrome = EdgeChrome  # type: ignore[attr-defined]
    assert appdata.harden_edgechromium(Module)
    instance = EdgeChrome()
    args = instance.webview.CreationProperties.AdditionalBrowserArguments.split()
    assert args[0] == "--foo" and "--disable-breakpad" in args

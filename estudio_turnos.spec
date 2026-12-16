# -*- mode: python ; coding: utf-8 -*-
# Especificación de PyInstaller (onedir) para el ejecutable de Windows.
#   Uso:  pyinstaller --noconfirm --clean estudio_turnos.spec
#   Requiere haber compilado antes la interfaz: cd frontend && npm run build
#
# El CLI de Claude Code que trae el wheel de claude-agent-sdk (claude_agent_sdk/_bundled, ~300 MB)
# NO se empaqueta: la aplicación usa el claude.exe instalado en el equipo, que es el que tiene la
# sesión iniciada (ver backend/claude_client.py y README.md).

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH)
DIST_UI = ROOT / "frontend" / "dist"
if not (DIST_UI / "index.html").exists():
    raise SystemExit("Falta frontend/dist. Ejecuta: cd frontend && npm install && npm run build")

# ------------------------------------------------------------------ versión
# Fuente única: backend/version.py (__version__). Se lee sin importar el módulo.
_text = (ROOT / "backend" / "version.py").read_text(encoding="utf-8")
APP_VERSION = re.search(r'^__version__ = "([^"]+)"', _text, re.M).group(1)
_nums = [int(x) for x in re.findall(r"\d+", APP_VERSION)[:4]]
_nums += [0] * (4 - len(_nums))
VERSION_FILE = Path(workpath) / "version_info.txt"
VERSION_FILE.parent.mkdir(parents=True, exist_ok=True)
VERSION_FILE.write_text(f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={tuple(_nums)}, prodvers={tuple(_nums)}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040A04B0', [
      StringStruct('CompanyName', 'Estudio Turnos'),
      StringStruct('FileDescription', 'Estudio Turnos - consulta y análisis de casos clínicos con Claude'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('InternalName', 'EstudioTurnos'),
      StringStruct('LegalCopyright', 'Uso personal'),
      StringStruct('OriginalFilename', 'EstudioTurnos.exe'),
      StringStruct('ProductName', 'Estudio Turnos'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x040A, 1200])])
  ]
)
""", encoding="utf-8")
print(f"Estudio Turnos {APP_VERSION}")

datas = [(str(DIST_UI), "web")]
datas += collect_data_files("webview")
datas += collect_data_files("docx")  # plantillas de python-docx (default.docx, estilos)
# Datos del SDK sin el CLI incluido (_bundled) y metadatos que lee en tiempo de ejecución.
datas += collect_data_files("claude_agent_sdk", excludes=["_bundled", "_bundled/**"])
datas += copy_metadata("claude-agent-sdk")

hiddenimports = ["docx"] + collect_submodules("claude_agent_sdk", filter=lambda name: "_bundled" not in name)

excludes = ["tkinter", "matplotlib", "pytest", "PIL", "numpy"]

a = Analysis(
    [str(ROOT / "backend" / "main.py")],
    pathex=[str(ROOT / "backend")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

# Garantía: nada de claude_agent_sdk/_bundled termina en el paquete.
a.datas = [d for d in a.datas if "_bundled" not in d[0].replace("\\", "/")]
a.binaries = [b for b in a.binaries if "_bundled" not in b[0].replace("\\", "/")]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="EstudioTurnos",
    icon=str(ROOT / "assets" / "icon.ico"),
    version=str(VERSION_FILE),
    console=False,
    upx=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name="EstudioTurnos", upx=False)

# .NET Framework (WebView2 vía pythonnet) se niega a cargar DLL con la marca "descargado de
# internet" que deja extraer un ZIP con el Explorador. Con loadFromRemoteSources carga igual las
# DLL propias del programa (ver backend/winstart.py; además se desbloquean al iniciar).
(Path(DISTPATH) / "EstudioTurnos" / "EstudioTurnos.exe.config").write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n'
    "<configuration>\n"
    "  <runtime>\n"
    '    <loadFromRemoteSources enabled="true"/>\n'
    "  </runtime>\n"
    "</configuration>\n",
    encoding="utf-8",
)

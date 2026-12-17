# Estudio Turnos

Aplicación de escritorio para Windows, de uso personal, para **consultar con Claude los casos
clínicos del turno** y, al final de la jornada, **analizarlos y decidir qué estudiar**. También
sirve para los **pacientes hospitalizados en sala**, que se siguen durante varios días: la historia
completa se separa por día y se analiza la evolución del caso.

Los casos llegan ya anonimizados desde
[Anonimize Medical](https://github.com/ElRonatri/anonimize-medical.info), exportados como `.md`.
Estudio Turnos los lee desde una carpeta por día (turnos) o por caso (sala), permite preguntar
sobre cada caso y genera un análisis docente que se puede exportar a Markdown o Word.

> **Material docente.** Las respuestas y el análisis apoyan el estudio y el razonamiento del
> médico; no reemplazan el juicio clínico ni son indicaciones para los pacientes. Verifica las
> referencias y su vigencia.

## Cómo se usa

1. Durante el turno, anonimiza cada caso con Anonimize Medical y expórtalo como `.md` a la
   carpeta del día: `Documentos\Turnos\AAAA-MM-DD\`.
2. En **Turnos** aparecen los días, con su número de casos, de consultas y si ya tienen análisis.
   La lista se actualiza sola.
3. Abre un día y luego un **caso**: el caso se ve formateado a la izquierda y a la derecha puedes
   preguntarle a Claude (diferenciales, exámenes, manejo, dosis…). La respuesta llega en
   tiempo real y se guarda en `consultas.jsonl`. Ctrl+Enter envía.
4. Al terminar el día, en la vista del día pulsa **Analizar jornada**. Claude recibe todos los
   casos con tus consultas y devuelve:
   - resumen del turno;
   - por caso: puntos clave, lo que estuvo bien, brechas o dudas y diagnósticos diferenciales;
   - temas a estudiar priorizados (alta / media / baja) con el porqué;
   - esquemas breves de estudio por tema;
   - 5 a 10 preguntas de repaso con respuesta;
   - referencias sugeridas (guías MINSAL/GES, textos estándar), a verificar.

   El resultado se guarda en `analisis.md` y se puede **exportar a .md o .docx**.

### Sala (hospitalizados)

El sistema de salud (SISMAULE) descarga un solo PDF con toda la hospitalización, desde el ingreso
hasta la última evolución. Estudio Turnos lo separa en un archivo por día:

1. Pasa el PDF por Anonimize Medical y exporta el `.md`. **No anonimices las fechas de atención**
   (opción «anonimizar todas las fechas»): son las que permiten separar los días. Las fechas de
   nacimiento sí deben quedar anonimizadas.
2. En la pestaña **Sala**, pulsa **Importar historia** y elige el `.md` (también acepta `.txt`).
   La aplicación propone un **encabezado** (datos del ingreso) y una parte por fecha de nota.
3. Revisa la propuesta antes de guardar:
   - **Cortar aquí**: si dos notas quedaron juntas, corta en la línea donde empieza la segunda.
   - **Unir con la anterior**: si una nota quedó partida.
   - **Fecha**: corrígela; si coincide con la de otra parte, ambas se juntan.
   - Se marcan las partes con posibles datos identificables y los avisos (sin fechas, fechas
     futuras, más de 6 meses). Si no hay fechas, puedes importarla como un solo día.
4. Pon un **nombre al caso** sin datos identificables (por ejemplo `cama12_neumonia`) y guarda.
5. Al día siguiente, descarga de nuevo el PDF completo e impórtalo sobre el **caso existente**
   (botón **Importar actualización**): cada día aparece como *Nuevo*, *Sin cambios* o *Cambió*,
   y sólo se reemplaza lo que marques. Los días que ya tenías se conservan.
6. En el caso verás la **evolución** día a día. Puedes editar un día, **consultar a Claude**
   (recibe el encabezado, los días y tus últimas 10 consultas) y pedir el **Análisis del caso**:
   resumen, línea de tiempo, decisiones clave, respuesta al tratamiento, qué vigilar y anticipar,
   brechas, diferenciales, temas a estudiar, esquemas, preguntas de repaso y referencias. Se
   guarda en `analisis.md` y se exporta a .md o .docx.
7. **Dar de alta** pasa el caso al grupo «De alta» con su fecha; **Reabrir** lo devuelve a curso.

Si la historia supera el límite de lo que se envía en una consulta, se mandan el primer día y los
más recientes, y la aplicación avisa qué días se omitieron. El control de datos sensibles revisa
el encabezado, cada día y la pregunta, y resalta el hallazgo en el día donde está.

### Carpeta de datos

```
Documentos\Turnos\               (configurable: botón «Cambiar carpeta…»)
  2026-12-16\
    caso_01_dolor_toracico.md    casos anonimizados (los exporta Anonimize Medical)
    caso_02_fiebre_lactante.md
    consultas.jsonl              una línea por pregunta: {"hora", "archivo", "pregunta", "respuesta"}
    analisis.md                  análisis de la jornada
  Sala\
    cama12_neumonia\              un caso de sala (nombre elegido al importar)
      encabezado.md               datos del ingreso
      2026-12-14.md               una nota (o varias) por día
      2026-12-15.md
      consultas.jsonl             {"hora", "pregunta", "respuesta"}
      analisis.md                 análisis del caso
      caso.json                   {"estado": "en_curso" | "alta", "alta": "AAAA-MM-DD"}
```

Los nombres de las subcarpetas de turnos deben ser fechas `AAAA-MM-DD`; los casos, archivos
`.md` (`analisis.md` no cuenta como caso). El archivo de la historia que importas sólo se lee:
se guardan las partes que confirmes, dentro de `Sala\`.

## Privacidad y seguridad

**Ningún contenido clínico se guarda fuera de la carpeta de turnos.**

- **Control previo al envío (segunda capa).** Antes de cada envío se revisa *todo* el texto que
  saldría (caso, consultas previas, pregunta y nombre del archivo; en sala, encabezado y cada
  día) en busca de: RUT/RUN chileno
  con dígito verificador válido (o con la etiqueta «RUT»/«RUN»), teléfonos (+56 y 9 dígitos, o
  celulares 9 XXXX XXXX), correos, fechas de nacimiento con etiqueta y n.º de ficha con etiqueta
  (`ficha`, `HC`, `NHC`…). Si encuentra algo, **el envío se bloquea**, el hallazgo se resalta y
  puedes editar la pregunta o el caso, o confirmar explícitamente. La confirmación vale sólo para
  ese texto exacto (huella SHA-256) y la aplica el backend, no la interfaz.
- **Claude sin herramientas.** La conexión usa `claude-agent-sdk` con `tools=[]`, sin servidores
  MCP, sin tu configuración de Claude Code (`setting_sources=[]`: no carga CLAUDE.md, hooks,
  skills ni plugins), sin comandos, un solo turno, permisos en `dontAsk` y una carpeta de trabajo
  temporal vacía. Claude sólo recibe el texto que se le envía: no puede leer tu disco ni ejecutar
  nada.
- **Sin historial de Claude Code.** Se usa `--no-session-persistence`: sin esa opción el CLI
  guardaría cada conversación en `%USERPROFILE%\.claude\projects`. Una prueba con el CLI real
  contra una API simulada comprueba que el contenido no queda en el disco (tests y autoprueba del
  `.exe` en el CI). También se desactiva el tráfico accesorio del CLI
  (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`) y la petición extra que titula la sesión.
- **Red.** La aplicación sólo se conecta a internet a través de Claude Code para hablar con
  Claude. El Markdown se muestra sin HTML ni imágenes remotas, y los enlaces se abren en tu
  navegador (sólo `http`/`https`).
- **Ventana efímera.** WebView2 corre en modo privado con un perfil propio que se borra al
  cerrar (y al iniciar, si quedó de un cierre abrupto), sin informes de fallos de Chromium.
  Los informes de error de Windows excluyen la memoria de trabajo. Las DevTools sólo existen al
  ejecutar desde el código (`run-dev.bat`).
- **Lo que queda fuera de la carpeta de turnos:** `%APPDATA%\EstudioTurnos\prefs.json` con
  idioma, tema, carpeta raíz, modelo y modo de autenticación — validado contra una lista cerrada
  de claves; cualquier otra cosa se descarta. Ninguna clave API se guarda.
- **Logs sin contenido clínico.** De los errores sólo se registra el tipo y la pila de llamadas.
- **Exportar** es una acción explícita: el diálogo propone la carpeta del día, pero puedes
  guardar la copia donde quieras.

## Requisitos

- Windows 10/11 con **Microsoft Edge WebView2 Runtime** (viene con Windows 11).
- **Claude Code** nativo (`claude.exe`) con la sesión iniciada:
  ```powershell
  irm https://claude.ai/install.ps1 | iex
  claude          # inicia sesión con tu cuenta (o /login)
  ```
  La instalación con npm (`claude.cmd`) **no sirve**: el SDK sólo ejecuta el `claude.exe` nativo.
- Alternativa a la sesión: define la variable de entorno `ANTHROPIC_API_KEY` y elige
  «Clave API» en ⚙ **Conexión con Claude**. Con «Mi sesión de Claude Code», una
  `ANTHROPIC_API_KEY` definida en el sistema se ignora.

En ⚙ también puedes elegir el **modelo** (vacío = el de tu sesión) y **verificar la conexión**
(`claude auth status`, no envía contenido). Si falta el CLI o la sesión, la aplicación muestra
los pasos para resolverlo.

## Instalación

Descarga `EstudioTurnos-X.Y.Z-windows.zip` de *Releases* (o del artefacto del CI), verifica la
suma SHA-256 con `SHA256SUMS.txt`, extrae la carpeta y abre `EstudioTurnos.exe`.

Si Windows bloqueó los archivos del ZIP, la aplicación los desbloquea al iniciar; si aun así no
abre, ejecuta en PowerShell, dentro de la carpeta: `Get-ChildItem -Recurse | Unblock-File`.

## Desarrollo

Requisitos: Python 3.10+ y Node.js 22.

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
cd frontend && npm install && cd ..
run-dev.bat            :: Vite con recarga en caliente + ventana con DevTools
run.bat                :: interfaz compilada, como el .exe
```

Calidad (lo mismo que corre el CI):

```bash
ruff check backend tests
mypy                                 # modo estricto
pytest --cov                         # sin red; umbral de cobertura en pyproject.toml
cd frontend && npm run test:unit && npm run build && npm run test:e2e    # interfaz con backend simulado (Playwright)
```

Las pruebas no usan la red: el SDK se reemplaza por un simulador con objetos reales de
`claude_agent_sdk`, y la prueba de integración (`tests/test_cli_integration.py`) ejecuta el CLI
real contra una API simulada en `127.0.0.1`.

### Generar el ejecutable

```bat
build.bat
```

Compila la interfaz, genera `dist\EstudioTurnos\EstudioTurnos.exe` (PyInstaller, *onedir*) y
ejecuta su autoprueba (`EstudioTurnos.exe --self-test`). El CLI de ~300 MB que trae el wheel del
SDK **no** se empaqueta: se usa el `claude.exe` instalado.

El CI (`.github/workflows/ci.yml`) además compila en Windows, ejecuta la autoprueba con una
consulta real de `claude.exe` contra la API simulada, prueba el ZIP descargado de internet
(marca *Mark of the Web*) y publica el ZIP con su SHA-256 como artefacto.

**Releases** (`release.yml`): para publicar una versión basta con subir `__version__` en
`backend/version.py` (y `version` en `frontend/package.json`) y fusionar el cambio en `main`. Si
el tag `vX.Y.Z` todavía no existe, el workflow compila, crea el tag sobre ese commit y publica el
release con el ZIP y `SHA256SUMS.txt`. Si ya existe, no hace nada. También sigue funcionando
empujar el tag con git o publicar desde la web un release con ese tag.

## Estructura

```
backend/
  main.py            arranque PyWebView, autoprueba (--self-test [--probe-cli RUTA])
  api.py             API expuesta a la interfaz (window.pywebview.api)
  turnos.py          carpeta de turnos: rutas validadas, consultas.jsonl, analisis.md
  sala.py            casos de sala: días, encabezado, importación, alta, consultas y análisis
  splitter.py        separa la historia completa en encabezado y una parte por día
  sensitive.py       control previo: RUT (DV), teléfonos, correos, fecha de nacimiento, ficha
  prompts.py         prompts de sistema (consulta y análisis, turnos y sala) y armado de los mensajes
  claude_client.py   claude-agent-sdk sin herramientas, streaming, errores, autenticación
  streams.py         respuestas en curso (hilos) que la interfaz sondea
  export.py          análisis a .md y .docx (python-docx)
  cli_probe.py       sonda del CLI real contra una API simulada (autoprueba y tests)
  appdata.py         prefs validadas y perfil efímero de WebView2
  privacy.py         logging sin contenido clínico, volcados sin heap
  winstart.py        DLL bloqueadas por «descargado de internet» y errores de arranque
frontend/            React + Vite + Tailwind, i18n es/en, pruebas e2e en frontend/e2e
tests/               pytest
estudio_turnos.spec  PyInstaller
```

La base (arranque PyWebView, perfil efímero, prefs validadas, puente `api.js`, i18n, build y
CI) viene de Anonimize Medical, sin su anonimizador ni el bloqueo de red.

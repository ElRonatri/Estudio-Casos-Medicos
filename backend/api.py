"""API expuesta a la interfaz React a través de `window.pywebview.api`.

Cada método devuelve un diccionario JSON con ``ok`` y, si falla, un ``error`` con un código estable
que la interfaz traduce. Los errores nunca llevan contenido clínico ni nombres de casos.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import claude_client
import export
import prompts
from appdata import PrefStore
from claude_client import ClaudeError, ClaudeSettings
from privacy import log_exception
from sala import SalaRepo
from sensitive import confirmation_token, scan
from splitter import HEADER_KEY, MAX_SOURCE_CHARS, split_history
from streams import StreamRegistry
from turnos import TurnosError, TurnosRepo, default_root, documents_dir
from version import __version__

JSONDict = dict[str, Any]

log = logging.getLogger(__name__)


MAX_QUESTION_CHARS = 20_000
MAX_HISTORY_FILE_BYTES = 8 * 1024 * 1024
HISTORY_FILE_TYPES = ("Markdown (*.md)", "Texto (*.txt)")
CONTEXT_CHARS = 40  # texto alrededor de cada hallazgo que se muestra en el aviso


def _error(code: str) -> JSONDict:
    return {"ok": False, "error": code}


def _findings(segment: str, text: str, index: int | None = None) -> list[JSONDict]:
    """Hallazgos de un fragmento del envío, con su contexto para mostrarlos resaltados."""
    out = []
    for f in scan(text):
        item = {**f.to_json(), "segment": segment,
                "before": text[max(0, f.start - CONTEXT_CHARS):f.start],
                "after": text[f.end:f.end + CONTEXT_CHARS]}
        if index is not None:
            item["index"] = index
        out.append(item)
    return out


def _stream_error_code(exc: BaseException) -> str | None:
    if isinstance(exc, (ClaudeError, TurnosError)):
        return exc.code
    if isinstance(exc, OSError):
        return "write_error"
    return None


def _dialog_type(name: str) -> Any:
    """Compatibilidad entre pywebview 4.x (FOLDER_DIALOG) y 5.x+ (FileDialog.FOLDER)."""
    import webview

    file_dialog = getattr(webview, "FileDialog", None)
    if file_dialog is not None:
        return getattr(file_dialog, name)
    return getattr(webview, f"{name}_DIALOG")


class Api:
    def __init__(self, prefs: PrefStore | None = None) -> None:
        self._prefs = prefs or PrefStore()
        self._window: Any | None = None  # webview.Window; "_" => pywebview no lo expone a JS
        self._streams = StreamRegistry()
        # Inyectable en las pruebas (SDK simulado, sin red).
        self._query_fn: Callable[..., Any] | None = None

    def _set_window(self, window: Any) -> None:
        self._window = window

    def shutdown(self) -> None:
        """Cierre ordenado: cancela las respuestas en curso (termina los procesos del CLI)."""
        self._streams.cancel_all()

    # ------------------------------------------------------------------ carpeta de turnos
    def _root(self) -> Path:
        saved = self._prefs.load().get("turnosRoot")
        return Path(saved) if saved else default_root()

    def _repo(self) -> TurnosRepo:
        return TurnosRepo(self._root())

    def _sala(self) -> SalaRepo:
        return SalaRepo(self._root())

    # ------------------------------------------------------------------ preferencias
    def get_prefs(self) -> JSONDict:
        """Preferencias guardadas (sólo claves y tipos permitidos; ver appdata.PREF_RULES)."""
        return {"ok": True, "prefs": self._prefs.load()}

    def set_pref(self, key: str, value: Any) -> JSONDict:
        try:
            saved = self._prefs.set(str(key), value)
        except OSError as exc:
            log_exception(log, "No se pudo guardar una preferencia", exc)
            return _error("write_error")
        return {"ok": saved} if saved else _error("invalid_pref")

    # ------------------------------------------------------------------ info
    def get_app_info(self) -> JSONDict:
        root = self._root()
        return {
            "ok": True,
            "version": __version__,
            "root": str(root),
            "root_exists": root.is_dir(),
            "default_root": str(default_root()),
        }

    def choose_root_folder(self) -> JSONDict:
        """Diálogo para elegir la carpeta raíz de turnos; se guarda en las preferencias."""
        if self._window is None:
            return _error("no_window")
        result = self._window.create_file_dialog(_dialog_type("FOLDER"), directory=str(self._root()))
        if not result:
            return {"ok": False, "cancelled": True}
        folder = str(result[0] if isinstance(result, (list, tuple)) else result)
        if not self._prefs.set("turnosRoot", folder):
            return _error("invalid_folder")
        return {"ok": True, "root": folder}

    def reset_root_folder(self) -> JSONDict:
        self._prefs.set("turnosRoot", "")
        return {"ok": True, "root": str(default_root())}

    def create_root_folder(self) -> JSONDict:
        try:
            self._root().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log_exception(log, "No se pudo crear la carpeta de turnos", exc)
            return _error("write_error")
        return {"ok": True}

    def open_folder(self, day: str | None = None) -> JSONDict:
        """Abre la carpeta raíz (o la de un día) en el Explorador de Windows."""
        try:
            folder = self._repo().day_dir(day) if day else self._root()
        except TurnosError as exc:
            return _error(exc.code)
        if not folder.is_dir():
            return _error("day_not_found" if day else "root_not_found")
        return self._open_in_explorer(folder)

    def _open_in_explorer(self, folder: Path) -> JSONDict:
        try:
            if sys.platform == "win32":
                os.startfile(folder)  # type: ignore[attr-defined,unused-ignore]  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", str(folder)])  # noqa: S603,S607
        except OSError as exc:
            log_exception(log, "No se pudo abrir la carpeta", exc)
            return _error("open_error")
        return {"ok": True}

    # ------------------------------------------------------------------ turnos
    def list_days(self) -> JSONDict:
        repo = self._repo()
        try:
            days = repo.list_days()
        except OSError as exc:
            log_exception(log, "No se pudo leer la carpeta de turnos", exc)
            return _error("read_error")
        return {"ok": True, "root": str(repo.root), "root_exists": repo.exists(),
                "days": [d.to_json() for d in days]}

    def list_cases(self, day: str) -> JSONDict:
        try:
            repo = self._repo()
            cases = repo.list_cases(day)
            return {"ok": True, "day": day, "cases": [c.to_json() for c in cases],
                    "has_analysis": repo.read_analysis(day) is not None}
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo leer un día", exc)
            return _error("read_error")

    def read_case(self, day: str, name: str) -> JSONDict:
        try:
            repo = self._repo()
            return {"ok": True, "day": day, "name": name, "text": repo.read_case(day, name),
                    "consultas": repo.read_consultas(day, name)}
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo leer un caso", exc)
            return _error("read_error")

    def save_case(self, day: str, name: str, text: Any) -> JSONDict:
        """Guarda el caso editado (para quitar un dato identificable antes de consultar)."""
        if not isinstance(text, str):
            return _error("invalid_text")
        try:
            self._repo().write_case(day, name, text)
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo guardar un caso", exc)
            return _error("write_error")
        return {"ok": True}

    # ------------------------------------------------------------------ Claude
    def _claude_settings(self) -> ClaudeSettings:
        prefs = self._prefs.load()
        return ClaudeSettings(model=str(prefs.get("model") or ""), auth_mode=str(prefs.get("authMode") or "session"))

    def claude_status(self) -> JSONDict:
        """CLI encontrado y sesión iniciada (no envía contenido)."""
        status = claude_client.auth_status(self._claude_settings())
        return {**status, "auth_mode": self._claude_settings().auth_mode,
                "api_key_present": bool(claude_client._ORIGINAL_API_KEY)}

    def check_text(self, text: Any) -> JSONDict:
        """Revisión en vivo de la pregunta mientras se escribe."""
        if not isinstance(text, str):
            return _error("invalid_text")
        return {"ok": True, "findings": _findings("question", text[:MAX_QUESTION_CHARS])}

    def _consulta_payload(self, day: str, name: str, question: str) -> tuple[str, list[JSONDict]]:
        """Prompt exacto que se enviaría y los hallazgos del control previo en cada parte."""
        repo = self._repo()
        case_text = repo.read_case(day, name)
        history = repo.read_consultas(day, name)
        prompt = prompts.build_consulta_prompt(name, case_text, history, question)
        found = _findings("name", name) + _findings("case", case_text)
        for i, h in enumerate(history[-prompts.MAX_HISTORY:]):
            found += _findings("history", h["pregunta"] + "\n" + h["respuesta"], i)
        found += _findings("question", question)
        return prompt, found

    def start_consulta(self, day: str, name: str, question: Any, confirm_token: str | None = None) -> JSONDict:
        """Pregunta a Claude sobre un caso. Bloquea si el control previo encuentra datos sensibles.

        Sin hallazgos, o con `confirm_token` igual a la huella del prompt exacto, inicia la respuesta
        en segundo plano y devuelve su `stream_id`. Con hallazgos devuelve ``error: "sensitive"``,
        los hallazgos y el `token` que confirmaría ESE texto (si algo cambia, hay que confirmar de nuevo).
        """
        if not isinstance(question, str) or not question.strip():
            return _error("empty_question")
        if len(question) > MAX_QUESTION_CHARS:
            return _error("question_too_long")
        try:
            prompt, found = self._consulta_payload(day, name, question)
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo preparar una consulta", exc)
            return _error("read_error")
        token = confirmation_token(prompt)
        if found and confirm_token != token:
            return {"ok": False, "error": "sensitive", "findings": found, "token": token}

        settings = self._claude_settings()
        repo = self._repo()
        query_fn = self._query_fn

        async def work(on_text: Callable[[str], None]) -> JSONDict:
            reply = await claude_client.ask(prompts.CONSULTA_SYSTEM, prompt, settings, on_text, query_fn=query_fn)
            record = repo.append_consulta(day, name, question, reply.text)
            return {"record": record, "model": reply.model}

        return {"ok": True, "stream_id": self._streams.start(work, _stream_error_code)}

    def get_stream(self, stream_id: str, offset: Any = 0) -> JSONDict:
        state = self._streams.poll(str(stream_id), int(offset) if isinstance(offset, int) else 0)
        if state is None:
            return _error("stream_not_found")
        return {"ok": True, **state}

    def cancel_stream(self, stream_id: str) -> JSONDict:
        return {"ok": self._streams.cancel(str(stream_id))}

    def open_url(self, url: Any) -> JSONDict:
        """Abre un enlace de una respuesta en el navegador del sistema (sólo http/https)."""
        if not isinstance(url, str) or not url.lower().startswith(("https://", "http://")) or len(url) > 2000:
            return _error("invalid_url")
        webbrowser.open(url)
        return {"ok": True}

    # ------------------------------------------------------------------ análisis de la jornada
    def _analisis_payload(self, day: str) -> tuple[str, list[JSONDict], int]:
        """Prompt con todos los casos y consultas del día, y los hallazgos del control previo."""
        repo = self._repo()
        cases = [(c.name, repo.read_case(day, c.name)) for c in repo.list_cases(day)]
        consultas = repo.read_consultas(day)
        prompt = prompts.build_analisis_prompt(day, cases, consultas)
        found: list[JSONDict] = []
        for name, text in cases:
            found += [{**f, "case": name} for f in _findings("name", name) + _findings("case", text)]
        for i, c in enumerate(consultas):
            if any(c["archivo"] == name for name, _ in cases):
                found += [{**f, "case": c["archivo"]}
                          for f in _findings("history", c["pregunta"] + "\n" + c["respuesta"], i)]
        return prompt, found, len(cases)

    def start_analisis(self, day: str, confirm_token: str | None = None) -> JSONDict:
        """Envía la jornada completa a Claude y guarda analisis.md al terminar.

        Mismo control previo que las consultas: con hallazgos, bloquea salvo confirmación del texto exacto.
        """
        try:
            prompt, found, count = self._analisis_payload(day)
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo preparar el análisis", exc)
            return _error("read_error")
        if count == 0:
            return _error("no_cases")
        if len(prompt) > prompts.MAX_ANALYSIS_CHARS:
            return _error("day_too_large")
        token = confirmation_token(prompt)
        if found and confirm_token != token:
            return {"ok": False, "error": "sensitive", "findings": found, "token": token}

        settings = self._claude_settings()
        repo = self._repo()
        query_fn = self._query_fn

        async def work(on_text: Callable[[str], None]) -> JSONDict:
            reply = await claude_client.ask(prompts.ANALISIS_SYSTEM, prompt, settings, on_text, query_fn=query_fn)
            generated = datetime.now().strftime("%d-%m-%Y %H:%M")
            document = prompts.analysis_document(prompts.day_label(day), reply.text, generated)
            repo.write_analysis(day, document)
            return {"analysis": document, "model": reply.model}

        return {"ok": True, "stream_id": self._streams.start(work, _stream_error_code), "cases": count}

    def get_analysis(self, day: str) -> JSONDict:
        try:
            return {"ok": True, "day": day, "text": self._repo().read_analysis(day)}
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo leer el análisis", exc)
            return _error("read_error")

    def export_analysis(self, day: str, fmt: str) -> JSONDict:
        """Guarda una copia del análisis en .md o .docx donde el usuario elija (por defecto, la carpeta del día)."""
        if fmt not in export.FORMATS:
            return _error("unsupported_format")
        if self._window is None:
            return _error("no_window")
        try:
            folder = self._repo().day_dir(day)
            text = self._repo().read_analysis(day)
        except TurnosError as exc:
            return _error(exc.code)
        if text is None:
            return _error("no_analysis")
        label, ext = export.FORMATS[fmt]
        result = self._window.create_file_dialog(
            _dialog_type("SAVE"), directory=str(folder), save_filename=f"analisis_{day}{ext}",
            file_types=(f"{label} (*{ext})",),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        target = Path(str(result[0] if isinstance(result, (list, tuple)) else result))
        if target.suffix.lower() != ext:
            target = target.with_name(target.name + ext)
        return self.export_analysis_to(day, target, fmt)

    def export_analysis_to(self, day: str, target: Path, fmt: str) -> JSONDict:
        try:
            text = self._repo().read_analysis(day)
            if text is None:
                return _error("no_analysis")
            export.write_export(target, fmt, text, title=f"Análisis del turno {day}")
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo exportar el análisis", exc)
            return _error("write_error")
        return {"ok": True, "path": str(target)}

    # ------------------------------------------------------------------ sala (hospitalizados)
    def list_sala(self) -> JSONDict:
        try:
            cases = self._sala().list_cases()
        except OSError as exc:
            log_exception(log, "No se pudo leer la carpeta de sala", exc)
            return _error("read_error")
        return {"ok": True, "root_exists": self._root().is_dir(), "cases": [c.to_json() for c in cases]}

    def preview_history(self, text: Any) -> JSONDict:
        """Propuesta de separación por día, con los posibles datos sensibles de cada parte."""
        if not isinstance(text, str):
            return _error("invalid_text")
        if len(text) > MAX_SOURCE_CHARS:
            return _error("history_too_large")
        result = split_history(text)
        parts = [{**p.to_json(), "findings": len(scan(p.text))} for p in result.parts]
        out: JSONDict = {"ok": True, "parts": parts, "warnings": result.warnings}
        if "no_dates" in result.warnings:
            out["whole"] = text.strip() + "\n"  # para importarlo como un solo día si el usuario quiere
        return out

    def choose_history_file(self) -> JSONDict:
        """Elige el .md exportado por Anonimize Medical y devuelve la propuesta de separación.

        El archivo sólo se lee: lo que se guarda son las partes que el usuario confirme, en la carpeta de sala.
        """
        if self._window is None:
            return _error("no_window")
        result = self._window.create_file_dialog(_dialog_type("OPEN"), directory=str(documents_dir()),
                                                 allow_multiple=False, file_types=HISTORY_FILE_TYPES)
        if not result:
            return {"ok": False, "cancelled": True}
        return self.read_history_file(Path(str(result[0] if isinstance(result, (list, tuple)) else result)))

    def read_history_file(self, path: Path) -> JSONDict:
        try:
            if path.stat().st_size > MAX_HISTORY_FILE_BYTES:
                return _error("history_too_large")
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            log_exception(log, "No se pudo leer la historia elegida", exc)
            return _error("read_error")
        return {**self.preview_history(text), "file_name": path.name}

    def compare_import(self, case_id: Any, parts: Any) -> JSONDict:
        """Qué partes son nuevas, iguales o distintas a lo guardado (y si el caso ya existe)."""
        try:
            sala = self._sala()
            items = sala.compare_import(case_id, parts)
            exists = sala.case_dir(case_id).is_dir()
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo comparar la importación", exc)
            return _error("read_error")
        return {"ok": True, "exists": exists, "items": items, "id_findings": _findings("name", str(case_id))}

    def apply_import(self, case_id: Any, parts: Any, replace: Any = None) -> JSONDict:
        try:
            counts = self._sala().apply_import(case_id, parts, replace if replace is not None else [])
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo guardar la importación", exc)
            return _error("write_error")
        return {"ok": True, "counts": counts}

    def read_sala_case(self, case_id: Any) -> JSONDict:
        try:
            sala = self._sala()
            return {"ok": True, "case": sala.summary(case_id).to_json(),
                    "parts": [{"key": k, "text": v} for k, v in sala.read_parts(case_id).items()],
                    "consultas": sala.read_consultas(case_id)}
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo leer un caso de sala", exc)
            return _error("read_error")

    def save_sala_part(self, case_id: Any, key: Any, text: Any) -> JSONDict:
        try:
            self._sala().write_part(case_id, key, text)
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo guardar un día de un caso de sala", exc)
            return _error("write_error")
        return {"ok": True}

    def set_sala_state(self, case_id: Any, estado: Any, alta: Any = None) -> JSONDict:
        try:
            return {"ok": True, "case": self._sala().set_state(case_id, estado, alta).to_json()}
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo guardar el estado de un caso de sala", exc)
            return _error("write_error")

    def open_sala_folder(self, case_id: Any) -> JSONDict:
        try:
            folder = self._sala().case_dir(case_id)
        except TurnosError as exc:
            return _error(exc.code)
        if not folder.is_dir():
            return _error("case_not_found")
        return self._open_in_explorer(folder)

    # ------------------------------------------------------------------ sala: consultas y análisis con Claude
    def _sala_payload(self, case_id: Any, question: str | None) -> tuple[str, list[JSONDict], list[str]]:
        """Prompt exacto (consulta si hay pregunta; análisis si no), hallazgos y días omitidos por extensión."""
        sala = self._sala()
        summary = sala.summary(case_id)
        parts = sala.read_parts(case_id)
        header = parts.pop(HEADER_KEY, None)
        days = list(parts.items())
        if not days:
            raise TurnosError("no_days")
        consultas = sala.read_consultas(case_id)
        history = consultas[-prompts.MAX_HISTORY:] if question is not None else consultas
        extra = len(question or "") + sum(len(h["pregunta"]) + len(h["respuesta"]) for h in history)
        kept, omitted = prompts.fit_days(header, days, prompts.MAX_SALA_CHARS - extra)
        cid = str(case_id)
        if question is not None:
            prompt = prompts.build_sala_consulta_prompt(cid, summary.estado, summary.alta, header, kept, omitted,
                                                        history, question)
        else:
            prompt = prompts.build_sala_analisis_prompt(cid, summary.estado, summary.alta, header, kept, omitted,
                                                        history)
        found = _findings("name", cid)
        if header is not None:
            found += [{**f, "case": HEADER_KEY} for f in _findings("case", header)]
        for key, text in kept:
            found += [{**f, "case": key} for f in _findings("case", text)]
        for i, h in enumerate(history):
            found += _findings("history", h["pregunta"] + "\n" + h["respuesta"], i)
        if question is not None:
            found += _findings("question", question)
        return prompt, found, omitted

    def start_sala_consulta(self, case_id: Any, question: Any, confirm_token: str | None = None) -> JSONDict:
        """Pregunta sobre un caso de sala, con su historia por día. Mismo control previo que las consultas."""
        if not isinstance(question, str) or not question.strip():
            return _error("empty_question")
        if len(question) > MAX_QUESTION_CHARS:
            return _error("question_too_long")
        try:
            prompt, found, omitted = self._sala_payload(case_id, question)
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo preparar una consulta de sala", exc)
            return _error("read_error")
        token = confirmation_token(prompt)
        if found and confirm_token != token:
            return {"ok": False, "error": "sensitive", "findings": found, "token": token, "omitted": omitted}

        settings = self._claude_settings()
        sala = self._sala()
        query_fn = self._query_fn

        async def work(on_text: Callable[[str], None]) -> JSONDict:
            reply = await claude_client.ask(prompts.SALA_CONSULTA_SYSTEM, prompt, settings, on_text, query_fn=query_fn)
            record = sala.append_consulta(case_id, question, reply.text)
            return {"record": record, "model": reply.model}

        return {"ok": True, "stream_id": self._streams.start(work, _stream_error_code), "omitted": omitted}

    def start_sala_analisis(self, case_id: Any, confirm_token: str | None = None) -> JSONDict:
        """Análisis docente del caso completo; se guarda en analisis.md de la carpeta del caso."""
        try:
            prompt, found, omitted = self._sala_payload(case_id, None)
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo preparar el análisis de un caso de sala", exc)
            return _error("read_error")
        if len(prompt) > prompts.MAX_ANALYSIS_CHARS:
            return _error("case_too_large_for_analysis")
        token = confirmation_token(prompt)
        if found and confirm_token != token:
            return {"ok": False, "error": "sensitive", "findings": found, "token": token, "omitted": omitted}

        settings = self._claude_settings()
        sala = self._sala()
        query_fn = self._query_fn
        note = f"Días omitidos por extensión: {', '.join(omitted)}." if omitted else ""

        async def work(on_text: Callable[[str], None]) -> JSONDict:
            reply = await claude_client.ask(prompts.SALA_ANALISIS_SYSTEM, prompt, settings, on_text,
                                            query_fn=query_fn)
            generated = datetime.now().strftime("%d-%m-%Y %H:%M")
            document = prompts.analysis_document(str(case_id), reply.text, generated, title="Análisis del caso",
                                                 note=note)
            sala.write_analysis(case_id, document)
            return {"analysis": document, "model": reply.model}

        return {"ok": True, "stream_id": self._streams.start(work, _stream_error_code), "omitted": omitted}

    def get_sala_analysis(self, case_id: Any) -> JSONDict:
        try:
            return {"ok": True, "id": case_id, "text": self._sala().read_analysis(case_id)}
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo leer el análisis de un caso de sala", exc)
            return _error("read_error")

    def export_sala_analysis(self, case_id: Any, fmt: str) -> JSONDict:
        """Copia del análisis del caso en .md o .docx (el diálogo propone la carpeta del caso)."""
        if fmt not in export.FORMATS:
            return _error("unsupported_format")
        if self._window is None:
            return _error("no_window")
        try:
            folder = self._sala().case_dir(case_id)
            text = self._sala().read_analysis(case_id)
        except TurnosError as exc:
            return _error(exc.code)
        if text is None:
            return _error("no_analysis")
        label, ext = export.FORMATS[fmt]
        result = self._window.create_file_dialog(
            _dialog_type("SAVE"), directory=str(folder), save_filename=f"analisis_{case_id}{ext}",
            file_types=(f"{label} (*{ext})",),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        target = Path(str(result[0] if isinstance(result, (list, tuple)) else result))
        if target.suffix.lower() != ext:
            target = target.with_name(target.name + ext)
        return self.export_sala_analysis_to(case_id, target, fmt)

    def export_sala_analysis_to(self, case_id: Any, target: Path, fmt: str) -> JSONDict:
        try:
            text = self._sala().read_analysis(case_id)
            if text is None:
                return _error("no_analysis")
            export.write_export(target, fmt, text, title=f"Análisis del caso {case_id}")
        except TurnosError as exc:
            return _error(exc.code)
        except OSError as exc:
            log_exception(log, "No se pudo exportar el análisis de un caso de sala", exc)
            return _error("write_error")
        return {"ok": True, "path": str(target)}

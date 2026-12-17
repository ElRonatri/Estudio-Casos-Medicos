"""Respuestas en curso: cada una corre en su propio hilo con su bucle asyncio.

La interfaz consulta el avance con :meth:`StreamRegistry.poll` (texto nuevo desde un
desplazamiento), igual que ``get_job`` en Anonimize Medical: sin llamadas de Python a JS.
Los textos viven sólo en memoria y se descartan poco después de terminar.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from privacy import log_exception

log = logging.getLogger(__name__)

KEEP_FINISHED_S = 600.0  # una respuesta terminada se puede seguir leyendo durante 10 min

# work(on_text) -> resultado JSON que se entrega al terminar (p. ej. la consulta guardada)
Work = Callable[[Callable[[str], None]], Awaitable[dict[str, Any]]]


@dataclass
class Stream:
    id: str
    parts: list[str] = field(default_factory=list)
    size: int = 0
    done: bool = False
    error: str | None = None
    cancelled: bool = False
    cancel_requested: bool = False
    result: dict[str, Any] | None = None
    finished_at: float | None = None
    loop: asyncio.AbstractEventLoop | None = None
    task: asyncio.Task[Any] | None = None
    thread: threading.Thread | None = None

    def text(self) -> str:
        return "".join(self.parts)


class StreamRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._streams: dict[str, Stream] = {}

    def start(self, work: Work, error_code: Callable[[BaseException], str | None]) -> str:
        """Lanza `work` en un hilo. `error_code(exc)` traduce una excepción a un código o None (genérico)."""
        self._prune()
        stream = Stream(id=uuid.uuid4().hex)

        def on_text(chunk: str) -> None:
            with self._lock:
                stream.parts.append(chunk)
                stream.size += len(chunk)

        async def runner() -> None:
            stream.loop = asyncio.get_running_loop()
            stream.task = asyncio.current_task()
            try:
                if stream.cancel_requested:
                    raise asyncio.CancelledError
                result = await work(on_text)
                with self._lock:
                    stream.result = result
            except asyncio.CancelledError:
                with self._lock:
                    stream.cancelled = True
                    stream.error = "cancelled"
            except Exception as exc:
                code = error_code(exc)
                if code is None:
                    log_exception(log, "Falló una consulta a Claude", exc)
                with self._lock:
                    stream.error = code or "generic"
            finally:
                with self._lock:
                    stream.done = True
                    stream.finished_at = time.monotonic()

        def thread_main() -> None:
            asyncio.run(runner())

        stream.thread = threading.Thread(target=thread_main, name="claude-stream", daemon=True)
        with self._lock:
            self._streams[stream.id] = stream
        stream.thread.start()
        return stream.id

    def poll(self, stream_id: str, offset: int = 0) -> dict[str, Any] | None:
        """Texto nuevo desde `offset` (en caracteres) y estado. None si el id no existe."""
        with self._lock:
            stream = self._streams.get(stream_id)
            if stream is None:
                return None
            text = stream.text()
            offset = max(0, min(int(offset), len(text)))
            return {"text": text[offset:], "offset": len(text), "done": stream.done,
                    "error": stream.error, "result": stream.result if stream.done else None}

    def cancel(self, stream_id: str) -> bool:
        with self._lock:
            stream = self._streams.get(stream_id)
        if stream is None or stream.done:
            return False
        stream.cancel_requested = True
        if stream.loop is not None and stream.task is not None:
            stream.loop.call_soon_threadsafe(stream.task.cancel)
        return True

    def wait(self, stream_id: str, timeout: float = 10.0) -> bool:
        """Espera a que termine (pruebas y cierre ordenado)."""
        stream = self._streams.get(stream_id)
        if stream is None or stream.thread is None:
            return False
        stream.thread.join(timeout)
        return stream.done

    def cancel_all(self, timeout: float = 5.0) -> None:
        for stream_id in list(self._streams):
            self.cancel(stream_id)
        deadline = time.monotonic() + timeout
        for stream in list(self._streams.values()):
            if stream.thread is not None:
                stream.thread.join(max(0.0, deadline - time.monotonic()))

    def _prune(self) -> None:
        now = time.monotonic()
        with self._lock:
            for key in [k for k, s in self._streams.items()
                        if s.finished_at is not None and now - s.finished_at > KEEP_FINISHED_S]:
                del self._streams[key]

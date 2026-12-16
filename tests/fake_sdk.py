"""Respuestas simuladas del SDK (objetos reales de claude_agent_sdk, sin CLI ni red)."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable
from typing import Any

from claude_agent_sdk import AssistantMessage, ResultMessage, StreamEvent, TextBlock


def delta(text: str) -> StreamEvent:
    return StreamEvent(uuid="u", session_id="s", event={
        "type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}})


def assistant(text: str, error: Any = None) -> AssistantMessage:
    return AssistantMessage(content=[TextBlock(text=text)] if text else [], model="claude-test", error=error)


def result(is_error: bool = False, status: int | None = None, text: str | None = None) -> ResultMessage:
    return ResultMessage(subtype="error" if is_error else "success", duration_ms=1, duration_api_ms=1,
                         is_error=is_error, num_turns=1, session_id="s", total_cost_usd=0.001,
                         usage={"output_tokens": 3}, result=text, api_error_status=status)


def reply(*chunks: str) -> list[Any]:
    """Secuencia típica: fragmentos en streaming, el mensaje completo y el resultado."""
    return [*(delta(c) for c in chunks), assistant("".join(chunks)), result(text="".join(chunks))]


class FakeQuery:
    """Reemplazo de claude_agent_sdk.query que registra lo recibido y devuelve `messages`."""

    def __init__(self, messages: Iterable[Any] = (), delay: float = 0.0, raises: BaseException | None = None) -> None:
        self.messages = list(messages)
        self.delay = delay
        self.raises = raises
        self.calls: list[dict[str, Any]] = []

    def __call__(self, *, prompt: str, options: Any) -> AsyncIterator[Any]:
        self.calls.append({"prompt": prompt, "options": options})
        return self._gen()

    async def _gen(self) -> AsyncIterator[Any]:
        for message in self.messages:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield message
        if self.raises is not None:
            raise self.raises

"""LLM client (Ollama) that streams tokens. Concurrency is limited by the caller (a semaphore)."""
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from ollama import AsyncClient


@dataclass
class Token:
    text: str


@dataclass
class Usage:
    prompt_tokens: int
    completion_tokens: int


class LLM(Protocol):
    def stream(self, messages: list[dict]) -> AsyncIterator[Token | Usage]: ...
    async def health(self) -> tuple[bool, str]: ...
    async def warmup(self) -> None: ...


class OllamaLLM:
    def __init__(self, host: str, model: str, timeout: float, keep_alive: str, num_ctx: int):
        self.model, self.keep_alive, self.num_ctx = model, keep_alive, num_ctx
        self.client = AsyncClient(host=host, timeout=timeout)

    async def stream(self, messages: list[dict]) -> AsyncIterator[Token | Usage]:
        resp = await self.client.chat(
            model=self.model, messages=messages, stream=True, keep_alive=self.keep_alive,
            options={"temperature": 0, "num_ctx": self.num_ctx},   # temperature 0 => repeatable answers
        )
        async for part in resp:
            text = part["message"]["content"]
            if text:
                yield Token(text)
            if part.get("done"):
                yield Usage(part.get("prompt_eval_count") or 0, part.get("eval_count") or 0)

    async def health(self) -> tuple[bool, str]:
        try:
            listed = await self.client.list()
            names = {m.model for m in listed.models}
            return (self.model in names, "ok" if self.model in names else f"model {self.model} not pulled")
        except Exception as e:  # noqa: BLE001 - any failure means "not ready"
            return False, f"unreachable: {type(e).__name__}"

    async def warmup(self) -> None:
        """Load the weights into RAM now, so the first user doesn't wait ~2 minutes."""
        await self.client.generate(model=self.model, prompt="", keep_alive=self.keep_alive)

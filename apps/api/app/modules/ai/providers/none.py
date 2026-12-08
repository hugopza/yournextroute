"""The ``none`` provider: AI disabled. Never calls anything external."""

from typing import TypeVar

from pydantic import BaseModel

from app.modules.ai.provider import AIRequest, AIResult, AIUnavailableError

T = TypeVar("T", bound=BaseModel)


class NoneProvider:
    name = "none"

    @property
    def enabled(self) -> bool:
        return False

    def generate_structured(self, request: AIRequest[T]) -> AIResult[T]:
        raise AIUnavailableError(
            f"AI is disabled (provider 'none'); use the deterministic path for "
            f"{request.task.value}."
        )

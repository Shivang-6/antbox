from typing import Protocol

from app.models import LLMResponse


class LLM(Protocol):
    def complete(self, prompt_name: str, variables: dict[str, object]) -> LLMResponse:
        ...

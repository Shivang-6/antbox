from __future__ import annotations

import os

from app.llm.base import LLM
from app.llm.gemini import GeminiLLM
from app.llm.mock import MockLLM


def get_llm_status() -> dict[str, str | bool]:
    backend = os.getenv("LLM_BACKEND", "").strip().casefold()
    has_api_key = bool(os.getenv("GEMINI_API_KEY"))
    if not backend:
        backend = "gemini" if has_api_key else "mock"
    if backend == "gemini" and not has_api_key:
        backend = "mock"

    if backend == "mock":
        return {"model": "mock", "mock": True}
    if backend == "gemini":
        return {
            "model": os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
            "mock": False,
        }
    raise ValueError(f"Unsupported LLM_BACKEND: {backend}")


def get_llm() -> LLM:
    status = get_llm_status()
    if status["mock"]:
        return MockLLM()
    return GeminiLLM(model=str(status["model"]))

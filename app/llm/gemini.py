from __future__ import annotations

import json
import os
from app.models import LLMResponse
from app.prompts_loader import load_prompt


class GeminiLLM:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required when LLM_BACKEND=gemini")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

    def complete(
        self, prompt_name: str, variables: dict[str, object]
    ) -> LLMResponse:
        try:
            from google import genai
        except ImportError as error:
            raise RuntimeError(
                "Gemini backend requires the google-genai package"
            ) from error

        client = genai.Client(api_key=self.api_key)
        prompt = load_prompt(prompt_name, 1, variables)
        response = client.models.generate_content(
            model=self.model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        text = getattr(response, "text", None)
        if not text:
            raise RuntimeError("Gemini returned an empty response")
        usage = getattr(response, "usage_metadata", None)
        input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        return LLMResponse(
            content=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=0,
        )

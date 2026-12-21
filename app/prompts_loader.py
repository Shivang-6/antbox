from __future__ import annotations

import json
from pathlib import Path


PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def load_prompt(
    name: str, version: int, variables: dict[str, object] | None = None
) -> str:
    if not name or Path(name).name != name or version < 1:
        raise ValueError("Prompt name and version are invalid")
    prompt_path = PROMPTS_DIR / name / f"v{version}.md"
    if not prompt_path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {prompt_path}")
    prompt = prompt_path.read_text(encoding="utf-8")
    serialized = json.dumps(variables or {}, ensure_ascii=False, sort_keys=True)
    return prompt.replace("{{variables}}", serialized)

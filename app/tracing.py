from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

from app.models import Trace


class TraceRecorder:
    def __init__(self, run_id: str, traces_dir: str | Path | None = None):
        self.run_id = run_id
        self.traces_dir = Path(traces_dir or "traces")
        self.path = self.traces_dir / f"{run_id}.jsonl"
        self._lock = Lock()

    def record(
        self,
        step: str,
        tool: str,
        latency_ms: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost: float = 0.0,
        input_id: str | None = None,
        predicted: Any | None = None,
        expected: Any | None = None,
        message_id: str | None = None,
    ) -> None:
        entry = Trace(
            run_id=self.run_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            step=step,
            tool=tool,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=max(0, latency_ms),
            cost=float(cost),
            input_id=input_id,
            predicted=predicted,
            expected=expected,
            message_id=message_id,
        )
        self.traces_dir.mkdir(parents=True, exist_ok=True)
        with self._lock, self.path.open("a", encoding="utf-8") as file:
            file.write(
                json.dumps(entry.model_dump(mode="json"), sort_keys=True) + "\n"
            )

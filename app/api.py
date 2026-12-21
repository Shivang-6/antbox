from __future__ import annotations

import time
import uuid
from threading import Lock

import duckdb
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.eligibility import NeedsClarification, load_candidates, parse_requirement
from app.eligibility.storage import project_data_root
from app.llm.factory import get_llm, get_llm_status
from app.models import ClarificationRequest, ShortlistResponse
from app.shortlist.service import clarify, shortlist_candidates
from app.tracing import TraceRecorder


class ShortlistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_text: str = Field(min_length=1)
    requirement_format: str = Field(min_length=1)


app = FastAPI(title="AntBox Shortlist Agent")
_connection: duckdb.DuckDBPyConnection | None = None
_connection_lock = Lock()


def _get_connection() -> duckdb.DuckDBPyConnection:
    global _connection
    with _connection_lock:
        if _connection is None:
            root = project_data_root()
            database_path = root / "data" / "antbox.duckdb"
            database_path.parent.mkdir(parents=True, exist_ok=True)
            _connection = duckdb.connect(str(database_path))
            load_candidates(_connection, root / "candidates.csv")
        return _connection


@app.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", **get_llm_status()}


@app.post(
    "/shortlist",
    response_model=ShortlistResponse | ClarificationRequest,
)
def create_shortlist(
    request: ShortlistRequest,
) -> ShortlistResponse | ClarificationRequest:
    run_id = str(uuid.uuid4())
    trace = TraceRecorder(run_id, project_data_root() / "traces")
    parse_started = time.perf_counter()
    try:
        requirement = parse_requirement(
            request.requirement_text, request.requirement_format
        )
    except NeedsClarification as error:
        trace.record(
            step="requirement_parsing",
            tool="deterministic_parser",
            latency_ms=round((time.perf_counter() - parse_started) * 1000),
        )
        return clarify(error.requirement)
    except (ValueError, OSError) as error:
        trace.record(
            step="requirement_parsing",
            tool="deterministic_parser",
            latency_ms=round((time.perf_counter() - parse_started) * 1000),
        )
        raise HTTPException(status_code=400, detail=str(error)) from error

    trace.record(
        step="requirement_parsing",
        tool="deterministic_parser",
        latency_ms=round((time.perf_counter() - parse_started) * 1000),
    )
    try:
        entries = shortlist_candidates(
            requirement,
            _get_connection(),
            llm=get_llm(),
            data_root=project_data_root(),
            trace=trace,
        )
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    return ShortlistResponse(run_id=run_id, entries=entries)

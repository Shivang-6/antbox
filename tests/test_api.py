import csv
import os
from pathlib import Path

from fastapi.testclient import TestClient

from app import api


def _write_minimal_data(root: Path) -> None:
    (root / "resumes").mkdir()
    with (root / "candidates.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "candidate_id",
                "name",
                "university",
                "program",
                "batch",
                "cgpa",
                "city",
                "available_from",
                "role_preferences",
                "email",
            ]
        )
        writer.writerow(
            [
                "S0001",
                "Candidate One",
                "Example University",
                "BTech",
                2028,
                8.0,
                "Pune",
                "2027-01-01",
                "Backend Engineer",
                "candidate@example.test",
            ]
        )
    (root / "resumes" / "S0001.txt").write_text(
        "PROJECTS\n- Built a Python service with pytest.\n",
        encoding="utf-8",
    )
    (root / "sprints.csv").write_text(
        "candidate_id,sprint,score,reviewer_note\n", encoding="utf-8"
    )


def test_health_and_shortlist_work_without_gemini_key(tmp_path, monkeypatch):
    _write_minimal_data(tmp_path)
    monkeypatch.setenv("ANTBOX_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    monkeypatch.setattr(api, "_connection", None)

    with TestClient(api.app) as client:
        health = client.get("/health")
        shortlist = client.post(
            "/shortlist",
            json={
                "requirement_text": (
                    "2028 batch. CGPA 7.5+. Work remote. "
                    "Available to start by 11 January 2027.\n"
                    "## Must have\n- Python"
                ),
                "requirement_format": "txt",
            },
        )

    try:
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "model": "mock", "mock": True}
        assert shortlist.status_code == 200
        assert shortlist.json()["entries"][0]["candidate_id"] == "S0001"
    finally:
        if api._connection is not None:
            api._connection.close()
            api._connection = None


def test_explicit_gemini_without_key_falls_back_to_mock(monkeypatch):
    from app.llm.factory import get_llm, get_llm_status
    from app.llm.mock import MockLLM

    monkeypatch.setenv("LLM_BACKEND", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert get_llm_status() == {"model": "mock", "mock": True}
    assert isinstance(get_llm(), MockLLM)


def test_shortlist_post_returns_one_question_for_contradiction(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(api, "project_data_root", lambda: tmp_path)
    requirement_text = (
        "2028 batch, CGPA 7.5 or above. On-site in Pune, but remote is fine. "
        "Start 18 January 2027."
    )

    with TestClient(api.app) as client:
        response = client.post(
            "/shortlist",
            json={
                "requirement_text": requirement_text,
                "requirement_format": "txt",
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"question"}
    assert payload["question"].count("?") == 1

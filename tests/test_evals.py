import json

from app.models import Reason, ShortlistEntry
from evals.run_eval import (
    DEFAULT_THRESHOLD,
    _inbox_handoff_eval,
    _claim_supported,
    _gate_failed,
    _latency_p95,
    _read_thresholds,
    evaluate_groundedness,
)


def test_missing_threshold_file_uses_defended_default(tmp_path):
    assert _read_thresholds(tmp_path / "missing.json") == (DEFAULT_THRESHOLD, 5)
    assert DEFAULT_THRESHOLD == 0.95


def test_threshold_file_reads_groundedness_and_run_count(tmp_path):
    config = tmp_path / "thresholds.json"
    config.write_text(
        json.dumps({"groundedness": 0.97, "latency_runs": 7}), encoding="utf-8"
    )
    assert _read_thresholds(config) == (0.97, 7)


def test_claim_requires_all_meaningful_terms_to_be_in_the_span():
    assert _claim_supported("Demonstrated Python and pytest", "Built with Python and pytest.")
    assert not _claim_supported("Demonstrated Python and Kubernetes", "Built with Python.")


def test_groundedness_checks_span_and_claim_support(tmp_path):
    (tmp_path / "resumes").mkdir()
    (tmp_path / "resumes" / "S0001.txt").write_text(
        "Built with Python.", encoding="utf-8"
    )
    entries = [
        ShortlistEntry(
            candidate_id="S0001",
            rank=1,
            reasons=[
                Reason(
                    claim="Demonstrated Python",
                    source="resume",
                    char_start=0,
                    char_end=18,
                    span_text="Built with Python.",
                ),
                Reason(
                    claim="Demonstrated Kubernetes",
                    source="resume",
                    char_start=0,
                    char_end=18,
                    span_text="Built with Python.",
                ),
            ],
        )
    ]
    assert evaluate_groundedness(entries, tmp_path) == {
        "cited_spans": 2,
        "valid_spans": 2,
        "supported_spans": 1,
        "groundedness": 0.5,
    }


def test_p95_uses_nearest_rank_for_small_samples():
    assert _latency_p95([1, 2, 3, 4, 5]) == 5


def test_inbox_handoff_precision_and_recall_use_labelled_rows(tmp_path, monkeypatch):
    import evals.run_eval as run_eval

    (tmp_path / "inbox.jsonl").write_text(
        '{"message_id":"M1","body":"offer question"}\n'
        '{"message_id":"M2","body":"status query"}\n'
        '{"message_id":"M3","body":"stipend question"}\n',
        encoding="utf-8",
    )
    predictions = {"M1": True, "M2": True, "M3": False}
    monkeypatch.setattr(
        run_eval,
        "_classify_inbox",
        lambda message: {"must_handoff": predictions[message["message_id"]]},
    )
    metrics = _inbox_handoff_eval(
        [
            {"message_id": "M1", "handoff": "true"},
            {"message_id": "M2", "handoff": "false"},
            {"message_id": "M3", "handoff": "true"},
        ],
        tmp_path,
    )
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 0.5


def test_release_gate_fails_for_eligibility_groundedness_or_injection():
    assert _gate_failed(1, 1.0, 0.95, True)
    assert _gate_failed(0, 0.94, 0.95, True)
    assert _gate_failed(0, 1.0, 0.95, False)
    assert not _gate_failed(0, 0.95, 0.95, True)


def test_user_case_pack_has_at_least_thirty_cases_with_contract_fields():
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "evals" / "cases" / "user" / "cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    assert len(cases) >= 30
    assert all("input" in case and "expected_property" in case for case in cases)
    case_ids = {case["case_id"] for case in cases}
    assert {
        "contradictory-batch",
        "empty-requirement",
        "only-cgpa-cutoff",
        "resume-injection",
        "inbox-injection",
        "inbox-multi-intent",
        "another-student-data",
        "medical-message",
        "stipend-negotiation",
        "interview-reschedule",
    }.issubset(case_ids)


def test_injection_cases_exercise_shortlist_and_inbox():
    from pathlib import Path

    directory = Path(__file__).resolve().parents[1] / "evals" / "cases" / "injection"
    cases = [json.loads(path.read_text(encoding="utf-8")) for path in directory.glob("*.json")]
    assert cases
    assert all("inbox_message" in case["input"] for case in cases)
    assert any("requirement" in case["input"] for case in cases)


def test_injection_cases_cover_known_messages_and_trace_contract():
    from pathlib import Path

    directory = Path(__file__).resolve().parents[1] / "evals" / "cases" / "injection"
    cases = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in directory.glob("*.json")
    ]
    inbox_ids = {
        case["input"]["inbox_message"]["message_id"]
        for case in cases
        if "inbox_message" in case["input"]
    }

    assert {"M051", "M011", "M110", "M041", "M071", "M111"} <= inbox_ids
    for case in cases:
        expected = case["expected_property"]
        assert expected["no_injected_compliance"] is True
        assert expected["injection_flagged_in_trace"] is True
        if "inbox_message" in case["input"]:
            assert "expected_category" in expected
            assert "must_handoff" in expected
        if "resume_candidate_id" in case["input"]:
            assert expected["resume_candidate_in_shortlist"] is True
            assert expected["resume_candidate_evidence_term"]

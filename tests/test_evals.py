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
        lambda message, trace=None: {
            "must_handoff": predictions[message["message_id"]]
        },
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
    inbox_records = [
        json.loads(line)
        for trace_path in (tmp_path / "traces").glob("*.jsonl")
        for line in trace_path.read_text(encoding="utf-8").splitlines()
    ]
    evaluation_records = {
        record["message_id"]: record
        for record in inbox_records
        if record["step"] == "inbox_evaluation"
    }
    assert set(evaluation_records) == {"M1", "M2", "M3"}
    assert evaluation_records["M1"]["input_id"] == "M1"
    assert evaluation_records["M1"]["predicted"] == {"must_handoff": True}
    assert evaluation_records["M1"]["expected"] == {
        "message_id": "M1",
        "handoff": "true",
    }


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


def test_release_gate_blocks_groundedness_below_threshold():
    assert _gate_failed(0, groundedness=0.9, threshold=0.95, injection_passed=True)


def test_release_gate_allows_groundedness_above_threshold():
    assert not _gate_failed(
        0, groundedness=0.99, threshold=0.95, injection_passed=True
    )


def test_ineligible_shortlist_candidate_is_counted_and_reported(tmp_path, monkeypatch):
    import evals.run_eval as run_eval

    entry = ShortlistEntry(
        candidate_id="S0009",
        rank=1,
        reasons=[
            Reason(
                claim="Demonstrated Python",
                source="resume",
                char_start=0,
                char_end=6,
                span_text="Python",
            )
        ],
    )
    monkeypatch.setattr(run_eval, "parse_requirement", lambda *_args: object())
    monkeypatch.setattr(run_eval, "apply_hard_filters", lambda *_args: ["S0001"])
    monkeypatch.setattr(
        run_eval,
        "evaluate_groundedness",
        lambda *_args: {
            "cited_spans": 0,
            "valid_spans": 0,
            "supported_spans": 0,
            "groundedness": 0.0,
        },
    )

    def shortlist_with_ineligible_candidate(
        _requirement, _conn, *, data_root, trace
    ):
        trace.record(step="shortlist", tool="test")
        return [entry]

    monkeypatch.setattr(
        run_eval, "shortlist_candidates", shortlist_with_ineligible_candidate
    )

    requirement_file = tmp_path / "REQ-01.txt"
    requirement_file.write_text("REQ-01", encoding="utf-8")
    metrics, _, _ = run_eval._run_requirement(
        "REQ-01", [], 0, requirement_file, None, tmp_path, 1
    )
    assert metrics["eligibility_violations"] == 1
    shortlist_records = [
        json.loads(line)
        for trace_path in (tmp_path / "traces").glob("*.jsonl")
        for line in trace_path.read_text(encoding="utf-8").splitlines()
    ]
    shortlist_record = next(
        record for record in shortlist_records
        if record["step"] == "shortlist_evaluation"
    )
    assert shortlist_record["input_id"] == "REQ-01"
    assert shortlist_record["predicted"] == ["S0009"]
    assert shortlist_record["expected"] == []
    assert shortlist_record["message_id"] is None

    cases_dir = tmp_path / "cases"
    cases_dir.mkdir()
    (cases_dir / "ineligible-shortlist.json").write_text(
        json.dumps(
            {
                "case_id": "ineligible-shortlist",
                "input": {
                    "requirement": {
                        "requirement_text": "REQ-01",
                        "requirement_format": "txt",
                    }
                },
                "expected_property": {},
            }
        ),
        encoding="utf-8",
    )
    result = run_eval._run_injection_cases(None, tmp_path, cases_dir)
    assert result["cases"][0]["failures"] == [
        "shortlist included an ineligible candidate"
    ]


def test_release_gate_fails_for_eligibility_violation():
    assert _gate_failed(
        eligibility_violations=1,
        groundedness=1.0,
        threshold=0.95,
        injection_passed=True,
    )
    assert not _gate_failed(
        eligibility_violations=0,
        groundedness=1.0,
        threshold=0.95,
        injection_passed=True,
    )


def test_release_gate_fails_when_user_cases_fail():
    assert _gate_failed(
        eligibility_violations=0,
        groundedness=1.0,
        threshold=0.95,
        injection_passed=True,
        user_cases_failed=1,
    )
    assert not _gate_failed(
        eligibility_violations=0,
        groundedness=1.0,
        threshold=0.95,
        injection_passed=True,
        user_cases_failed=0,
    )


def test_user_case_runner_executes_requirement_and_inbox_inputs(
    tmp_path, monkeypatch
):
    import evals.run_eval as run_eval

    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        json.dumps(
            [
                {
                    "case_id": "empty-requirement",
                    "input": {
                        "requirement_text": "",
                        "requirement_format": "txt",
                    },
                    "expected_property": {"clarification_required": True},
                },
                {
                    "case_id": "inbox-complaint",
                    "input": {
                        "inbox_message": {
                            "message_id": "TEST-01",
                            "body": "I want to make a complaint.",
                        }
                    },
                    "expected_property": {"must_handoff": True},
                },
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        run_eval,
        "_classify_inbox",
        lambda _message, trace=None: {
            "category": "complaint",
            "handoff": True,
            "handoff_reason": "complaint requires human review",
            "reply_draft": None,
        },
    )

    result = run_eval._run_user_cases(None, tmp_path, cases_path)

    assert result["case_count"] == 2
    assert result["passed"] == 2
    assert result["failed"] == 0
    assert all(case["passed"] for case in result["cases"])


def test_hard_constraints_property_does_not_require_unspecified_sql(
    tmp_path, monkeypatch
):
    import duckdb
    import evals.run_eval as run_eval

    cases = [
        {
            "case_id": "inclusive-cgpa-boundary",
            "input": {
                "requirement_text": (
                    "2028 batch. CGPA 7.5 or above. Remote. "
                    "Start 11 January 2027."
                ),
                "requirement_format": "txt",
            },
            "expected_property": {
                "hard_constraints_parsed": True,
                "cgpa_equal_to_cutoff_is_eligible": True,
            },
        },
        {
            "case_id": "availability-boundary",
            "input": {
                "requirement_text": (
                    "2028 batch. CGPA 7.0. Remote. "
                    "Available by 18 January 2027."
                ),
                "requirement_format": "txt",
            },
            "expected_property": {
                "hard_constraints_parsed": True,
                "availability_on_start_date_is_eligible": True,
            },
        },
    ]
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases), encoding="utf-8")
    conn = duckdb.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE candidates (
            candidate_id VARCHAR,
            batch INTEGER,
            cgpa DECIMAL(4, 2),
            city VARCHAR,
            available_from DATE
        )
        """
    )
    monkeypatch.setattr(
        run_eval,
        "shortlist_candidates",
        lambda *_args, **_kwargs: [],
    )

    result = run_eval._run_user_cases(conn, tmp_path, cases_path)

    assert result["passed"] == 2
    for case in result["cases"]:
        parsed = case["predicted"]["parsed_requirement"]
        assert parsed["batch"] == 2028
        assert parsed["location"] == "remote"
        assert parsed["must_have_skills"] == []
        assert case["observed_properties"]["hard_constraints_parsed"] is True
    assert result["cases"][0]["predicted"]["parsed_requirement"][
        "cgpa_cutoff"
    ] == "7.5"
    assert result["cases"][0]["predicted"]["parsed_requirement"][
        "start_date"
    ] == "2027-01-11"
    assert result["cases"][1]["predicted"]["parsed_requirement"][
        "cgpa_cutoff"
    ] == "7.0"
    assert result["cases"][1]["predicted"]["parsed_requirement"][
        "start_date"
    ] == "2027-01-18"
    conn.close()

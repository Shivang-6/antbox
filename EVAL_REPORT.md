# AntBox Evaluation Report

This report summarizes the development evaluation in `evals/eval_results.json`
and documents three failures found by reading traces. Each failure has a
committed trace excerpt under `traces/excerpts/`, a root cause, a fix or
documented limitation, and a regression case.

## 1. Latest evaluation snapshot

**Source:** `evals/eval_results.json`

| Metric | Result |
|---|---:|
| Requirements with shortlist labels | 4 |
| Mean overlap@10 | 0.711 |
| Groundedness | 1.000 |
| Eligibility violations | 0 |
| Injection cases passed | 8 / 8 |
| Inbox handoff precision | 1.000 |
| Inbox handoff recall | 1.000 |
| Aggregate p95 latency | 141.861 ms |
| Mock cost per requirement | $0.000000 |

These are development-set results. They do not establish performance on
hidden labels or production traffic.

## 2. Failure analyses

### Failure 1 — API used a stale DuckDB database

**Trace excerpt (committed):** `traces/excerpts/failure_1.jsonl`
**Run identifier:** the REQ-01 `shortlist_evaluation` record in the excerpt —
run `REQ-01` eval (the committed excerpt is the eval trace showing the
expected 10-candidate output; the API's empty response and the six HTTP 500s
were observed in the client, not recorded in a trace).

**What happened.** The eval path reported overlap@10 0.900 for REQ-01 and
predicted 10 candidates. The same requirement through `POST /shortlist`
returned `{"entries": []}` with HTTP 200. A fresh server start without
deleting the database file returned HTTP 500 on REQ-01, 02, 03, 05, 07, 08.
Expected: 10 candidates with validated spans; observed: empty list or 500.

**Root cause.** `_get_connection` in `app/api.py` opened the persistent
database file `data/antbox.duckdb`. The file was stale from an earlier run and
did not contain the expected `candidates` table. The eval path used
`duckdb.connect(":memory:")` and never saw the file. An isolated in-memory run
returned 300 rows from `load_candidates`, 121 eligible from
`apply_hard_filters`, and 10 entries from `shortlist_candidates` for REQ-01 —
isolating the discrepancy to API database initialisation rather than parsing,
filtering, or shortlist.

**Fix shipped.** `_get_connection` now creates an in-memory connection and
loads `candidates.csv` on first use:

```python
_connection = duckdb.connect(":memory:")
load_candidates(_connection, root / "candidates.csv")
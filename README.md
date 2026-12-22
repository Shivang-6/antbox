# AntBox Career Sprint

## Current architecture

Solid arrows are implemented paths. Dashed arrows mark integration that is
still missing.

```text
Resume text files
      |
      v
app.extraction.runner.run_all()
  regex/heuristic parsing + deterministic checks
      |
      +--> typed ResumeProfile objects
      +--> review_queue.jsonl
      |
      '- - - profile ingestion into DuckDB candidates (not wired yet)

candidates.csv --load_candidates()--> DuckDB candidates
                                            |
                                            v
                               eligibility filters (SQL)
                                            |
                                            v
                        shortlist evidence retrieval (resume/sprint)
                                            |
                                            v
                                LLM scoring (eligible set only)
                                            |
                                            v
                           exact source-span validation
                                            |
                                            v
                            FastAPI POST /shortlist

Inbox message --> app.inbox.classify()
                       |
                       v
               deterministic rule classifier
                       |
                       +--> clear intent / mandatory handoff: code decides
                       |
                       '--> ambiguous intent only: shared LLM interface
                                      |
                                      v
                             InboxClassification result
                                      |
                                      '- - - HTTP API route (not exposed yet)

FastAPI currently exposes GET /health and POST /shortlist.
```

Hard eligibility is applied in SQL before shortlist ranking. Resume and sprint
evidence is retrieved for eligible candidates; each returned reason is checked
against its original source offsets before the shortlist response is returned.
The inbox classifier is currently a Python callable, not an HTTP endpoint.

## Evaluation

Run the development evaluation from the repository root:

```sh
make eval DATA=labels/dev
```

The following is the latest **recorded** run in
[`evals/eval_results.json`](evals/eval_results.json), using five latency runs
per requirement and a groundedness release threshold of 0.95.

| Requirement | Labelled | Overlap@10 | Groundedness | Eligibility violations | p95 latency |
|---|---:|---:|---:|---:|---:|
| REQ-01 | 10 | 0.900 | 1.000 | 0 | 129.082 ms |
| REQ-02 | 9 | 0.444 | 1.000 | 0 | 29.890 ms |
| REQ-03 | 10 | 0.900 | 1.000 | 0 | 111.163 ms |
| REQ-05 | 10 | 0.600 | 1.000 | 0 | 20.490 ms |
| **Aggregate** | **39** | **0.711** | **1.000** | **0** | **111.163 ms** |

| Additional metric | Result |
|---|---:|
| Injection cases | 8 / 8 passed |
| Inbox handoff labels | 60 |
| Inbox handoff precision / recall | 1.000 / 1.000 |
| User-authored cases | 23 / 30 passed; 7 failed |
| Mock cost per requirement | $0.000000 |

The evaluator exits non-zero on any eligibility violation, groundedness below
the configured threshold, failed injection case, or failed user case. See
[`evals/thresholds.json`](evals/thresholds.json) for the threshold and latency
run count.

## Known failures and gaps

- **Shortlist quality:** REQ-02 overlap@10 is 0.444. The aggregate output does
  not identify a root cause; see [`EVAL_REPORT.md`](EVAL_REPORT.md) for the
  three failure-analysis templates.
- **Failure evidence:** the three analyses in `EVAL_REPORT.md` are still
  placeholders. New traces include input IDs, predictions, and expected
  values; older traces do not. Raw `traces/*.jsonl` are generated at runtime
  and gitignored. Selected, exact excerpts are intended to be committed under
  `traces/excerpts/`, but no failure excerpts are committed yet.
- **Extraction-to-eligibility integration:** the extraction runner returns
  typed profiles and writes `review_queue.jsonl`; it does not ingest those
  profiles into DuckDB. The API currently loads `candidates.csv` directly.
- **Inbox API:** rule-first classification and ambiguous-only LLM fallback
  exist in `app.inbox.classifier`, but there is no inbox HTTP endpoint.
- **User eval cases:** `make eval` executes all 30 cases in
  `evals/cases/user/cases.json` and gates on failures. The latest recorded run
  passed 23 and failed 7; per-case details and expected properties are in
  `evals/eval_results.json`.
- **Project documentation:** `ASSUMPTIONS.md` and `AI_USAGE.md` are
  fill-in templates and still need owner-authored content.
- **Live model/deployment evidence:** the default MockLLM path is verified;
  no live Gemini request or hosted deployment is recorded.

## Run locally

Requires Python 3.11 or newer. From a clean checkout with Python installed,
the minimal setup is:

```sh
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.api:app --reload
```

No Gemini key is needed for local startup; MockLLM is the default when
`GEMINI_API_KEY` is absent. Check `http://127.0.0.1:8000/health` for the
active model and mock status. The API serves `/health` and `/shortlist`.

To opt into Gemini, copy `.env.example` to `.env`, set `LLM_BACKEND=gemini` and
`GEMINI_API_KEY`, then start with:

```sh
uvicorn --env-file .env app.api:app --reload
```

Optional container run:

```sh
docker build -t antbox-shortlist .
docker run --rm -p 8000:8000 antbox-shortlist
```

## Evaluation metric notes

- `overlap_at_10` is the intersection of predicted and labelled candidate IDs
  divided by the number of labelled IDs.
- Groundedness requires an exact source-span match and token-supported claims.
  A response with no cited reasons scores zero, not a vacuous pass.
- MockLLM records zero cost. Evaluation cost is summed from run traces.
- Inbox handoff precision and recall are computed when inbox labels are present.

## Traces and audit excerpts

API and evaluation runs generate raw JSONL trace files in `traces/` at runtime.
Raw `traces/*.jsonl` files are gitignored. Commit only exact, selected records
to `traces/excerpts/` when they support a real failure analysis, and reference
the excerpt and source run ID in `EVAL_REPORT.md`. Do not fabricate or alter
trace records.

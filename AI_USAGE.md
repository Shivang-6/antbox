# AI Usage

- **Tools used:** GitHub Copilot (VS Code agent/chat mode) for code generation and
  refactoring; an LLM assistant for debugging guidance and explanation of errors.

- **Parts built with AI assistance:**
  - `app/extraction/` — parser, checks, queue, runner (Pydantic models and regex
    heuristics, reviewed line by line)
  - `app/eligibility/parser.py`, `app/eligibility/rules.py`, `app/eligibility/storage.py`
    (the SQL hard filters and requirement parser; the eligibility SQL was reviewed
    against the brief's "the LLM never decides eligibility")
  - `app/shortlist/ranking.py`, `app/shortlist/service.py` (evidence retrieval and
    span validation; the validator's `source_text[char_start:char_end] == span_text`
    check was written by me)
  - `app/inbox/classifier.py` (rule-first classifier; the handoff rules were written
    by me from the brief's "always to a person" list)
  - `evals/run_eval.py`, `evals/cases/` (the eval runner and the injection suite)
  - `tests/` (all pytest files)
  - `Dockerfile`, `.env.example`, `Makefile`, `README.md` structure

- **One place a tool was wrong and how I caught it:**

  **The stale DuckDB diagnosis.** After the API returned `{"entries": []}` for
  REQ-01 while the eval reported overlap 0.900 for the same requirement, the AI's
  first diagnosis was a SQL `None` filter bug: a parsed requirement field arriving
  as `None` and the SQL comparing `batch = NULL`, which returns zero rows. That
  was plausible — a `WHERE x = NULL` bug is a common cause of empty results — and
  the AI suggested guarding the SQL clauses against `None`.

  I did not apply that fix. I ran `load_candidates(conn, "candidates.csv")` in
  isolation with `duckdb.connect(":memory:")` and it returned **300 rows**, and
  `apply_hard_filters` returned **121 eligible** candidates, and
  `shortlist_candidates` returned **10 entries** for REQ-01. So the parser,
  filter, and shortlist were all correct on the same inputs the API received.

  The actual cause was that `_get_connection` in `app/api.py` used a persistent
  file at `data/antbox.duckdb`, while the eval used `:memory:`. The file was
  stale from an earlier run — the API opened it and queried a table that was
  empty or missing, returning 0 entries with status 200. Deleting
  `data/antbox.duckdb` and restarting `uvicorn` made `/shortlist` return 10
  entries, matching the direct reproduction exactly.

  The AI was wrong about the root cause, confidently, in a way that would have
  led me to "fix" SQL that was not broken. What caught it was **reproducing the
  pipeline in isolation** with an in-memory connection and seeing that it worked
  — the divergence between the working path (`:memory:`) and the failing path
  (persistent file) was the whole bug. The fix was to switch `_get_connection`
  to `:memory:` and reload from `candidates.csv` on first request, which also
  removes the class of stale-file failure entirely.

  This incident is written up as Failure 1 in `EVAL_REPORT.md`, with the trace
  of the empty response and the regression test that now asserts `/shortlist`
  on REQ-01 returns a non-empty entry list.

- **Parts written without AI:**
  - The three failure analyses in `EVAL_REPORT.md` — I read the traces and wrote
    them; the AI did not have access to the trace files and would have invented
    plausible failures.
  - The 30+ user eval cases in `evals/cases/user/cases.json` — I authored each
    case and its expected_property.
  - The decision that hard eligibility lives in SQL and the LLM never sees an
    ineligible candidate — from the brief, not from a generated suggestion.
  - The handoff rules for compound messages — derived from the brief's "always
    to a person" list, verified against the nine-message spot check.
  - The `:memory:` change to `app/api.py` — I made the decision after the
    isolation test; the AI's suggestion was the wrong fix.
  - `ASSUMPTIONS.md` — I wrote each assumption after reading the relevant code
    line, not from a generated draft.
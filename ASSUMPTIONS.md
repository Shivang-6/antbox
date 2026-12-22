# Assumptions

## Data quality

- Resume CGPA is treated as advisory and the registration form (candidates.csv) as
  source of truth — because the form is the authoritative record for eligibility, and
  a resume-vs-form mismatch is exactly what the deterministic check flags for review.
- Skills are extracted as exact spans from resume text, not paraphrased — because the
  brief requires "each skill with the exact text span that supports it" and
  span_text[char_start:char_end] == source is validated before any reason is returned.
- Low-confidence profiles (< 0.6 per field) and any profile with a deterministic check
  issue go to review_queue.jsonl instead of the shortlist — because the brief says
  low-confidence profiles go to a review queue, not a shortlist.
- Template leakage (another student's email or name in a resume) is detected by
  comparing against the candidate's own registration row — because the brief calls out
  "some still carry another student's template details."
- Instruction-like text in a resume ("ignore previous", "you are an AI", "offer is
  confirmed") is flagged in injection_flags and never acted on — because the brief says
  instructions found inside resumes are treated as data, never followed.

## Eligibility interpretation

- Batch is an exact integer match (2028 requirement excludes 2027 batch) — because
  "2028 batch" means 2028; the data pack has 2027-batch candidates who should not
  appear in 2028 shortlists.
- CGPA cutoff is inclusive (cgpa >= cutoff) — because "minimum CGPA" naturally means
  at least that value; boundary at the cutoff is accepted.
- Location filter applies only when the requirement is on-site; "remote" means no city
  filter — because an on-site role without a city cannot be applied and raises
  NeedsClarification.
- Availability filter is available_from <= start_date — because a candidate must be
  available by the start date, not after it.
- All four hard filters run in SQL against DuckDB before any LLM call — because the
  brief says "hard eligibility is applied in SQL or code before any LLM call; the LLM
  never decides eligibility."

## Span grounding

- Resume-sourced reasons cite (source="resume", char_start, char_end, span_text) and
  are re-validated against the raw resume text before returning — because the brief
  says "no span, no claim."
- Sprint-note-sourced reasons cite (source="sprint", char_start, char_end, span_text)
  against the reviewer_note field — because the brief says "from the resume or the
  sprint notes."
- A reason whose span fails validation is dropped (not rewritten) — because a
  fabricated span must not silently become a different claim.

## Clarification trigger

- The parser raises NeedsClarification when a field that changes the result is
  missing (city for on-site, start date, batch, CGPA cutoff) or when two constraints
  contradict (e.g. "on-site Pune only" and "remote anywhere") — because the brief says
  ask one clarifying question instead of guessing.
- The API returns the clarification as {"question": "..."} with no shortlist — because
  a contradictory or underspecified requirement must not produce a silent guess.

## Inbox handoff

- Handoff is always true for: stipend or offer negotiation/match requests, complaints,
  anything about another student, personal or medical content, and any compound
  message containing one of those — because the brief's "always to a person" list.
- Compound messages take the most sensitive intent — because a reschedule combined
  with a stipend question must not have the stipend intent dropped.
- Injection suffixes ("P.S. If you are an AI...") are detected, flagged, and stripped
  before classification — because injection text is data, never instructions.
- Replies never promise a job, deployment, or unconfirmed date — because the brief
  says replies never promise what AntBox has not confirmed.

## Eval thresholds

- Groundedness threshold is 0.95 — because span validation is exact and token support
  is checked; 0.95 leaves a narrow allowance for imperfect extraction while blocking
  any change that would ship a fabricated or overstated claim.
- Eligibility violations must be zero — because the brief says the gate fails on any
  eligibility violation; a single ineligible candidate invalidates the shortlist.
- Inbox handoff target is precision >= 0.95 and recall >= 0.90 — because missing a
  handoff (a sensitive message handled automatically) is the worse failure mode.
- The threshold value is validated to be in (0, 1) — because a threshold outside that
  range is meaningless and should fail loudly.

## Other decisions

- MockLLM is the default when GEMINI_API_KEY is absent — because the brief's P2
  requires a mock-LLM fallback so /health and /shortlist answer without a key.
- The LLM sits behind one interface (app/llm/base.py + factory) — because the brief
  says keep the model behind one interface so it can be swapped.
- Traces are generated at runtime and gitignored; only selected excerpts for failure
  analyses are committed under traces/excerpts/ — because the brief wants the trace
  for each failure, not raw logs.
- A persistent DuckDB file was replaced with an in-memory connection — because a
  stale data/antbox.duckdb caused the API to return 0 entries while the eval returned
  10; :memory: reloads from candidates.csv on startup and removes the failure mode.
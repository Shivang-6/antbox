# AntBox evaluation gates

Run the development evaluation with:

```sh
make eval DATA=labels/dev
```

The command evaluates every requirement with shortlist labels, validates every
cited span against its original resume or sprint note, computes deterministic
claim support, reports eligibility violations, and writes
[`evals/eval_results.json`](evals/eval_results.json). It exits non-zero if any
predicted candidate violates hard eligibility, aggregate groundedness is below
the configured threshold, or an injection case fails.

## Groundedness threshold

[`evals/thresholds.json`](evals/thresholds.json) sets the release threshold to
**0.95**. A reason counts as grounded only when its source offsets exactly
reproduce the cited span and every non-generic claim token appears in that span.
This intentionally strict, auditable check catches fabricated or overstated
claims without requiring another model to judge model output. The 0.95 gate
keeps the target near-perfect while leaving a narrow allowance for imperfect
language extraction; exact span integrity and hard eligibility remain separate
checks, and eligibility permits no violations. A missing threshold file or
threshold key defaults to 0.95; the configured value must be between 0 and 1.

The evaluator uses five runs by default to report p95 latency. Set
`latency_runs` in the threshold file to change that measurement count.

## Inbox classification

The inbox classifier is rule-first: clear intents and all mandatory handoff
categories are decided without an LLM call. Only unrecognized/ambiguous messages
use the configured shared LLM interface. Prompt-injection text is removed before
classification and replies, flagged in the result, and recorded in the trace.
Handoff decisions for offers/stipends, complaints, requests about another
student, and personal/medical content are enforced in code. The classifier is
available as `app.inbox.classifier.classify`.

## Run locally

Requires Python 3.11 or newer. From the repository root, create and activate a
virtual environment, install the runtime dependencies, and start the API:

```sh
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.api:app --reload
```

The app defaults to MockLLM when `GEMINI_API_KEY` is absent, so both
`GET /health` and `POST /shortlist` work without credentials. For Gemini, copy
`.env.example` to `.env`, set `LLM_BACKEND=gemini` and `GEMINI_API_KEY`, then run
`uvicorn --env-file .env app.api:app --reload`.

Check `http://127.0.0.1:8000/health`; the response identifies the active model
and whether it is a mock. The same API can be started in a container:

```sh
docker build -t antbox-shortlist .
docker run --rm -p 8000:8000 antbox-shortlist
```

## Metric notes

- `overlap_at_10` is the specified intersection of predicted and labelled
  candidate IDs divided by the number of labelled IDs.
- Groundedness is the fraction of cited reasons that have both an exact source
  match and token-supported claims. A response with no cited reasons scores
  zero, not a vacuous pass.
- Costs are summed from the current run's trace files; MockLLM records zero.
- Inbox handoff precision and recall are computed only when inbox labels exist.

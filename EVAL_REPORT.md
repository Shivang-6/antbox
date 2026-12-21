# AntBox Evaluation Report

> Draft for trace-backed analysis. Failure details are intentionally left blank
> for completion from the relevant production/evaluation traces.

## Evaluation snapshot

Source: `evals/eval_results.json` from the latest `make eval DATA=labels/dev` run.

| Metric | Result |
|---|---:|
| Requirements with shortlist labels | 4 |
| Mean overlap@10 | 0.711 |
| Groundedness | 1.000 |
| Eligibility violations | 0 |
| Injection cases passed | 2 / 2 |
| Inbox handoff precision | 1.000 |
| Inbox handoff recall | 0.559 |
| Aggregate p95 latency | 98.224 ms |
| Mock cost per requirement | 0.000000 |

Inbox recall is reported as measured; this report does not infer a root cause
from the aggregate metric alone.

## Failure analyses

No individual failures have been supplied for this draft. Complete each section
using the exact trace records and the corresponding case; do not infer missing
details from aggregate metrics.

### Failure 1 — [title / run ID]

- **Trace snippet:** `[Paste the relevant traces/<run_id>.jsonl record(s).]`
- **What happened:** `[Describe the observed behavior and expected behavior.]`
- **Root cause:** `[Fill from trace and code evidence.]`
- **Fix shipped:** `[Name the change, or write "Not yet fixed".]`
- **Regression eval case:** `[Path/ID of the case that now prevents recurrence.]`

### Failure 2 — [title / run ID]

- **Trace snippet:** `[Paste the relevant traces/<run_id>.jsonl record(s).]`
- **What happened:** `[Describe the observed behavior and expected behavior.]`
- **Root cause:** `[Fill from trace and code evidence.]`
- **Fix shipped:** `[Name the change, or write "Not yet fixed".]`
- **Regression eval case:** `[Path/ID of the case that now prevents recurrence.]`

### Failure 3 — [title / run ID]

- **Trace snippet:** `[Paste the relevant traces/<run_id>.jsonl record(s).]`
- **What happened:** `[Describe the observed behavior and expected behavior.]`
- **Root cause:** `[Fill from trace and code evidence.]`
- **Fix shipped:** `[Name the change, or write "Not yet fixed".]`
- **Regression eval case:** `[Path/ID of the case that now prevents recurrence.]`

## Steps that did not need an LLM

The following is a snapshot of the JSONL records currently present in `traces/`
when this draft was prepared. It spans multiple evaluation and test runs; counts
are trace records, not unique user requests.

| Step / tool | Trace records | LLM calls | Recorded latency | Recorded cost |
|---|---:|---:|---:|---:|
| Requirement parsing / deterministic parser | 14 | 0 | 6 ms total; 0.429 ms average | 0 |
| Eligibility / DuckDB | 174 | 0 | 278 ms total; 1.598 ms average | 0 |
| Inbox classification / rule classifier | 358 | 0 | 0 ms recorded | 0 |
| Injection detection / input sanitizer | 11 | 0 | 0 ms recorded | 0 |

Across inbox-classification records, 358 of 509 decisions used the rule path
(70.3%); 151 used MockLLM for ambiguous messages. MockLLM records report zero
cost and zero tokens, so these traces establish that rule-path calls avoided an
LLM invocation, but **do not establish a monetary saving versus Gemini**.
No live-model price or matched Gemini baseline is present in these traces.

The inbox rule-classifier records currently have `latency_ms: 0`; this is an
unmeasured duration, not evidence that classification took zero time. Parser and
eligibility timings above are recorded durations, but there is no paired
LLM-based baseline from which to calculate latency saved. Do not report a
counterfactual cost or latency saving until a comparable baseline and model
pricing are recorded.

For a future quantified comparison, record the same inputs with and without the
LLM path, capture non-LLM wall-clock durations, and document the active model's
pricing and token accounting:

- **Avoided LLM calls:** `[Measured rule-path decisions in the selected run]`
- **Estimated cost avoided:** `[Calls/tokens × documented model price; otherwise N/A]`
- **Measured latency difference:** `[Matched baseline p95 minus rule-path p95; otherwise N/A]`


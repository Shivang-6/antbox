# AntBox Evaluation Report

This report summarizes the latest `make eval DATA=labels/dev` result. Failure
analyses below are intentionally blank for the user to complete from selected
trace evidence; no failures are invented.

## Latest evaluation snapshot

Source: `evals/eval_results.json`.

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

These are aggregate results, not evidence for a specific failure narrative.
For example, REQ-02 has overlap@10 of 0.444, but its result alone does not
establish why labelled candidates differ from the prediction.

## Failure analyses

Complete each section using a trace excerpt and a regression case that exists
in `evals/cases/user/cases.json` or `evals/cases/injection/`.
No failure excerpts have been selected or committed yet; add only exact records
that support a real finding.

### Failure 1 — [FILL: title / run ID]

- **Trace excerpt (committed):** `[FILL: traces/excerpts/failure_1.jsonl; source run ID]`
- **What happened:** `[FILL: observed behavior and expected behavior]`
- **Root cause:** `[FILL: evidence-backed cause]`
- **Fix shipped:** `[FILL: change and commit/file; do not infer]`
- **Regression eval case ID:** `[FILL: existing case path and ID]`

### Failure 2 — [FILL: title / run ID]

- **Trace excerpt (committed):** `[FILL: traces/excerpts/failure_2.jsonl; source run ID]`
- **What happened:** `[FILL: observed behavior and expected behavior]`
- **Root cause:** `[FILL: evidence-backed cause]`
- **Fix shipped:** `[FILL: change and commit/file; do not infer]`
- **Regression eval case ID:** `[FILL: existing case path and ID]`

### Failure 3 — [FILL: title / run ID]

- **Trace excerpt (committed):** `[FILL: traces/excerpts/failure_3.jsonl; source run ID]`
- **What happened:** `[FILL: observed behavior and expected behavior]`
- **Root cause:** `[FILL: evidence-backed cause]`
- **Fix shipped:** `[FILL: change and commit/file; do not infer]`
- **Regression eval case ID:** `[FILL: existing case path and ID]`

## Steps that did not need an LLM

### Inbox trace counts and attribution

The latest trace slice contains 60 `inbox_classification` records:

| Path | Decisions | Tokens recorded |
|---|---:|---:|
| Deterministic `rule_classifier` | 54 | 0 |
| Deterministic `injection_safety_router` | 3 | 0 |
| MockLLM fallback | 3 | 0 input, 0 output |

These counts describe the latest 60-record trace slice, not a confirmed single
evaluation run. The traces have no evaluation ID or message ID, and the slice
cannot be reliably joined to the 60 labels. The run-specific counts requested
for the latest evaluation are therefore **[FILL: not recoverable from current
trace schema]**. Within the observed slice, 57 records are deterministic paths;
the three MockLLM records show zero input/output tokens and zero cost, which is
not a measurement of Gemini token usage.

### Matched-input latency measurement

All 60 labelled messages were run once through each local path with the same
sanitized inputs. The measured p95 was **0.069 ms** for the deterministic
regex/category-selection path and **0.406 ms** for forced MockLLM
classification, a measured difference of **0.337 ms** in this single local
pass. The comparison measures `_pattern_categories` /
`_choose_rule_category` versus `_llm_category` with MockLLM; it is not an
end-to-end classifier benchmark and does not measure Gemini network latency.

### Cost estimate

The official [Gemini API pricing page](https://ai.google.dev/gemini-api/docs/pricing)
lists Gemini 4 Hydrogen Standard paid-tier pricing at **$1.50 per 1M input
tokens** and **$7.50 per 1M output tokens**. This is a reference rate only:
the repository's default model is `gemini-2.0-flash`, so do not treat these as
that model's rates.

The MockLLM calls visible in the latest trace slice recorded zero tokens. They
cannot support an estimated Gemini cost avoided. Fill this calculation only
after capturing Gemini-equivalent token counts and confirming the price for the
selected `GEMINI_MODEL`:

```text
([FILL: input tokens] / 1,000,000 x [FILL: selected model input price])
+ ([FILL: output tokens] / 1,000,000 x [FILL: selected model output price])
= [FILL: estimated USD avoided]
```

The observed MockLLM cost was $0.00; it is not a counterfactual Gemini saving.

## Trace evidence limitation

Trace records contain run ID, timestamp, step, tool, token counts, latency, and
cost, but not the input, predicted category/handoff, expected label, or message
ID. The latest 20 records are inbox-classifier and injection-sanitizer events.
Their run IDs cannot be reliably joined to individual inputs or expected
outcomes, so they do not establish concrete failures or near-misses. The
`evals/eval_results.json` file contains aggregate/per-requirement results and
injection case pass/fail summaries, but does not link those outcomes to trace
run IDs. Do not infer a failure narrative from either source alone.

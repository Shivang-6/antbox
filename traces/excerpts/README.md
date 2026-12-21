# Trace excerpts

Evaluation and API runs generate raw JSONL traces at `traces/<run_id>.jsonl`;
those runtime files are gitignored. Commit only exact, selected JSONL records
here when they support a real finding in `EVAL_REPORT.md`, and note the source
run ID in the report. Do not fabricate or alter records.

No excerpts are committed yet. The report's failure sections remain placeholders,
and the available trace records do not contain enough input and outcome context
to support a specific failure excerpt.

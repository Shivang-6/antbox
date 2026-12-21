AntBox Career Sprint - AI Engineer data pack

All names, partners, people and numbers in this pack are synthetic.
candidate_id links candidates.csv, resumes/<candidate_id>.txt and sprints.csv.
Requirements arrive in different formats on purpose. Read them all the way to the end.

Shortlist API (Python 3.11):

1. Install with `pip install -e ".[test]"`.
2. Start the mock-backed API with `uvicorn app.api:app --reload`.
3. Use `POST /shortlist` with `requirement_text` and `requirement_format`.
4. `GET /health` reports the active model backend.
5. Set `LLM_BACKEND=gemini` and `GEMINI_API_KEY` to use Gemini; install the
   `gemini` extra first. Mock mode is the default and does not require credentials.

Run focused tests with `pytest`.

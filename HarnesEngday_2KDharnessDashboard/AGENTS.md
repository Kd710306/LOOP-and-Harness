# Project guidance

## Purpose
- Build the Walmart Harness Control Room, a live dashboard over an agent with six tools and a full harness.
- All data is synthetic.

## Tooling
- Python 3.10 or later, FastAPI, uvicorn, the official `openai` package, pydantic, python-dotenv, and pytest.
- The dashboard is plain HTML, CSS, and JavaScript with no external libraries, fonts, or CDN links.

## Folders
- `app/` (backend), `web/` (dashboard), `config/`, `tests/`, `docs/`, `scripts/`, and `traces/`.

## Rules
- Never open, read, print, edit, or copy `.env`.
- Never write an API key anywhere.
- All limits and prices come from `config/harness_config.json` and are never hard-coded.
- Every tool call goes through the tool gateway in `app/gateway.py`.
- Every executed action is written to the trace.
- Tests use the mock model only.
- Keep each file under 300 lines and each function small with a docstring.

## Working style
- Do not ask questions or offer options. Make the most reasonable choice and write it to `docs/NOTES.md`.
- There is no network access: never start the server and never call OpenAI.
- After each task run `pytest -q` and show the output.
- If a package is missing, stop and print the exact `pip install` command to run.

## Definition of done
- `pytest -q` passes.
- The server starts with `python -m uvicorn app.main:app --port 8000` and the dashboard loads at `http://localhost:8000`.

# Architecture

Kept current with spec sections 4, 8 and 9 of `hackfusion4-README.md`. Filled in milestone by milestone.

## M0 (scaffold)

- `apps/api` — FastAPI app. On startup: apply `app/db/schema.sql` (idempotent), validate and load the
  three CSVs from `data/` into `categories`, `departments`, `history`.
- `apps/web` — Vite + React app with two routes `/citizen` and `/officer` (placeholders in M0).
- `docker-compose.yml` — `db` (pgvector/pgvector:pg16), `api` (:8000), `web` (:5173).

## M1 (embeddings, stats, vector search)

- `services/embeddings.py`: `paraphrase-multilingual-MiniLM-L12-v2` (quantised ONNX export) on ONNX Runtime,
  384-d, CPU, unit-normalised vectors, one text at a time. Model cache: `<repo>/models` (`HF_HOME`),
  bind-mounted into the container.
- `seed/embed_history.py`: embeds `history.complaint_text` for rows whose `embedding` is NULL; runs at API
  startup after the CSV load (first start ~25 s on CPU, later starts are no-ops).
- `services/sla_predictor.py`: `stats_from_rows` -> `category_stats` (n_resolved, median/p80 days,
  breach_rate, auto_close_rate) recomputed from `history` on every start.
- `GET /api/history?q=` now does pgvector cosine search (`embedding <=> query`) and returns `similarity`.

## M2 (intake chat)

- `services/llm.py`: the only place that calls Claude. Returns a validated Pydantic object or raises
  `LLMUnavailable`; callers route to a human with R7.
- `agents/nodes/intake.py`: conversation to `IntakeDraft`, then code-side checks (taluka, masking, questions).
- `routers/intake.py`: citizens, sessions, message, confirm. Confirm writes the ticket, status history and audit
  rows in one transaction.
- `services/identity.py` masks phones, emails and the citizen's known name; `services/audit.py` masks again.
- `apps/web/src/citizen`: language picker, chat, editable draft card, ticket number. Strings in `shared/i18n`.

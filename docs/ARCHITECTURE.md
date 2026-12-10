# Architecture

Kept current with spec sections 4, 8 and 9 of `hackfusion4-README.md`. Filled in milestone by milestone.

## M0 (scaffold)

- `apps/api` — FastAPI app. On startup: apply `app/db/schema.sql` (idempotent), validate and load the
  three CSVs from `data/` into `categories`, `departments`, `history`.
- `apps/web` — Vite + React app with two routes `/citizen` and `/officer` (placeholders in M0).
- `docker-compose.yml` — `db` (pgvector/pgvector:pg16), `api` (:8000), `web` (:5173).

## M1 (embeddings, stats, vector search)

- `services/embeddings.py`: lazy singleton `SentenceTransformer(paraphrase-multilingual-MiniLM-L12-v2)`,
  384-d, CPU, unit-normalised vectors. Model cache: `<repo>/models` (`HF_HOME`), bind-mounted into the
  container and used offline there.
- `seed/embed_history.py`: embeds `history.complaint_text` for rows whose `embedding` is NULL; runs at API
  startup after the CSV load (first start ~1 min on CPU, later starts are no-ops).
- `services/sla_predictor.py`: `stats_from_rows` -> `category_stats` (n_resolved, median/p80 days,
  breach_rate, auto_close_rate) recomputed from `history` on every start.
- `GET /api/history?q=` now does pgvector cosine search (`embedding <=> query`) and returns `similarity`.

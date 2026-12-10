# Decisions not dictated by the specification

Every entry: date, decision, reason. The spec (hackfusion4-README.md) is the source of truth; this file
only records choices the spec left open.

## 2026-12-09 (M0)

1. **Data files obtained from the organisers' URLs.** The CSVs were not present in the workspace, so they
   were downloaded from the URLs listed in spec section 3 and validated against every fact in section 3
   (row counts, column order, the five flagged categories, status/actor/priority counts, 16 talukas,
   51 localities, BOM). They are stored unchanged under `data/` with the spec's file names.
2. **`DATA_DIR` setting.** The spec's `.env.example` has no variable for the CSV folder. The API resolves
   `data/` from the repo root by default and honours an optional `DATA_DIR` environment variable
   (used by docker-compose to point at the read-only mount `/nivaran/data`). `.env.example` is kept
   byte-identical to spec section 6.
3. **Reference-data endpoints live in `routers/meta.py`.** Section 5 lists router files but does not say
   where `/api/categories`, `/api/departments`, `/api/history` and `/api/stats/categories` go. They are
   served from `meta.py` together with `/api/meta/health`.
4. **CSV column validation: missing columns reject, extra columns are ignored with a warning.** Required
   columns are exactly those listed in section 3 (set comparison, order-insensitive). Unknown extra
   columns are logged and dropped so an evaluation CSV with an added column still loads.
   Boolean columns must be the literal `True`/`False` (any other value rejects the file).
5. **Schema applied with plain `schema.sql` at startup** (option allowed by section 7), idempotent via
   `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`. No Alembic.
6. **`/api/history?q=` is a text `ILIKE` match until M1**, when it becomes vector search over the
   history embeddings (spec 11.1 and M1 acceptance).
7. **Startup fails fast if any CSV is invalid.** The loader runs in the FastAPI lifespan; a schema error
   raises and the process exits with the exact column problem printed.
8. **Frontend pins**: Vite 7, React 19, TypeScript 5.9, Tailwind 4 (`@tailwindcss/vite`),
   react-router-dom 7. Spec says "React 18 + Vite"; React 19 is the current stable and API-compatible for
   our use. Will fall back to 18 only if a library requires it.
9. **Host ports overridable in docker-compose.** `API_PORT` and `WEB_PORT` (compose-level only, not app
   settings) default to the spec's 8000 and 5173; set them in `.env` when another service already owns the
   port on the host (the dev machine runs Supabase on 8000). Container ports and `PUBLIC_API_BASE_URL`
   semantics are unchanged.
10. **Offline-capable API image build.** Container-side downloads through Docker Desktop's proxy ran at
    ~15 KB/s on the dev machine. The Dockerfile installs from `apps/api/wheels/` (Linux wheels fetched on the
    host by `scripts/download_wheels.sh`, gitignored) when present, else from PyPI. Behaviour is identical;
    only the download path changes. This also protects the venue build if the network is poor.
11. **ffmpeg install deferred to M8.** Spec section 15 needs ffmpeg for voice (M8). The apt install of
    ffmpeg (~150 Debian packages) is removed from the M0 image and will be added at M8, preferably as a
    single static binary so the image build stays network-light.

## 2026-12-09 (M1)

12. **Embedding model cache in `<repo>/models/`** (gitignored), exposed to the container as a bind mount at
    `/nivaran/models` via the standard `HF_HOME` variable, with `HF_HUB_OFFLINE=1` inside the container.
    The model is downloaded once on the host (`python -m app.seed.embed_history` or first API start on the
    host), so the compose stack never downloads at the venue. No spec variable is changed.
13. **`category_stats` denominators.** `median_days`, `p80_days`, `breach_rate` use rows with a
    `resolution_date`; `auto_close_rate` uses all rows of the category. p80 is the linear-interpolated
    percentile (numpy default convention). Categories with no resolved rows get no row; the predictor falls
    back to global stats (spec 8.7). Stats are recomputed on every start (idempotent, cheap).
14. **History embeddings are computed at API startup for rows whose `embedding` is NULL** (idempotent), and
    kept across CSV reloads. If the model cannot load, startup continues and logs the error; `history?q=`
    then returns a 503-style error rather than silently degrading to text search.
15. **`/api/history?q=` response rows carry a `similarity` field** (1 - cosine distance) so the officer UI
    can show it; other fields are unchanged.
16. **Test suite runs inside the API container too.** `pytest` and `httpx2` wheels are included in
    `apps/api/wheels/` so `docker compose exec api python -m pytest` runs the full suite against the compose
    database and the offline model. Reason: on the Windows dev host, torch 2.15 (CPU) fails to load
    `torch_cpu.dll` (WinError 126) even with the VC++ runtimes present, so model-dependent tests skip on the
    host and are verified in the container, which is the deliverable anyway.

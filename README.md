# Nivaran AI — Agentic AI for Intelligent Grievance Redressal

HackFusion 4.0 · Agentic AI Track. Multi-agent grievance redressal for Nanded district: Marathi / Hindi /
English voice and text intake, policy gate driven by the official category master, case memory (RAG),
duplicate grouping, SLA prediction, tool-driven actions, human review for sensitive or uncertain cases,
and a public Langfuse trace per ticket.

Specification: `hackfusion4-README.md` (source of truth). Decisions outside the spec: `docs/DECISIONS.md`.

## Run

```
cp .env.example .env            # fill ANTHROPIC_API_KEY, SARVAM_API_KEY (optional), LANGFUSE_* keys
docker compose up --build
curl http://localhost:8000/api/categories
```

### Run without building images (development)

Only the database runs in Docker. Git Bash, from the repo root:

```
docker compose up -d db
cd apps/api && python -m venv .venv && .venv/Scripts/python -m pip install -e ".[test,windows]"
export DATABASE_URL=postgresql+psycopg://nivaran:nivaran@localhost:5432/nivaran
export PUBLIC_API_BASE_URL=http://127.0.0.1:8010   # mock work orders are posted here
.venv/Scripts/python -m uvicorn app.main:app --port 8010
# second terminal
cd apps/web && npm install && VITE_API_PROXY_TARGET=http://127.0.0.1:8010 npx vite --port 5174
```

Tests: `python -m pytest` in `apps/api`, `npm test` in `apps/web`. No API key needed.

The README is completed at milestone M10 (see spec section 20.2).

# Architecture

How the code is organised, in the order it was built. Later sections extend earlier ones; the overview and diagrams
are in the [README](../README.md).

## M0 (scaffold)

- `apps/api` — FastAPI app. On startup: apply `app/db/schema.sql` (idempotent), validate and load the
  three CSVs from `data/` into `categories`, `departments`, `history`.
- `apps/web` — Vite + React app with two routes `/citizen` and `/officer`.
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

## M3 (classification, policy gate, officer queue)

- `agents/graph.py`: LangGraph run per ticket, started in the background when the citizen confirms:
  `classify -> policy_gate -> decide_and_act`. A node that crashes adds an error, which the gate turns into R7.
- `agents/nodes/classify.py`: LLM picks a row of the master; code rejects unknown ids and caps close calls at 0.75.
- `agents/nodes/policy_gate.py`: rules R0 to R8 in plain code, reading flags from `categories`.
- `services/status.py`: the only code that changes a status after creation; enforces spec 8.2.
- `routers/review.py`: officer queue and ticket view, behind `OFFICER_API_TOKEN`.

## M4 (tools, auto lane, tracker, officer actions)

- `tools/registry.py`: assign, status, webhook, notify, propose resolution. Each checks the actor, runs in its own
  transaction and writes an audit row. `run_assignment` is the shared sequence for the auto lane and officers.
- `tools/webhooks.py`: work-order payload and delivery to the mock receiver or n8n.
- `services/notifications.py`: static templates in three languages; email and WhatsApp are simulated by default.
- `routers/grievances.py` (citizen tracker), `routers/webhooks.py` (mock department), `routers/admin.py` (demo
  only), and actions in `routers/review.py`.

## M5 (case memory and duplicates)

- The graph is now `classify -> policy_gate -> case_memory -> dedup -> decide_and_act`.
- `agents/nodes/case_memory.py`: five nearest past cases (same category first), then an AI summary checked in code.
- `services/duplicates.py`: candidate search by category, place, 72-hour window and similarity; shared by the dedup
  node and the citizen's "similar complaints" note. `services/places.py` compares place names.
- `services/incidents.py`: links, counts, priority and incident status. `routers/incidents.py` lists them.

## M6 (observability)

- `app/observability.py`: Langfuse client, guarded so that tracing can never break a ticket; a no-op without keys.
- `agents/trace_view.py`: exactly what each step shows in the public trace.
- `services/llm.py` records each call as a generation (model, tokens, time); `tools/registry.py` records each tool.
- Audit rows written during a traced run carry its `trace_id`. `routers/traces.py` is the public list.

## M7 (SLA predictor)

- `services/sla_predictor.py`: risk formula, hotspots and `run_predictor`, started by APScheduler every
  `SLA_JOB_INTERVAL_SECONDS` (0 = off) and by `POST /api/sla/run`.
- `tools/registry.py: raise_escalation` re-checks the level under a row lock, so parallel runs escalate once.
- `routers/sla.py`: board, run, coordination case.

## M8 (dispute, why-card, voice)

- `agents/graph.py: run_dispute`: policy_gate (R6), case_memory, dedup, decide_and_act for a disputed ticket.
- `services/why_card.py`: facts from the database, AI wording checked in code, fixed text as fallback.
- `services/stt.py`: ffmpeg to 16 kHz WAV, then Sarvam or faster-whisper.
- `apps/web/src/citizen/Recorder.tsx`: microphone button, 30 seconds at most.

## M9 (officer console, red team)

- `services/redteam.py`: dry run of intake, classification and gate, then the policy check of each tool call.
- `routers/audit.py`: global audit log. `routers/review.py`: roles, contact reveal, classification and priority details.
- Officer pages: queue with filters, ticket packet, incidents, SLA board, traces, audit log, red team, category policy.

## M10 (demo and delivery)

- `app/seed/demo_tickets.py` and `demo_inputs.json`: 16 demo complaints, filed through the API.
- `scripts/e2e_demo.py`: runs the demo scenarios against a live stack and compares the results.
- `scripts/export_openapi.py`: writes `docs/openapi.json`; a test fails when it is out of date.

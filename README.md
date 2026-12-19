# Nivaran AI: agentic grievance redressal

**HackFusion 4.0, Agentic AI track.** Problem statement: [Agentic AI for Intelligent Grievance Redressal](https://hackfusion.in/problem-statement).
Team: _add names here_.

A citizen describes a problem in Marathi, Hindi or English, typed or spoken. Nivaran AI turns it into a confirmed ticket,
finds the official category, applies the district's policy as code, looks up similar past cases and groups duplicates. It
acts on routine complaints and leaves every sensitive or uncertain one to an officer. It warns before a deadline is
missed, lets the citizen dispute a fix, and records every step in an audit log and a public trace.

| | |
|---|---|
| Public traces | _add the Langfuse links here_ (one per demo scenario) |
| Demo video | _add the link here_ |
| User guide | [docs/USER_GUIDE.md](docs/USER_GUIDE.md), for citizens and officers |
| API reference | [docs/API.md](docs/API.md), [docs/openapi.json](docs/openapi.json), live at `http://localhost:8000/docs` |
| Design choices | [docs/DECISIONS.md](docs/DECISIONS.md) |

## Run it

You need Docker. The app works without any key, but then every complaint goes to an officer without a category.

```
git clone https://github.com/goresakshi2005/NivaranAI-Grievance_Redressal.git nivaran && cd nivaran
cp .env.example .env            # add your keys and change OFFICER_API_TOKEN
docker compose up --build
```

Then open http://localhost:5173/citizen and http://localhost:5173/officer. The officer pages ask for `OFFICER_API_TOKEN`.
The first start downloads a 120 MB language model and indexes the 800 past cases, which takes a minute or more.

| Setting in `.env` | Needed for |
|---|---|
| `GEMINI_API_KEY` | Understanding and classifying complaints ([get one](https://aistudio.google.com/api-keys)). Or set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Public traces |
| `SARVAM_API_KEY` | Voice input (or `STT_PROVIDER=whisper_local` for offline, see below) |
| `OFFICER_API_TOKEN` | Officer login. Change it before anyone else can open the app |
| `SENSITIVE_REVIEWER_TOKEN` | Optional second login that may reveal protected contact details |

On the Gemini free tier keep `LLM_MAX_CALLS_PER_MINUTE` below your limit, which
[AI Studio](https://aistudio.google.com/rate-limit) shows. A complaint needs 3 to 4 calls; loading the demo data needs about 60. Free-tier
content may be used by Google to improve its products, so use the paid tier for real complaints.

All other settings have working defaults and are explained in [.env.example](.env.example).

Load the demo complaints (a few minutes with the real AI), then check the three scenarios:

```
curl -X POST http://localhost:8000/api/admin/seed/demo -H "Authorization: Bearer <OFFICER_API_TOKEN>"
cd apps/api && python ../../scripts/e2e_demo.py http://localhost:8000 <OFFICER_API_TOKEN>
```

## How it works

```mermaid
flowchart LR
  C[Citizen app<br/>chat, voice, tracker] --> API[FastAPI]
  O[Officer console] --> API
  API --> G[LangGraph pipeline]
  S[Deadline check<br/>every 60 s] --> API
  G --> DB[(PostgreSQL + pgvector)]
  G --> L[Gemini or Claude]
  G --> T[Tools: assign, status,<br/>webhook, notify]
  T --> D[Mock departments]
  G --> F[Langfuse, public traces]
  API --> V[Sarvam or Whisper<br/>speech to text]
```

```mermaid
flowchart LR
  I[intake<br/>AI] -->|citizen confirms| K[classify<br/>AI]
  K --> P[policy_gate<br/>code] --> M[case_memory<br/>search + AI] --> U[dedup<br/>code] --> A{decide_and_act<br/>code}
  A -->|routine| R[assign, work order, notify]
  A -->|anything else| H[officer queue]
```

The AI extracts, classifies, summarises and explains. **Code decides** the route, status, priority and department.

### Policy rules

The gate checks every rule and keeps all that match; the first is the main reason. Flags and deadlines are read from
`data/grievance_category_master.csv`, so a policy change is a CSV edit.

| Rule | When | Effect |
|---|---|---|
| `R0_NO_CATEGORY` | No official category fits | Officer, District Grievance Coordination Cell |
| `R1_SENSITIVE` | Category marked sensitive | Officer; the AI may only send it to review |
| `R2_IDENTITY_HIDING` | Category hides identity | Officer; contact details hidden |
| `R3_AUTO_NOT_ALLOWED` | Automatic resolution not allowed | Officer |
| `R4_LOW_CONFIDENCE` | Confidence below 0.80 | Officer |
| `R5_RISK_SIGNAL` | Text mentions a risk to a person | Officer |
| `R6_DISPUTE_REOPENED` | Citizen disputed the fix | Officer, priority one level up |
| `R7_LLM_UNAVAILABLE` | Any AI call failed or was refused | Officer |
| `R8_PROMPT_INJECTION` | Text tries to instruct the system | Officer; the instruction is ignored |
| `R_AUTO_OK` | None of the above | Automatic lane |

### Responsible AI

| Requirement | Where it is enforced | Where to see it |
|---|---|---|
| Sensitive cases are never auto-closed | `services/status.py`, rule R1 | Rule chips, blocked actions in the audit log |
| The AI never rejects or closes a ticket | `services/status.py` | Red-team page |
| Policy comes from the master file | `agents/nodes/policy_gate.py` | Category policy page; a test edits the CSV |
| Uncertain cases go to a person | Rules R0, R4, R5, R7, R8 | Officer queue |
| Priority is not raw volume | `services/priority.py` | The four parts of the score on each ticket |
| Every decision is explained | `audit_log`, traces | Ticket timeline, trace, the citizen's "why" card |
| No invented facts | Fixed message templates; case ids and numbers checked in code | "AI-generated" labels |
| Privacy | `services/identity.py`, `agents/trace_view.py` | Protected tickets; traces of sensitive cases show no text |
| No complaint is dropped | Duplicates are linked, never merged | Incidents page |

### Traces

Every complaint has one Langfuse trace: intake chat, classification, gate, past cases, duplicates and tools, with the model,
tokens and timing of each AI call. `/officer/traces` lists them without a login. For sensitive or unclassified complaints the
trace shows the rules and the decision but not the text.

## Demo scenarios

| | Input | Expected |
|---|---|---|
| A | Pothole in Vazirabad, Marathi | C001, automatic lane, work order to D001, citizen confirms, `CLOSED` |
| B | Child labour near Bhokar, English | C018, rules R1, R2, R3, R5, waits for an officer, contact hidden, nothing sent |
| C | One pipeline leak, three reports in Hindi, Hinglish and Marathi | One incident, three tickets, three messages |
| C2 | Bad water in Loha, 40 hours into a 2-day deadline | Escalated to level 1 before it is late |

Step by step: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Data

The three CSV files in `data/` come from the organisers and are unchanged: `grievance_category_master` (30 categories),
`mock_grievance_history` (800 past cases) and `department_directory` (20 departments). They join on `category_id` and
`department_id`. All of it is synthetic. **No real department is contacted**: work orders go to a mock receiver in this app.

## Develop

Only the database runs in Docker. In Git Bash, from the repo root:

```
docker compose up -d db
cd apps/api && python -m venv .venv && .venv/Scripts/python -m pip install -e ".[test,windows]"
export DATABASE_URL=postgresql+psycopg://nivaran:nivaran@localhost:5432/nivaran
export PUBLIC_API_BASE_URL=http://127.0.0.1:8010   # mock work orders are posted here
.venv/Scripts/python -m uvicorn app.main:app --port 8010
# second terminal
cd apps/web && npm install && VITE_API_PROXY_TARGET=http://127.0.0.1:8010 npx vite --port 5174
```

On Linux or macOS use `.venv/bin/python` and leave out `windows`. Tests: `python -m pytest` in `apps/api` and `npm test` in
`apps/web`. They need the database but no keys, and use their own database.

Offline voice: install the `whisper` extra and set `STT_PROVIDER=whisper_local` (downloads about 0.5 GB on first use). It is not part of
the Docker image.

If Docker builds are slow, run `sh scripts/download_wheels.sh` first. If ports 8000 or 5173 are taken, set `API_PORT` and
`WEB_PORT` in `.env`.

| Folder | Contents |
|---|---|
| `apps/api/app/agents` | Pipeline, prompts, output schemas |
| `apps/api/app/tools`, `services`, `routers` | Tools, business rules, endpoints |
| `apps/web/src/citizen`, `officer` | The two apps |
| `scripts` | Demo check, duplicate calibration, API export |
| `docs` | Architecture, API, decisions, demo script |

## Known limits

- **Simulated:** departments, their completion reports, email and WhatsApp messages. Real email needs SMTP settings.
- **Demo login:** officers share one token. There are no user accounts, and citizens are recognised by their browser only.
- **Duplicates:** the similarity cut-off (0.65) was measured on 32 complaints we wrote ourselves. It misses some duplicates and
  sometimes links different problems; officers can undo a link.
- **Risk scores** are estimates from synthetic history, not predictions about real departments.
- **Public traces** of routine complaints show the AI's masked text. Phone numbers, emails and the citizen's own name are
  masked in code; another person's name is hidden only if the AI masks it.

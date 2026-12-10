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

The README is completed at milestone M10 (see spec section 20.2).

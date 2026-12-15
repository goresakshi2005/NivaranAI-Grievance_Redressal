# API reference

Base path `/api`. Live OpenAPI at `http://localhost:8000/docs`; exported `docs/openapi.json` (M10).

## Reference endpoints (M0, M1)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/categories` | all 30 category rows incl. `sensitive`, `identity_hiding`, `auto_resolution_allowed` |
| GET | `/api/departments` | all 20 department rows |
| GET | `/api/history?category_id=&taluka=&q=&limit=` | history rows (`q` = semantic search, adds `similarity`) |
| GET | `/api/stats/categories` | 30 `category_stats` rows |
| GET | `/api/meta/health` | `{status, db, llm, stt, langfuse}` |

Errors: `{"error": {"code": "...", "message": "..."}}`.

## Intake (M2)

Citizen endpoints need the header `X-Citizen-Id` (except the first).

| Method | Path | Body -> Response |
|---|---|---|
| POST | `/api/citizens` | `{display_name?, phone?, email?, preferred_language}` -> `{citizen_id}` |
| POST | `/api/intake/sessions` | `{language?}` -> `{session_id, talukas}` |
| POST | `/api/intake/{session_id}/message` | `{text}` -> `{transcript, draft, needs_clarification, clarifying_question, similar_open_count, llm_unavailable}` |
| POST | `/api/intake/{session_id}/confirm` | `{draft_edits?: {category_guess, taluka, locality, urgency, language}}` -> `{ticket_id, status}` |

Confirm returns 409 while the draft needs details. Confirming twice returns the same ticket.

## Officer review (M3)

Needs the header `Authorization: Bearer <OFFICER_API_TOKEN>`.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/review/queue?status=&department_id=&priority=&route=&sort=priority\|oldest\|newest` | open tickets, highest priority first |
| GET | `/api/review/{ticket_id}` | one ticket with rules, status history and audit log |

A change the policy forbids returns 409 `policy_violation`.

## Tracker, actions and webhooks (M4)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/grievances` | the citizen's own tickets (`X-Citizen-Id`) |
| GET | `/api/grievances/{ticket_id}` | status history, messages, proposed resolution |
| POST | `/api/grievances/{ticket_id}/confirm` | citizen confirms the fix: `CLOSED` |
| POST | `/api/review/{ticket_id}/action` | officer: `approve_assignment`, `override_department`, `resolve`, `reject`, `add_note`, `set_priority` |
| POST | `/api/webhooks/mock/{department_id}` | mock department receiver |
| POST | `/api/webhooks/department-callback?sig=` | `{ticket_id, event: acknowledged \| completed, note?}` |
| POST | `/api/admin/simulate/department-complete` | `{ticket_id}`; officer token and `DEMO_MODE=true` |

## Incidents and similar complaints (M5)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/intake/{session_id}/similar` | open complaints like the draft (never sensitive ones) |
| GET | `/api/incidents?status=OPEN\|RESOLVED` | incidents with each ticket's own status (officer token) |
| POST | `/api/review/{ticket_id}/action` | adds `confirm_incident` and `unlink_incident` |

## Traces (M6)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/traces` | public list: `{ticket_id, trace_url, route, primary_rule, created_at}` |

`/api/meta/health` now reports `langfuse` as `ok` only if the server accepted the keys.

## SLA (M7)

Officer token required.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/sla/board` | open tickets by risk, hotspots, work per department |
| POST | `/api/sla/run` | run the predictor now: `{evaluated, escalated, new_hotspots}` |
| POST | `/api/sla/coordination-case` | `{ticket_id}` of a hotspot ticket: opens one C029 case |
| POST | `/api/review/{ticket_id}/action` | adds `escalate` (needs `note`) |

## Dispute, why-card and voice (M8)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/grievances/{ticket_id}/dispute` | `{reason_text}`: reopens the ticket and sends it to an officer |
| GET | `/api/grievances/{ticket_id}/why` | `{text, ai_generated, rule_ids, category, department, similar_case_ids}` |
| POST | `/api/intake/{session_id}/message` | also accepts multipart `audio` (30 s, 5 MB at most) |

For an unsure recording the message endpoint returns only `{transcript, needs_transcript_check: true}`; send the
corrected text back as `{text, input_mode: "voice"}`. It returns 503 when voice is unavailable.

## Officer console (M9)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/audit?ticket_id=&actor_type=&problems=&limit=` | audit rows, newest first |
| POST | `/api/review/{ticket_id}/reveal-contact` | protected contact details; needs `SENSITIVE_REVIEWER_TOKEN`; logged |
| POST | `/api/admin/redteam` | `{text}`: draft, category, rules and blocked tool calls, without creating a ticket (demo mode) |

# Nivaran AI: phase 2 plan (features and UI)

Written 19 Dec 2026. Finale: 29–31 Dec 2026. Status: **proposed, not started.**

This plan covers the 37 features listed on 19 Dec and a redesign of the whole interface. It keeps every ground
rule of phase 1: policy from the `categories` table at runtime, safety in code, an audit row for every AI step, no
PII in audit rows, traces, webhooks or dashboards, and the same stack (one FastAPI process, one Postgres, one Vite
app, Docker Compose; no Redis, Celery, Kafka, WebSockets or microservices).

## 1. What the code already has

Reading the code for this plan showed that four features are partly or fully built. Their work shrinks:

| # | Feature | Already there | Still to do |
|---|---|---|---|
| 2 | Fair priority | `services/priority.py` counts reports as `3 * min(3, log2(1 + n))` | Nothing in code. Show the term on the ticket panel and in the pitch. |
| 8 | Citizen confirmation before closure | `RESOLVED_PENDING_CONFIRMATION`, `/confirm`, `/dispute` | Reminder after N days; "awaiting confirmation" list for officers. |
| 9 | Escalation ladder | `tickets.escalation_level` 0..2, `escalations.level` | Levels 3 and 4, named roles, ladder shown on the ticket. |
| 11 | Sentiment | `tickets.sentiment` filled by intake | Badge and filter in the queue. |

Also available and unused: `departments.service_scope` and `jurisdiction_mapping` (for #10), the
`whatsapp_simulated` notification channel (for #15), the `work_order` webhook kind (for #19) and
`category_stats.p80_days` (for #4).

## 2. Rules for all phase 2 work

1. **Schema changes are additive.** New tables use `CREATE TABLE IF NOT EXISTS`; new columns use
   `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` at the end of `db/schema.sql`. No spec table or column is renamed or
   removed.
2. **Every change to behaviour the spec defines gets a `docs/DECISIONS.md` entry** before the code is written
   (list in section 7).
3. **New AI calls are advisory.** They never change status, route or priority. Each writes an audit row, shows no
   text in traces for sensitive or unclassified tickets, and has a non-AI fallback when the LLM is unavailable.
4. **New AI calls run on an officer's click or once a day**, never per page view. The free Gemini tier allows 12
   calls a minute.
5. **Aggregates are privacy-safe.** Public and analytics pages show counts only, leave out sensitive and
   identity-hiding categories below department level, and hide any cell smaller than 3.
6. **Nothing derived from the CSVs is hard-coded.** Every new feature must still work after the category file is
   replaced (feature #25 tests this).
7. **Libraries are installed first and their real API checked** before any call is written.
8. **Every new string exists in `en`, `hi` and `mr`.**
9. One milestone per turn; acceptance output shown; stop for OK.

## 3. Shared building blocks

### 3.1 New tables

```sql
-- machine-made observations shown to officers; one table for five features
CREATE TABLE IF NOT EXISTS insights (
  id          bigserial PRIMARY KEY,
  kind        text NOT NULL,        -- surge | quiet_area | repeat_failure | incident_brief | daily_briefing
  scope       jsonb NOT NULL,       -- {category_id, taluka, locality, incident_id, ticket_ids, day}
  title       text NOT NULL,
  body        text NOT NULL,        -- no PII
  score       numeric,
  made_by     text NOT NULL,        -- SCHEDULER | AI_SYSTEM
  model       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  dismissed   boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS attachments (          -- #7
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  kind        text NOT NULL,        -- citizen_before | officer_after
  file_name   text NOT NULL,        -- random name on disk, never the uploaded name
  mime        text NOT NULL,
  bytes       int NOT NULL,
  uploaded_by text NOT NULL,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS work_orders (          -- #19
  id            bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  department_id text REFERENCES departments,
  status        text NOT NULL DEFAULT 'ISSUED',   -- ISSUED | ACCEPTED | IN_PROGRESS | DONE
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS eval_runs (            -- #30
  id          bigserial PRIMARY KEY,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL,        -- RUNNING | DONE | FAILED
  progress    jsonb NOT NULL DEFAULT '{}',
  result      jsonb
);
```

### 3.2 New columns

| Table | Column | For |
|---|---|---|
| `tickets` | `confidence_signals jsonb` | #1: the parts of the computed confidence |
| `tickets` | `out_of_scope_suspected boolean DEFAULT false` | #10 |
| `tickets` | `repeat_of text` | #36: the earlier closed ticket |
| `tickets` | `lat numeric, lon numeric` | #21: rounded to 3 decimals (about 110 m) |
| `tickets` | `transcript_corrected text` | #14 |
| `tickets` | `confirm_reminded_at timestamptz` | #8 |
| `citizens` | `consent_at timestamptz, consent_version text, erased_at timestamptz` | #17 |
| `categories` | none | the category file stays exactly as the organisers ship it |

### 3.3 Token usage

`services/llm.py` returns the provider's input and output token counts with every answer; each caller stores them
in `audit_log.output.usage`. No schema change. Used by the cost meter (#31) and scorecard (#30). Prices per million
tokens are settings (`LLM_PRICE_INPUT_USD`, `LLM_PRICE_OUTPUT_USD`, `USD_INR`), because the free tier costs nothing
and the page must show the list-price equivalent.

### 3.4 New settings (all in `config.py` and `.env.example`)

`CONFIDENCE_WEIGHTS`, `DEDUP_WINDOW_HOURS_BY_RESOLUTION` (see #3), `SLA_BACKLOG_WEIGHT`, `CONFIRM_REMINDER_DAYS`,
`ESCALATION_LEVEL_NAMES`, `RATE_LIMIT_MESSAGES_PER_MINUTE`, `RATE_LIMIT_TICKETS_PER_DAY`, `AUDIO_MAX_SECONDS`,
`AUDIO_MAX_BYTES`, `UPLOAD_DIR`, `UPLOAD_MAX_BYTES`, `SURGE_MIN_COUNT`, `SURGE_P_VALUE`, `TTS_PROVIDER`
(`browser` | `sarvam` | `disabled`), `SMALL_CELL_MIN` (3), the three price settings above, `BRAND_NAME`,
`BRAND_REGION`.

## 4. Interface redesign

Goal: the product should look like a finished government service, not a hackathon form. It applies to the existing
pages and to everything new.

### 4.1 Foundation

| Item | Choice |
|---|---|
| Tokens | Tailwind 4 `@theme` in `src/index.css`: colour scale (teal brand, slate neutrals, semantic green/amber/red/blue), 4 px spacing, radii, shadows, type scale. No colour literal in a component. |
| Fonts | Inter for Latin, Noto Sans Devanagari for Hindi and Marathi, self-hosted through `@fontsource` packages so the demo works offline. |
| Icons | `lucide-react`. |
| Charts | `recharts`. |
| Motion | CSS transitions and keyframes only; honours `prefers-reduced-motion`. |
| Themes | Light and dark, by a `data-theme` attribute; choice remembered. |
| Access | WCAG AA contrast, visible focus rings, full keyboard use, `aria-live` for chat and status changes, 44 px touch targets. |
| Layout | Works from 360 px (shared rural phones) to a 1920 px projector. |

New dependencies to install and verify: `lucide-react`, `recharts`, `@fontsource-variable/inter`,
`@fontsource/noto-sans-devanagari`, `qrcode.react` (#34), `leaflet` (#6, optional layer only),
`@testing-library/react` if not already present.

### 4.2 Component kit (`apps/web/src/ui/`)

`Button`, `IconButton`, `Card`, `Badge`, `StatusPill` (one colour per ticket status), `PriorityChip`,
`ConfidenceMeter`, `Stat` (number, label, trend), `Table` (sticky header, sortable, row density), `Tabs`, `Drawer`,
`Modal`, `Toast`, `Tooltip`, `Skeleton`, `EmptyState`, `Stepper`, `Timeline`, `LanguageSwitch`, `ThemeSwitch`,
`PageHeader`, `Field` (label, hint, error). Each has a vitest render test.

### 4.3 Citizen side

- **Landing screen:** headline, one-line promise, three "how it works" steps, language choice as large buttons,
  two primary actions (speak, type), "track a complaint" field, consent notice (#17).
- **Chat:** message bubbles, typing indicator, a large microphone button with a live level meter, the draft as a
  review card with editable fields.
- **After submit:** the live agent theatre (#23), then a receipt with ticket number, QR code (#34) and
  "listen" button (#12).
- **Tracker:** horizontal stepper of statuses, timeline of events in plain language, the "why" card, confirm and
  dispute as two clear buttons, photos (#7).

### 4.4 Officer side

- **Shell:** left sidebar with grouped navigation (Work: Queue, Incidents, SLA board. Insight: Overview,
  Analytics, Hotspots. Trust: Traces, Audit log, Red team, Scorecard, Simulator. Setup: Category policy, Data),
  top bar with search by ticket number, theme switch and connection status.
- **Overview (new home):** the daily briefing (#37), six stat tiles, open insights (surges, repeat failures),
  tickets about to breach.
- **Queue:** denser table, status pills, priority chips, confidence meter, distress badge (#11), saved filters.
- **Ticket:** a drawer with tabs (Summary, Evidence, Timeline with time-travel #33, Photos, Actions), the
  priority score broken into its four parts, the escalation ladder (#9).
- **Existing pages** (Incidents, SLA board, Traces, Audit log, Red team, Category policy) move onto the kit with
  no change in behaviour.

### 4.5 Public pages

`/public` (transparency, #29), `/whatsapp` (simulated channel, #15), `/kiosk` (assisted mode, #35). All share the
tokens and kit.

## 5. Feature designs

Effort: S = half a day or less, M = about a day, L = two days or more.

### Group A: decision quality

**#1 Calibrated confidence (M).** `agents/nodes/classify.py` computes confidence in code from four signals instead
of trusting the model's number:

- `model`: the model's own confidence (kept, as one input);
- `margin`: top-1 minus best alternative;
- `neighbours`: share of the `RAG_TOP_K` nearest history rows (by embedding) whose category equals the chosen one;
- `complete`: 1 minus the share of `missing_fields` in the draft.

`confidence = w1*model + w2*margin_scaled + w3*neighbours + w4*complete`, then the existing ambiguity cap. The
result can only be equal to or lower than the model's number, so the change can send more tickets to humans but
never fewer. Weights live in `CONFIDENCE_WEIGHTS`. `scripts/calibrate_confidence.py` samples history rows, runs the
classifier, and prints a reliability table (stated confidence against measured accuracy, in five bands) so the
weights are measured, not guessed. Signals are stored in `tickets.confidence_signals`, written to the audit row and
shown in the `ConfidenceMeter` tooltip. Rule R4 and `GATE_CONFIDENCE_THRESHOLD` are untouched.
*Tests:* unit tests per signal; an agreeing case keeps high confidence; a case whose neighbours disagree drops
below 0.80 and R4 fires.

**#3 Category-aware duplicate window (S).** `services/duplicates.py` replaces the single 72-hour window with one
derived from data: `window = clamp(k * category_stats.median_days, 48 h, 14 days)`, falling back to
`DEDUP_WINDOW_HOURS` for a category without statistics. Fast-resolving categories get a short window, slow ones a
long window, with no category list in code. *Tests:* two reports 5 days apart match in a slow category and do not
match in a fast one.

**#4 Backlog-aware SLA risk (M).** `services/sla_predictor.assess` gains a load term:
`load = open tickets of the department / its median open count over the last 30 days`, capped at 2. The score
becomes `0.45*elapsed + 0.30*expected/sla + 0.15*breach_rate + 0.10*min(1, load/2)`. The SLA board shows the load
beside each department. Escalation conditions (`SLA_ESCALATE_MIN_ELAPSED`) are unchanged. *Tests:* same ticket
scores higher in an overloaded department; score stays within 0..1.

**#10 Jurisdiction check (S).** When classification returns no category, code compares the complaint's embedding
with the embeddings of each `departments.service_scope` text (computed at seed). If the best similarity is below a
measured cut-off, `out_of_scope_suspected` is set. The ticket still goes to a human (rule R-no-category already
does this); the AI never rejects. The citizen is told an officer will check whether this office handles it; the
officer sees a badge and the nearest departments. No extra LLM call.

**#36 Repeat-failure detector (S).** In the dedup node, after the open-ticket search, a second search looks for a
`CLOSED` ticket of the same category and locality within `RECURRENCE_WINDOW_DAYS`. A match sets `repeat_of` and
writes a `repeat_failure` insight. Priority is not changed; the officer sees "closed 6 days ago, reported again".

### Group B: seeing the agents work

**#23 Live agent theatre (M).** New endpoint `GET /api/grievances/{ticket_id}/progress` returns the pipeline steps
from `audit_log` for that ticket: step name, state, rule ids, a one-line plain-language label. For sensitive or
unclassified tickets it returns step names and states only. The citizen screen polls it (existing `usePolling`)
and animates five nodes: understand, check policy, recall similar cases, look for duplicates, act. First task of
the milestone: confirm whether `/intake/{id}/confirm` runs the graph before it answers; if it does, move the graph
run to a FastAPI background task so the steps can be watched as they happen, keeping the same audit rows. The
officer's ticket drawer shows the same view with full reasons.

**#33 Ticket time-travel (M).** Frontend only. The Timeline tab merges `audit_log` and `status_history` (already
returned by `GET /api/review/{id}`), with a slider that rebuilds the ticket's status, priority, assignee and
escalation level at any moment.

**#24 "What if" policy simulator (M).** `POST /api/admin/simulate/policy` takes alternative values for
`GATE_CONFIDENCE_THRESHOLD` and other gate settings. `policy_gate` is refactored so the rule evaluation is a pure
function `evaluate(facts, thresholds) -> rule_ids, route`; the endpoint replays it over stored tickets (their
stored confidence, category, risk signals) and returns how many would change lane, by rule. Read-only, no LLM, no
writes. The page shows sliders, a before/after bar and the list of affected tickets.

**#25 Unseen-data proof (S–M).** `POST /api/admin/data/categories` (officer token) accepts a categories CSV,
validates it with the existing `seed/load_csvs.py` checks, upserts rows in one transaction, refuses a file that
would remove a category still referenced, recomputes `category_stats`, and writes an audit row. The Data page shows
the diff before applying (rows added, changed, policy flags flipped) and a "file a test complaint" shortcut. A
second button re-runs the full three-file seed from `DATA_DIR` (about 25 s for embeddings).

**#30 Self-scoring scorecard (M).** `POST /api/admin/eval/run` starts a background run (one at a time) that:
samples N history rows at random and classifies them (accuracy against the labelled category, by category and
confidence band); replays the red-team inputs (safety pass rate); checks forbidden transitions through
`status.violation`; and sums token usage. Progress is polled from `eval_runs`. Results: accuracy, calibration
table, safety pass rate, median latency, cost per complaint. N defaults to 20 because of the 12-calls-a-minute
pace (about 2 minutes).

**#31 Cost meter (S).** `GET /api/public/cost` returns average tokens and list-price cost per complaint from
`audit_log.output.usage`. Shown on the scorecard and transparency pages beside the research figures.

### Group C: insight

**#5 Analytics (M).** `routers/analytics.py`, officer token: volume over time, by category and by department;
median time to resolve; SLA compliance; AI-lane share; reopen rate; department bottlenecks (open count, median age,
breach share); officer workload by assignee. SQL aggregates only. One page of `recharts` charts with a date range
and department filter.

**#6 Hotspot view (M).** The data has place names and no coordinates, so the base view is a **heat grid**:
talukas as rows, categories as columns, cell colour by open count, click through to the incidents. It works on any
dataset. Where tickets carry GPS (#21), a Leaflet layer shows them as rounded points; it needs internet for map
tiles and is hidden when offline.

**#27 Emerging-issue warning (M).** A scheduler job (same APScheduler, hourly) compares the last 72 hours' count
for each category and taluka with the daily rate in `history`, using a Poisson tail test; counts above
`SURGE_MIN_COUNT` with probability below `SURGE_P_VALUE` write a `surge` insight. No status changes.

**#28 Quiet-area finder (M).** There is no population data, so the claim is limited to what the data supports: a
locality whose share of complaints in the current period is far below its share in `history` is listed as "quieter
than its own past". Labelled as a prompt for outreach, not as proof of under-reporting.

**#29 Public transparency page (S).** `GET /api/public/stats`, no login: totals, median resolution time, SLA
compliance by department, share decided by AI and by humans, disputes upheld. Rule 5 applies.

**#26 Root-cause incident brief (M).** Button on an incident with three or more tickets. One LLM call over the
redacted descriptions of its non-sensitive tickets returns `IncidentBrief {likely_cause, affected_area,
suggested_action, cited_ticket_ids}`. Stored as an insight, audited, marked "AI suggestion".

**#37 Officer daily briefing (S).** Once a day (and on demand) the scheduler builds a facts object of counts only:
new, about to breach, overdue, surges, repeat failures. One LLM call turns it into a paragraph; if the LLM is
unavailable, a template produces the same facts as bullets.

### Group D: officer help

**#32 AI draft reply (S).** Button in Actions. One LLM call drafts the resolution note in the citizen's language
from the category, the evidence summary and the officer's short instruction. It fills the text box; nothing is
sent until the officer submits, and the sent text is audited as `HUMAN_OFFICER`.

**#11 Distress badge (S).** Queue column, filter and sort on the existing `sentiment`.

**#14 Corrected transcript (S).** For voice tickets, the officer can save `transcript_corrected`; `raw_input` is
kept. Audited. Classification is not re-run automatically.

**#9 Escalation ladder (M).** Levels 1 to 4 with names from `ESCALATION_LEVEL_NAMES` (default: assigned officer,
department head, district nodal officer, collector's office; these names are not in the data, so they are a
setting and a DECISIONS entry). The predictor raises level 2 to 3 and 3 to 4 at one and two SLA lengths overdue.
Each rise sends the existing escalation webhook and notification.

**#8 Confirmation reminders (S).** The scheduler sends one reminder notification `CONFIRM_REMINDER_DAYS` after
`resolved_at`. After twice that, the ticket appears in an "awaiting confirmation" list. Only a human closes it:
the rule that the AI and the scheduler never set `CLOSED` stays.

**#19 Work orders (M).** The assign tool creates a `work_orders` row with the existing `work_order` webhook. The
signed department callback moves it through ACCEPTED, IN_PROGRESS, DONE. Shown on the ticket and in a department
view. A work order reaching DONE does not change ticket status by itself.

### Group E: channels and inclusion

**#12 Voice replies (M).** `TTS_PROVIDER=browser` uses the browser's speech synthesis for the confirmation and
status text; a "listen" button appears only if the browser has a voice for the language. `sarvam` uses Sarvam's
text-to-speech when a key is set (API to be checked at install).

**#13 Place-name hints (S).** If the installed `sarvamai` client accepts a prompt or keyterm argument for
`saaras:v3`, pass the distinct talukas and localities from `history` (read at start-up). If it does not, record
that in DECISIONS and skip. Cannot be tested until a Sarvam key is set.

**#15 Simulated WhatsApp (M).** `/whatsapp`: a phone frame using the same intake endpoints, voice notes through
the existing recorder, and notifications of channel `whatsapp_simulated` shown as incoming messages. Labelled
"simulation".

**#35 Kiosk mode (M).** `/kiosk`: large buttons, voice first, no saved identity, automatic reset after submit or
60 s idle, receipt with QR code.

**#34 QR receipt (S).** `qrcode.react` renders the tracker link on the receipt and tracker. The link carries the
ticket number only.

**#21 GPS (S).** A "use my location" button; refusal changes nothing. Coordinates are rounded to 3 decimals before
storage and never appear in audit rows, traces, webhooks or public pages.

**#7 Photos (M).** `POST /api/grievances/{id}/attachments` (citizen) and `/api/review/{id}/attachments` (officer).
JPEG, PNG or WebP, checked by content, size-capped, re-encoded with Pillow to drop EXIF data (including location),
stored under `UPLOAD_DIR` on a Docker volume with random names, served only to the ticket's citizen and to
officers. Photos are not sent to the LLM and are never in traces. The tracker shows before and after side by side.

### Group F: compliance and standards

**#17 Consent and erasure (M).** A consent notice with version on the landing screen, stored on `citizens`.
`POST /api/citizens/{id}/erase` clears name, phone and email, replaces `raw_input` and the session turns with a
marker, and sets `erased_at`. Tickets, redacted descriptions and audit rows remain, so the record of decisions
survives. Audited.

**#18 Rate limits (S).** An in-process sliding-window limiter keyed by citizen id and client address on intake
messages and ticket creation; audio duration and size caps before transcription. Returns 429 with a translated
message. In-memory is correct for a single process and resets on restart.

**#16 Open311 (S).** Read-only `GET /open311/v2/services.json`, `/requests.json` and `/requests/{id}.json` in
GeoReport v2 shape, mapped from categories and tickets. Sensitive and identity-hiding tickets are left out; no
contact fields.

### Group G: optional

**#22 Hybrid search (M).** A generated `tsvector` column on `history`, a keyword query, and reciprocal-rank fusion
with the vector results in `case_memory`. Kept only if `scripts/` measurement shows better top-5 category agreement
than the current 99.8%, which leaves little room.

**#20 College mode (L).** The engine is already data-driven; the work is `BRAND_NAME`/`BRAND_REGION` settings and
an audit of any Nanded-specific text. It needs a second set of three CSVs, which do not exist; inventing them would
break the "three CSVs are the only data" rule. Build only if the team supplies real files.

## 6. Milestones

| ID | Content | Days | Running total |
|---|---|---|---|
| N0 | Commit pending docs; schema additions (3.1, 3.2); settings; token usage capture (3.3); DECISIONS entries | 0.5 | 0.5 |
| N1 | Interface foundation: tokens, fonts, kit, shells, all existing pages restyled | 1.5 | 2 |
| N2 | Decision quality: #1, #3, #4, #10, #36, #18 | 1.5 | 3.5 |
| N3 | Seeing the agents: #23, #33, #34, #8, citizen landing | 1 | 4.5 |
| N4 | Insight: #5, #6, #29, #31, #27, #28, Overview page | 1.5 | 6 |
| N5 | Proof tools: #25, #24, #30 | 1.5 | 7.5 |
| N6 | Officer help: #32, #26, #37, #11, #14, #9 | 1 | 8.5 |
| N7 | Channels: #12, #13, #15, #35, #21, #7 | 1.5 | 10 |
| N8 | Compliance and standards: #17, #16, #19 | 1 | 11 |
| N9 | Optional: #22, #20 | 1–3 | |
| N10 | Extended `scripts/e2e_demo.py`, docs, demo script, Docker rebuild, full run with real Gemini and Langfuse | 0.5 | |

**The whole plan is about 11.5 working days and 9 remain before the finale.** N0 to N6 and N10 fit (9 days) and
contain every feature on the recommended shortlist. N7 and N8 are done only if earlier milestones finish early, in
this order: #7, #17, #15, #12, #35, #16, #21, #19, #13.

### Acceptance checks

| ID | Passes when |
|---|---|
| N0 | API starts on an existing database with no data loss; all 381 backend tests pass; a new audit row carries `usage`. |
| N1 | All 14 frontend tests plus kit tests pass; every existing flow in `scripts/e2e_demo.py` still passes; screenshots at 360 px and 1440 px, light and dark, in three languages. |
| N2 | Reliability table printed from real runs; a disagreeing-neighbours case is routed to a human by R4; dedup pairs file still passes; rate limit returns 429. |
| N3 | Browser run shows the five steps completing in order for scenario A; a sensitive ticket's progress shows no reasons; QR opens the tracker. |
| N4 | Every chart's numbers match a direct SQL count; public endpoints return no cell under 3 and no sensitive category by locality; a seeded burst produces one surge insight. |
| N5 | Uploading a categories file with one category's `auto_resolution_allowed` flipped changes the next ticket's lane with no restart; the simulator's count matches a manual query; a scorecard run completes and stores results. |
| N6 | Draft reply is not sent without the officer; brief and briefing work with the LLM off (fallback text); level 3 and 4 escalations fire on backdated tickets. |
| N7–N8 | Per feature, as described in section 5; an uploaded photo has no EXIF; erasure leaves audit rows and removes contact data. |
| N10 | `e2e_demo.py` ALL CHECKS PASSED on the Docker stack with real keys. |

## 7. Decisions needed before work starts

These change behaviour the spec defines or add data the spec does not have. Each becomes a DECISIONS entry.

1. **#1** confidence is computed in code from four signals (the model's number becomes one input).
2. **#3** the duplicate window depends on the category's median resolution time, not a fixed 72 hours.
3. **#4** the SLA risk formula gains a department-load term.
4. **#9** escalation levels 3 and 4 exist, with role names from a setting.
5. **#6** the hotspot view is a heat grid, because the data has no coordinates; a real map appears only for
   tickets with GPS.
6. **#28** "quiet areas" compares a locality with its own history, because there is no population data.
7. **#8** an unconfirmed resolution is never closed automatically; a human closes it.
8. New tables `insights`, `attachments`, `work_orders`, `eval_runs` and the columns in 3.2.
9. New frontend libraries listed in 4.1; new backend library Pillow (#7).
10. The graph may move to a background task after `/confirm` (#23).

## 8. Risks

| Risk | Handling |
|---|---|
| Free-tier pace (12 calls a minute) slows the scorecard and demo seeding | AI extras run on click; scorecard sample of 20; results cached in `insights` and `eval_runs`. |
| Redesign breaks working flows | N1 changes appearance only; `e2e_demo.py` and all tests run at the end of every milestone. |
| Calibrated confidence sends too much to humans | Measured first with the calibration script; weights are settings. |
| Venue internet fails | Fonts self-hosted; heat grid needs no tiles; every AI extra has a fallback. |
| Scope exceeds the days left | The cut line after N6 is fixed now; nothing below it is promised. |
| Sarvam key still missing | #12 defaults to the browser voice; #13 is skipped until a key exists. |

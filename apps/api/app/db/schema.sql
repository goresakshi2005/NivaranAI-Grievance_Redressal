-- Nivaran AI database schema (spec section 7). Idempotent: applied on every API start.
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. reference tables loaded from CSV (IDs unchanged)
CREATE TABLE IF NOT EXISTS categories (
  category_id              text PRIMARY KEY,         -- C001..C030
  category                 text NOT NULL,
  subcategory              text NOT NULL,
  responsible_department_id text NOT NULL,
  responsible_department   text NOT NULL,
  default_assignee         text NOT NULL,
  sla_days                 int  NOT NULL,
  sensitive                boolean NOT NULL,
  identity_hiding          boolean NOT NULL,
  default_priority         text NOT NULL CHECK (default_priority IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  auto_resolution_allowed  boolean NOT NULL,
  policy_note              text NOT NULL
);

CREATE TABLE IF NOT EXISTS departments (
  department_id        text PRIMARY KEY,             -- D001..D020
  department_name      text NOT NULL,
  service_scope        text NOT NULL,
  jurisdiction_type    text NOT NULL,
  jurisdiction_mapping text NOT NULL,
  contact_email_demo   text NOT NULL,
  contact_channel      text NOT NULL,
  mock_webhook_id      text NOT NULL,
  is_real_contact      boolean NOT NULL,
  notes                text
);

CREATE TABLE IF NOT EXISTS history (
  grievance_id            text PRIMARY KEY,          -- GRV-00001..GRV-00800
  complaint_text          text NOT NULL,
  category_id             text NOT NULL REFERENCES categories,
  category                text, subcategory text,
  department_id           text NOT NULL REFERENCES departments,
  broad_location_taluka   text NOT NULL,
  broad_location_locality text NOT NULL,
  submission_date         date NOT NULL,
  resolution_date         date,
  status                  text NOT NULL,
  resolution_text         text,
  citizen_feedback        text,
  priority                text,
  sla_days                int,
  sensitive               boolean,
  identity_hiding         boolean,
  resolution_actor        text,
  ai_auto_closed          boolean,
  data_origin             text,
  embedding               vector(384)
);
CREATE INDEX IF NOT EXISTS history_embedding_idx ON history USING hnsw (embedding vector_cosine_ops);

-- 2. statistics computed at seed time (section 8.7)
CREATE TABLE IF NOT EXISTS category_stats (
  category_id   text PRIMARY KEY REFERENCES categories,
  n_resolved    int NOT NULL,
  median_days   numeric NOT NULL,
  p80_days      numeric NOT NULL,
  breach_rate   numeric NOT NULL,     -- share of resolved rows whose duration > sla_days
  auto_close_rate numeric NOT NULL    -- share with ai_auto_closed = true
);

-- 3. operational tables
CREATE TABLE IF NOT EXISTS citizens (
  citizen_id   uuid PRIMARY KEY,
  display_name text,
  phone        text,
  email        text,
  preferred_language text NOT NULL DEFAULT 'en',    -- en | hi | mr
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS ticket_id_seq;         -- NVR-000001 ... (spec 8.1)

CREATE TABLE IF NOT EXISTS tickets (
  ticket_id          text PRIMARY KEY,              -- NVR-000001 ...
  citizen_id         uuid REFERENCES citizens,
  language           text NOT NULL,                 -- en | hi | mr (detected)
  input_mode         text NOT NULL,                 -- text | voice
  raw_input          text NOT NULL,                 -- original transcript or text
  description_en     text NOT NULL,                 -- normalised English
  description_redacted text NOT NULL,               -- PII-masked version shown in logs/traces
  draft              jsonb NOT NULL,                -- the confirmed IntakeDraft (section 9.3)
  category_id        text REFERENCES categories,    -- null only if classification failed
  classification_confidence numeric,
  route              text NOT NULL CHECK (route IN ('auto','human')),
  gate_rule_ids      text[] NOT NULL,               -- all rules that fired, first = primary
  status             text NOT NULL,                 -- section 8.2
  priority_label     text NOT NULL,
  priority_score     numeric NOT NULL,
  sentiment          text NOT NULL,                 -- calm | frustrated | angry | distressed
  urgency            text NOT NULL,                 -- low | medium | high
  taluka             text,
  locality           text,
  department_id      text REFERENCES departments,
  assignee           text,
  incident_id        uuid,
  sla_days           int,
  due_at             timestamptz,
  sla_risk_score     numeric,
  escalation_level   int NOT NULL DEFAULT 0,
  identity_protected boolean NOT NULL DEFAULT false,
  embedding          vector(384),
  langfuse_trace_id  text,
  langfuse_trace_url text,
  resolution_text    text,
  resolved_at        timestamptz,
  closed_at          timestamptz,
  dispute_count      int NOT NULL DEFAULT 0,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tickets_embedding_idx ON tickets USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS tickets_open_idx ON tickets (category_id, taluka, created_at) WHERE status NOT IN ('CLOSED','REJECTED');

CREATE TABLE IF NOT EXISTS incidents (
  incident_id   uuid PRIMARY KEY,
  category_id   text NOT NULL REFERENCES categories,
  taluka        text,
  locality      text,
  title         text NOT NULL,
  first_seen_at timestamptz NOT NULL,
  last_seen_at  timestamptz NOT NULL,
  ticket_count  int NOT NULL DEFAULT 1,
  status        text NOT NULL DEFAULT 'OPEN',        -- OPEN | RESOLVED
  confirmed_by_officer boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS incident_links (
  incident_id  uuid REFERENCES incidents,
  ticket_id    text REFERENCES tickets,
  similarity   numeric,
  linked_by    text NOT NULL,                        -- AI_SYSTEM | officer id
  linked_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (incident_id, ticket_id)
);

CREATE TABLE IF NOT EXISTS audit_log (                             -- section 10.3
  audit_id      bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  ts            timestamptz NOT NULL DEFAULT now(),
  actor_type    text NOT NULL CHECK (actor_type IN ('AI_SYSTEM','HUMAN_OFFICER','CITIZEN','SCHEDULER')),
  actor_id      text NOT NULL,                       -- agent/node name, officer id, citizen id
  model         text,                                -- LLM model id when an LLM was used
  step          text NOT NULL,                       -- intake | classify | policy_gate | case_memory | dedup | decide | tool:<name> | officer:<action> | citizen:<action> | sla
  action        text NOT NULL,                       -- short verb phrase
  input_summary text,
  output        jsonb,
  confidence    numeric,
  rule_id       text,
  retrieved_case_ids text[],
  affected_record text,                              -- e.g. tickets/NVR-000012
  reason        text NOT NULL,                       -- one or two sentences, no PII
  trace_id      text
);
CREATE INDEX IF NOT EXISTS audit_ticket_idx ON audit_log (ticket_id, ts);

CREATE TABLE IF NOT EXISTS status_history (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  from_status text, to_status text NOT NULL,
  actor_type  text NOT NULL, actor_id text NOT NULL,
  note        text,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS notifications (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  channel     text NOT NULL,                         -- app | email_simulated | whatsapp_simulated | email
  language    text NOT NULL,
  template_id text NOT NULL,
  message     text NOT NULL,
  delivered   boolean NOT NULL DEFAULT true,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
  id            bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  department_id text REFERENCES departments,
  mock_webhook_id text NOT NULL,
  kind          text NOT NULL,                       -- work_order | escalation | status_update
  payload       jsonb NOT NULL,
  target_url    text NOT NULL,
  response_code int,
  ts            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS escalations (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  kind        text NOT NULL,                         -- sla_risk | recurrence | dispute | officer
  risk_score  numeric,
  reason      text NOT NULL,
  level       int NOT NULL,
  acknowledged boolean NOT NULL DEFAULT false,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS disputes (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  reason_text text NOT NULL,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS intake_sessions (                       -- pre-ticket chat state
  session_id   uuid PRIMARY KEY,
  citizen_id   uuid,
  language     text,
  turns        jsonb NOT NULL DEFAULT '[]',          -- [{role, text, ts}]
  draft        jsonb,                                -- latest IntakeDraft
  created_at   timestamptz NOT NULL DEFAULT now()
);

-- 4. phase 2 additions (docs/FEATURE_PLAN.md, docs/DECISIONS.md #97). Nothing above is renamed or removed.
CREATE TABLE IF NOT EXISTS insights (                              -- machine-made observations for officers
  id          bigserial PRIMARY KEY,
  kind        text NOT NULL,                         -- surge | quiet_area | repeat_failure | incident_brief | daily_briefing
  scope       jsonb NOT NULL,                        -- {category_id, taluka, locality, incident_id, ticket_ids, day}
  title       text NOT NULL,
  body        text NOT NULL,                         -- no PII
  score       numeric,
  made_by     text NOT NULL,                         -- SCHEDULER | AI_SYSTEM
  model       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  dismissed   boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS insights_kind_idx ON insights (kind, created_at);

CREATE TABLE IF NOT EXISTS attachments (
  id          bigserial PRIMARY KEY,
  ticket_id   text REFERENCES tickets,
  kind        text NOT NULL,                         -- citizen_before | officer_after
  file_name   text NOT NULL,                         -- random name on disk, never the uploaded name
  mime        text NOT NULL,
  bytes       int NOT NULL,
  uploaded_by text NOT NULL,
  ts          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS work_orders (
  id            bigserial PRIMARY KEY,
  ticket_id     text REFERENCES tickets,
  department_id text REFERENCES departments,
  status        text NOT NULL DEFAULT 'ISSUED',      -- ISSUED | ACCEPTED | IN_PROGRESS | DONE
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS eval_runs (
  id          bigserial PRIMARY KEY,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status      text NOT NULL,                         -- RUNNING | DONE | FAILED
  progress    jsonb NOT NULL DEFAULT '{}',
  result      jsonb
);

ALTER TABLE tickets ADD COLUMN IF NOT EXISTS confidence_signals     jsonb;      -- the parts of the computed confidence
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS out_of_scope_suspected boolean NOT NULL DEFAULT false;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS repeat_of              text;       -- an earlier closed ticket for the same problem
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS lat                    numeric;    -- rounded to 3 decimals; never logged or traced
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS lon                    numeric;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS transcript_corrected   text;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS confirm_reminded_at    timestamptz;
ALTER TABLE citizens ADD COLUMN IF NOT EXISTS consent_at      timestamptz;
ALTER TABLE citizens ADD COLUMN IF NOT EXISTS consent_version text;
ALTER TABLE citizens ADD COLUMN IF NOT EXISTS erased_at       timestamptz;

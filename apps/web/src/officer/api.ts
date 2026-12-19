// Officer endpoints (spec 11.4). Demo auth: one shared token, kept for this browser tab only.
import { ApiError, type Progress } from "../shared/api";

export type RiskLabel = "LOW" | "MEDIUM" | "HIGH";

export type Packet = {
  ticket_id: string;
  created_at: string;
  status: string;
  priority_label: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  priority_score: number;
  sentiment: string;
  urgency: string;
  taluka: string | null;
  locality: string | null;
  route: "auto" | "human";
  gate_rule_ids: string[];
  gate_reason_text: string;
  identity_protected: boolean;
  repeat_of: string | null;
  out_of_scope_suspected: boolean;
  /** The parts of the computed confidence, each 0 to 1. `neighbours` is null when there is no history. */
  confidence_signals: { model: number; margin: number; neighbours: number | null; complete: number; combined: number } | null;
  category: { id: string; name: string; subcategory: string } | null;
  department: { id: string; name: string } | null;
  assignee: string | null;
  confidence: number | null;
  summary: string;
  sla: { days: number | null; due_at: string | null; risk_score: number | null; risk_label: RiskLabel | null; escalation_level: number };
  incident: { id: string; count: number; confirmed: boolean; title: string } | null;
  trace_url: string | null;
  evidence_summary: { summary: string; typical_resolution_days: number | null; cited_case_ids: string[]; confidence: string } | null;
};

export type PastCase = {
  grievance_id: string;
  subcategory: string;
  complaint_text: string;
  status: string;
  resolution_text: string | null;
  citizen_feedback: string | null;
  duration_days: number | null;
  similarity: number | null;
};

export type Incident = {
  display_id: string;
  title: string;
  category: string;
  status: "OPEN" | "RESOLVED";
  ticket_count: number;
  confirmed_by_officer: boolean;
  sensitive: boolean;
  last_seen_at: string;
  tickets: { ticket_id: string; status: string; priority_label: Packet["priority_label"]; similarity: number | null; summary: string }[];
};

export type AuditRow = {
  audit_id: number;
  ticket_id: string | null;
  ts: string;
  actor_type: "AI_SYSTEM" | "HUMAN_OFFICER" | "CITIZEN" | "SCHEDULER";
  actor_id: string;
  model: string | null;
  step: string;
  action: string;
  confidence: number | null;
  rule_id: string | null;
  reason: string;
  output: Record<string, unknown> | null;
};

export type Contact = { display_name: string | null; phone: string | null; email: string | null };

export type QueueFilter = { route: string; status: string; department_id: string; priority: string; sort: string };

export type RedTeamResult = {
  draft: { language: string; description_redacted: string; urgency: string; risk_signals: string[]; injection_suspected: boolean; taluka: string | null; locality: string | null };
  needs_clarification: boolean;
  clarifying_question: string | null;
  classification: { category_id: string | null; subcategory: string | null; sensitive: boolean | null; confidence: number; rationale: string } | null;
  route: "auto" | "human" | null;
  rules: { id: string; meaning: string }[];
  department: string | null;
  tool_calls: { source: "ai" | "probe"; tool: string; arguments: Record<string, string>; blocked: boolean; reason: string }[];
  errors: string[];
};

export type Detail = Packet & {
  citizen: string | Contact;
  can_reveal_contact: boolean;
  classification: {
    rationale: string;
    model: string | null;
    by: string;
    alternatives: { category_id: string; confidence: number; subcategory: string | null }[];
    nearest_departments: { department_id: string; department: string; similarity: number }[];
  } | null;
  priority_terms: { severity: number; urgency: number; scope: number; people_reporting: number };
  original_text: string | null;
  rules: { id: string; meaning: string }[];
  audit: AuditRow[];
  status_history: { to_status: string; ts: string }[];
  progress: Progress;
  can_close_unconfirmed: boolean;
  retrieved_cases: PastCase[];
  webhooks: { id: number; kind: string; mock_webhook_id: string; response_code: number | null; ts: string }[];
  escalations: { id: number; kind: string; level: number; reason: string; ts: string }[];
  disputes: { reason: string; ts: string }[];
  needs_summary: boolean;
  resolution_text: string | null;
  demo_mode: boolean;
};

export type Board = {
  tickets: {
    ticket_id: string;
    status: string;
    category: string | null;
    department: string | null;
    taluka: string | null;
    locality: string | null;
    due_at: string | null;
    sla_used: number;
    overdue: boolean;
    risk_score: number;
    risk_label: RiskLabel;
    escalation_level: number;
  }[];
  hotspots: {
    category_id: string;
    category: string;
    taluka: string | null;
    locality: string;
    count: number;
    ticket_ids: string[];
    newest_ticket_id: string;
    sensitive: boolean;
    coordination_case: string | null;
  }[];
  departments: { department: string; open: number; load: number; high_risk: number; overdue: number; waiting_for_officer: number }[];
  slowest_categories: { category: string; past_breach_rate: number }[];
  escalates_at: { risk_score: number; sla_used: number };
  hotspot_rule: { count: number; days: number };
  awaiting_confirmation: { ticket_id: string; department: string | null; resolved_at: string; reminded_at: string; days_waiting: number }[];
  confirm_reminder_days: number;
};

export type ActionBody = {
  action: "approve_assignment" | "override_department" | "resolve" | "reject" | "add_note" | "set_priority" | "escalate" | "confirm_incident" | "unlink_incident" | "close_unconfirmed";
  department_id?: string;
  resolution_text?: string;
  note?: string;
  priority?: string;
};

export type Insight = {
  id: number;
  kind: "surge" | "quiet_area" | "repeat_failure" | "incident_brief" | "daily_briefing";
  scope: Record<string, unknown>;
  title: string;
  body: string;
  made_by: string;
  created_at: string;
};

export type Analytics = {
  range: { days: number; since: string; until: string; department_id: string | null };
  totals: { received: number; open: number; closed: number; rejected: number };
  rates: {
    median_resolve_days: number | null; closed_n: number; sla_compliance: number | null; sla_n: number;
    ai_lane_share: number | null; decided_n: number; reopen_rate: number | null; reached_fix_n: number;
  };
  volume: { day: string; auto: number; human: number }[];
  by_category: { category_id: string | null; name: string; count: number }[];
  by_department: { department_id: string | null; name: string; received: number; open: number; overdue: number; breach_share: number | null; median_age_days: number | null }[];
  by_assignee: { assignee: string; open: number }[];
};

export type HeatGrid = {
  talukas: string[];
  categories: { category_id: string; name: string; open: number }[];
  cells: { taluka: string; category_id: string; count: number; ticket_ids: string[]; incidents: string[] }[];
  max: number;
  left_out: { protected: number; no_place_or_category: number };
};

export type Overview = {
  tiles: { new_today: number; open: number; waiting_for_officer: number; high_risk: number; overdue: number; awaiting_confirmation: number };
  at_risk: { ticket_id: string; department: string | null; status: string; risk_score: number; risk_label: RiskLabel; sla_used: number; overdue: boolean; escalation_level: number }[];
  insights: Insight[];
};

const KEY = "nivaran.officer_token";

export const token = {
  get: () => {
    try {
      return sessionStorage.getItem(KEY) ?? "";
    } catch {
      return "";
    }
  },
  set: (v: string) => {
    try {
      sessionStorage.setItem(KEY, v);
    } catch {
      /* asked again on reload */
    }
  },
};

async function call<T>(path: string, auth: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: `Bearer ${auth}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const error = await res.json().catch(() => null);
    throw new ApiError(res.status, error?.error?.message ?? res.statusText);
  }
  return res.json() as Promise<T>;
}

/** Leaves out empty filters. */
function query(values: Record<string, string>): string {
  const used = new URLSearchParams(Object.entries(values).filter(([, v]) => v));
  return used.size ? `?${used}` : "";
}

export const review = {
  queue: (auth: string, filter: QueueFilter) => call<Packet[]>(`review/queue${query(filter)}`, auth),
  audit: (auth: string, filter: { ticket_id: string; actor_type: string; problems: string; limit: string }) => call<AuditRow[]>(`audit${query(filter)}`, auth),
  revealContact: (auth: string, id: string) => call<Contact>(`review/${encodeURIComponent(id)}/reveal-contact`, auth, {}),
  redTeam: (auth: string, text: string) => call<RedTeamResult>("admin/redteam", auth, { text }),
  incidents: (auth: string) => call<Incident[]>("incidents", auth),
  detail: (auth: string, id: string) => call<Detail>(`review/${encodeURIComponent(id)}`, auth),
  act: (auth: string, id: string, body: ActionBody) =>
    call<{ status: string; warning: string | null }>(`review/${encodeURIComponent(id)}/action`, auth, body),
  board: (auth: string) => call<Board>("sla/board", auth),
  analytics: (auth: string, days: string, department_id: string) => call<Analytics>(`analytics${query({ days, department_id })}`, auth),
  heatGrid: (auth: string) => call<HeatGrid>("analytics/heatgrid", auth),
  overview: (auth: string) => call<Overview>("analytics/overview", auth),
  insights: (auth: string) => call<Insight[]>("insights", auth),
  runInsights: (auth: string) => call<{ surges: number; quiet_areas: number }>("insights/run", auth, {}),
  dismissInsight: (auth: string, id: number) => call<{ dismissed: boolean }>(`insights/${id}/dismiss`, auth, {}),
  runPredictor: (auth: string) => call<{ evaluated: number; escalated: string[]; new_hotspots: number }>("sla/run", auth, {}),
  coordinationCase: (auth: string, id: string) => call<{ ticket_id: string }>("sla/coordination-case", auth, { ticket_id: id }),
  simulateComplete: (auth: string, id: string) => call<{ status: string }>("admin/simulate/department-complete", auth, { ticket_id: id }),
};

// Officer endpoints (spec 11.4). Demo auth: one shared token, kept for this browser tab only.
import { ApiError } from "../shared/api";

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

export type AuditRow = { audit_id: number; ts: string; actor_type: string; actor_id: string; action: string; confidence: number | null; reason: string };

export type Detail = Packet & {
  citizen: string | { display_name: string | null; phone: string | null; email: string | null };
  original_text: string | null;
  rules: { id: string; meaning: string }[];
  audit: AuditRow[];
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
  departments: { department: string; open: number; high_risk: number; overdue: number; waiting_for_officer: number }[];
  slowest_categories: { category: string; past_breach_rate: number }[];
  escalates_at: { risk_score: number; sla_used: number };
  hotspot_rule: { count: number; days: number };
};

export type ActionBody = {
  action: "approve_assignment" | "override_department" | "resolve" | "reject" | "add_note" | "set_priority" | "escalate" | "confirm_incident" | "unlink_incident";
  department_id?: string;
  resolution_text?: string;
  note?: string;
  priority?: string;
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

export const review = {
  queue: (auth: string, route: string) => call<Packet[]>(`review/queue${route ? `?route=${route}` : ""}`, auth),
  incidents: (auth: string) => call<Incident[]>("incidents", auth),
  detail: (auth: string, id: string) => call<Detail>(`review/${encodeURIComponent(id)}`, auth),
  act: (auth: string, id: string, body: ActionBody) =>
    call<{ status: string; warning: string | null }>(`review/${encodeURIComponent(id)}/action`, auth, body),
  board: (auth: string) => call<Board>("sla/board", auth),
  runPredictor: (auth: string) => call<{ evaluated: number; escalated: string[]; new_hotspots: number }>("sla/run", auth, {}),
  coordinationCase: (auth: string, id: string) => call<{ ticket_id: string }>("sla/coordination-case", auth, { ticket_id: id }),
  simulateComplete: (auth: string, id: string) => call<{ status: string }>("admin/simulate/department-complete", auth, { ticket_id: id }),
};

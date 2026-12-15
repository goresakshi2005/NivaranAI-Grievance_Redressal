// Officer endpoints (spec 11.4). Demo auth: one shared token, kept for this browser tab only.
import { ApiError } from "../shared/api";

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
  sla: { days: number | null; due_at: string | null };
};

export type AuditRow = { audit_id: number; ts: string; actor_type: string; actor_id: string; action: string; confidence: number | null; reason: string };

export type Detail = Packet & {
  citizen: string | { display_name: string | null; phone: string | null; email: string | null };
  original_text: string | null;
  rules: { id: string; meaning: string }[];
  audit: AuditRow[];
  webhooks: { id: number; kind: string; mock_webhook_id: string; response_code: number | null; ts: string }[];
  needs_summary: boolean;
  resolution_text: string | null;
  demo_mode: boolean;
};

export type ActionBody = {
  action: "approve_assignment" | "override_department" | "resolve" | "reject" | "add_note" | "set_priority";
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
  detail: (auth: string, id: string) => call<Detail>(`review/${encodeURIComponent(id)}`, auth),
  act: (auth: string, id: string, body: ActionBody) =>
    call<{ status: string; warning: string | null }>(`review/${encodeURIComponent(id)}/action`, auth, body),
  simulateComplete: (auth: string, id: string) => call<{ status: string }>("admin/simulate/department-complete", auth, { ticket_id: id }),
};

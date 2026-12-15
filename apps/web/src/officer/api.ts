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

async function get<T>(path: string, auth: string): Promise<T> {
  const res = await fetch(`/api/review/${path}`, { headers: { Authorization: `Bearer ${auth}` } });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  return res.json() as Promise<T>;
}

export const review = {
  queue: (auth: string, route: string) => get<Packet[]>(`queue${route ? `?route=${route}` : ""}`, auth),
  detail: (auth: string, id: string) => get<Detail>(encodeURIComponent(id), auth),
};

// Thin API client. All calls go through the Vite proxy to the FastAPI backend (spec section 11).
import type { Language } from "./i18n";

export type Health = { status: string; db: string; llm: string; stt: string; langfuse: string };
export type Urgency = "low" | "medium" | "high";

export type IntakeDraft = {
  language: Language;
  description_original: string;
  category_guess: string;
  taluka: string | null;
  locality: string | null;
  urgency: Urgency;
  confirmation_summary: string;
};

export type MessageReply = {
  transcript: string;
  draft: IntakeDraft;
  needs_clarification: boolean;
  clarifying_question: string | null;
  llm_unavailable: boolean;
};

export type DraftEdits = Pick<IntakeDraft, "category_guess" | "taluka" | "locality" | "urgency" | "language">;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body?.error?.message ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

function post<T>(path: string, body: unknown, citizenId?: string): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: JSON.stringify(body),
    headers: citizenId ? { "X-Citizen-Id": citizenId } : undefined,
  });
}

export const api = {
  health: () => request<Health>("/api/meta/health"),
  categories: () => request<Record<string, unknown>[]>("/api/categories"),
  departments: () => request<Record<string, unknown>[]>("/api/departments"),
  createCitizen: (preferred_language: Language) => post<{ citizen_id: string }>("/api/citizens", { preferred_language }),
  createSession: (citizenId: string, language: Language) =>
    post<{ session_id: string; talukas: string[] }>("/api/intake/sessions", { language }, citizenId),
  sendMessage: (citizenId: string, sessionId: string, text: string) =>
    post<MessageReply>(`/api/intake/${sessionId}/message`, { text }, citizenId),
  confirm: (citizenId: string, sessionId: string, draft_edits: DraftEdits) =>
    post<{ ticket_id: string; status: string }>(`/api/intake/${sessionId}/confirm`, { draft_edits }, citizenId),
};

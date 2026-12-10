// Thin API client. All calls go through the Vite proxy to the FastAPI backend (spec section 11).
export type Health = { status: string; db: string; llm: string; stt: string; langfuse: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body?.error?.message ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<Health>("/api/meta/health"),
  categories: () => request<Record<string, unknown>[]>("/api/categories"),
  departments: () => request<Record<string, unknown>[]>("/api/departments"),
};

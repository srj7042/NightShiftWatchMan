"use client";

import type {
  AuditEventItem,
  EvaluationRunItem,
  IncidentDetail,
  IncidentSummary,
  OverviewData,
  ScenarioItem,
} from "./types";

// CSRF token kept in memory only (never localStorage)
let csrfTokenMemory: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfTokenMemory = token;
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const method = (init.method || "GET").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && csrfTokenMemory) {
    headers.set("X-CSRF-Token", csrfTokenMemory);
  }

  const res = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody?.detail) msg = String(errBody.detail);
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export const api = {
  me: async () => {
    const res = await apiFetch<{ username: string; role: string; csrf_token?: string }>(
      "/api/auth/me"
    );
    if (res.csrf_token) {
      setCsrfToken(res.csrf_token);
    }
    return res;
  },
  login: async (username: string, password: string) => {
    const res = await apiFetch<{ username: string; role: string; csrf_token: string }>(
      "/api/auth/login",
      { method: "POST", body: JSON.stringify({ username, password }) }
    );
    setCsrfToken(res.csrf_token);
    return res;
  },
  logout: async () => {
    await apiFetch<{ status: string }>("/api/auth/logout", { method: "POST" });
    setCsrfToken(null);
  },
  overview: () => apiFetch<OverviewData>("/api/overview"),
  scenarios: () => apiFetch<{ scenarios: ScenarioItem[] }>("/api/scenarios"),
  incidents: () => apiFetch<IncidentSummary[]>("/api/incidents"),
  incidentDetail: (id: string) => apiFetch<IncidentDetail>(`/api/incidents/${id}`),
  incidentReport: (id: string) =>
    apiFetch<{ incident_id: string; markdown: string }>(`/api/incidents/${id}/report`),
  injectIncident: (scenario_id: string, use_live_app = true) =>
    apiFetch<{ status: string; incident_id: string | null; state?: string }>(
      "/api/incidents/inject",
      { method: "POST", body: JSON.stringify({ scenario_id, use_live_app }) }
    ),
  approveIncident: (id: string, reason: string) =>
    apiFetch<{ incident_id: string; state: string }>(`/api/incidents/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  rejectIncident: (id: string, reason: string) =>
    apiFetch<{ incident_id: string; state: string }>(`/api/incidents/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  logs: (level?: string, search?: string) => {
    const params = new URLSearchParams();
    if (level) params.set("level", level);
    if (search) params.set("search", search);
    const qs = params.toString();
    return apiFetch<Array<Record<string, unknown>>>(`/api/logs${qs ? `?${qs}` : ""}`);
  },
  audit: () => apiFetch<AuditEventItem[]>("/api/audit"),
  evaluations: () => apiFetch<EvaluationRunItem[]>("/api/evaluation"),
  runEvaluation: () => apiFetch<EvaluationRunItem>("/api/evaluation/run", { method: "POST" }),
  setAutonomy: (payload: { watcher_enabled?: boolean; auto_remediate_enabled?: boolean }) =>
    apiFetch<{
      watcher_enabled: boolean;
      auto_remediate_enabled: boolean;
      last_poll_at: string | null;
      last_status: string;
    }>("/api/autonomy", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

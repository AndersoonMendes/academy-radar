// Cliente da API (mesma origem via rewrite do Next: /api/* → FastAPI).
// Erros chegam no envelope { error: { code, message } }; 401 leva ao login.

import type {
  AuthConfig,
  Course,
  Dashboard,
  IngestAccepted,
  IngestStatus,
  Item,
  KanbanStatus,
  MaterialGroup,
  SyncAccepted,
  SyncStatus,
  User,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const NETWORK_MESSAGE = "Sem conexão com o servidor. Verifique sua internet e tente de novo.";

export function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  if (window.location.pathname.startsWith("/login")) return;
  const next = window.location.pathname + window.location.search;
  window.location.href = `/login?next=${encodeURIComponent(next)}`;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", NETWORK_MESSAGE);
  }
  if (res.status === 204) return undefined as T;
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    const err = (body as { error?: { code?: string; message?: string } } | null)?.error;
    if (res.status === 401) redirectToLogin();
    throw new ApiError(
      res.status,
      err?.code ?? "HTTP_ERROR",
      err?.message ?? `Erro inesperado (${res.status}).`,
    );
  }
  return body as T;
}

function json(method: string, data: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
}

export const api = {
  authConfig: () => request<AuthConfig>("/api/auth/config"),
  me: () => request<User>("/api/auth/me"),
  devLogin: (email: string) => request<User>("/api/auth/dev-login", json("POST", { email })),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),

  courses: () => request<Course[]>("/api/courses"),
  createCourse: (data: { name: string; code?: string; term?: string }) =>
    request<Course>("/api/courses", json("POST", data)),
  joinCourse: (invite_code: string) =>
    request<Course>("/api/courses/join", json("POST", { invite_code })),
  setCourseColor: (courseId: string, color_hex: string) =>
    request<Course>(`/api/courses/${courseId}/enrollment`, json("PATCH", { color_hex })),

  syncClassroom: () => request<SyncAccepted>("/api/sync/classroom", { method: "POST" }),
  syncStatus: (id: string) => request<SyncStatus>(`/api/sync/classroom/${id}`),

  capture: (form: FormData) =>
    request<IngestAccepted>("/api/ingest/manual", { method: "POST", body: form }),
  ingestStatus: (id: string) => request<IngestStatus>(`/api/ingest/${id}`),
  retryIngest: (id: string) => request<IngestAccepted>(`/api/ingest/${id}/retry`, { method: "POST" }),

  dashboard: () => request<Dashboard>("/api/dashboard"),
  items: (params: { course_id?: string; category?: string; status?: string } = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => !!v) as [string, string][],
    ).toString();
    return request<Item[]>(`/api/items${qs ? `?${qs}` : ""}`);
  },
  setItemState: (id: string, data: { kanban_status?: KanbanStatus; personal_notes?: string }) =>
    request<Item>(`/api/items/${id}/state`, json("PATCH", data)),
  verifyDate: (id: string, due_date?: string | null) =>
    request<Item>(
      `/api/items/${id}/verify-date`,
      json("PATCH", due_date === undefined ? {} : { due_date }),
    ),

  materials: (params: { course_id?: string; file_type?: string; q?: string } = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => !!v) as [string, string][],
    ).toString();
    return request<MaterialGroup[]>(`/api/materials${qs ? `?${qs}` : ""}`);
  },
};

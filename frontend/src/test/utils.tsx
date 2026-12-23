import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { ToastProvider } from "@/components/toast";
import type { Item } from "@/lib/types";

export function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ToastProvider>{ui}</ToastProvider>
      </QueryClientProvider>,
    ),
  };
}

type Handler = (url: string, init?: RequestInit) => { status?: number; body?: unknown };

/** Substitui fetch por um roteador simples: handler(url, init) → { status, body }. */
export function mockFetch(handler: Handler) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const { status = 200, body = {} } = handler(url, init);
    return new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

export function makeItem(overrides: Partial<Item> = {}): Item {
  return {
    id: "i1",
    course: { id: "c1", name: "Cálculo I", color_hex: "#2563EB" },
    title: "Lista 3",
    summary: "Exercícios do cap. 3",
    category: "ASSIGNMENT",
    due_date: "2026-12-12T03:59:00Z",
    is_date_inferred: false,
    is_verified: true,
    kanban_status: "INBOX",
    personal_notes: null,
    attachments: [],
    created_at: "2026-12-07T14:00:00Z",
    is_overdue: false,
    ...overrides,
  };
}

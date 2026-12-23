import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { makeItem, mockFetch, renderWithClient } from "@/test/utils";
import { KanbanBoard } from "./board/kanban-board";
import { LibraryGroups } from "./board/library-view";
import { RadarView } from "./board/radar-view";
import { AI_NOT_CONFIGURED_MESSAGE, CapturePanel } from "./capture/capture-panel";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const dashboard = (urgent = [makeItem()], pending: ReturnType<typeof makeItem>[] = []) => ({
  metrics: { due_today: 0, due_next_7_days: urgent.length, inbox: 1, pending_verification: pending.length, processing: 0 },
  urgent,
  pending_verification: pending,
});

// ---- 5.3 Painel de captura ------------------------------------------------------------------
describe("CapturePanel", () => {
  it("envia o texto, mostra Processando… e depois o resumo", async () => {
    let polls = 0;
    const fetchMock = mockFetch((url, init) => {
      if (url === "/api/courses") return { body: [] };
      if (url === "/api/ingest/manual" && init?.method === "POST")
        return { status: 202, body: { id: "g1", status: "PENDING", source_type: "WHATSAPP" } };
      if (url === "/api/ingest/g1") {
        polls += 1;
        return polls < 2
          ? { body: { id: "g1", status: "PENDING", items: [] } }
          : {
              body: {
                id: "g1",
                status: "PROCESSED",
                items: [
                  { id: "i1", title: "Lista 3", category: "ASSIGNMENT", course_name: "Cálculo I", due_date: null, is_date_inferred: true, outcome: "created" },
                  { id: "i2", title: "P1", category: "EXAM", course_name: "Cálculo I", due_date: null, is_date_inferred: true, outcome: "merged" },
                ],
              },
            };
      }
      return { body: [] };
    });
    renderWithClient(<CapturePanel onClose={() => {}} />);
    await userEvent.type(screen.getByLabelText("Texto da captura"), "lista 3 de calc pra sexta");
    await userEvent.click(screen.getByRole("button", { name: "Capturar" }));

    expect(await screen.findByText("Processando…")).toBeInTheDocument();
    expect(await screen.findByText(/1 item criado e 1 item mesclado/, {}, { timeout: 4000 })).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([u]) => u === "/api/ingest/manual")!;
    expect((post[1]!.body as FormData).get("text")).toBe("lista 3 de calc pra sexta");
  });

  it("mostra mensagem em PT-BR quando a IA não está configurada", async () => {
    mockFetch((url) =>
      url === "/api/ingest/manual"
        ? { status: 503, body: { error: { code: "AI_NOT_CONFIGURED", message: "x" } } }
        : { body: [] },
    );
    renderWithClient(<CapturePanel onClose={() => {}} />);
    await userEvent.type(screen.getByLabelText("Texto da captura"), "oi");
    await userEvent.click(screen.getByRole("button", { name: "Capturar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(AI_NOT_CONFIGURED_MESSAGE);
  });

  it("exige texto ou arquivo", async () => {
    mockFetch(() => ({ body: [] }));
    renderWithClient(<CapturePanel onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Capturar" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Cole um texto ou anexe um PDF/imagem.");
  });

  it("abre preenchido com conteúdo compartilhado", () => {
    mockFetch(() => ({ body: [] }));
    const file = new File(["%PDF"], "cronograma.pdf", { type: "application/pdf" });
    renderWithClient(<CapturePanel onClose={() => {}} prefill={{ text: "msg do grupo", file, fromShare: true }} />);
    expect(screen.getByLabelText("Texto da captura")).toHaveValue("msg do grupo");
    expect(screen.getByText("cronograma.pdf")).toBeInTheDocument();
  });
});

// ---- 5.4 Radar Urgente ----------------------------------------------------------------------
describe("RadarView", () => {
  it("mostra o selo de data inferida e some ao confirmar", async () => {
    const inferred = makeItem({ id: "i9", title: "Prova", is_date_inferred: true, is_verified: false });
    let verified = false;
    const fetchMock = mockFetch((url, init) => {
      if (url === "/api/dashboard") {
        const item = verified ? { ...inferred, is_verified: true } : inferred;
        return { body: dashboard([item], verified ? [] : [item]) };
      }
      if (url === "/api/items/i9/verify-date" && init?.method === "PATCH") {
        verified = true;
        return { body: { ...inferred, is_verified: true } };
      }
      return { body: [] };
    });
    renderWithClient(<RadarView />);
    expect(await screen.findByText("Data inferida pela IA")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Corrigir data/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Confirmar/ }));
    await waitFor(() => expect(screen.queryByText("Data inferida pela IA")).not.toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledWith("/api/items/i9/verify-date", expect.objectContaining({ method: "PATCH", body: "{}" }));
  });

  it("estado vazio", async () => {
    mockFetch(() => ({ body: dashboard([]) }));
    renderWithClient(<RadarView />);
    expect(await screen.findByText("Nada vencendo nos próximos 7 dias")).toBeInTheDocument();
  });

  it("card mostra disciplina e prazo no fuso de Manaus", async () => {
    mockFetch(() => ({ body: dashboard([makeItem()]) }));
    renderWithClient(<RadarView />);
    const card = await screen.findByRole("article", { name: "Lista 3" });
    expect(within(card).getByText(/Cálculo I/)).toBeInTheDocument();
    expect(within(card).getByText(/sex\., 11\/12, 23:59/)).toBeInTheDocument();
  });
});

// ---- 5.5 Kanban ---------------------------------------------------------------------------
describe("KanbanBoard", () => {
  it("move pelo menu e reverte com aviso quando o salvamento falha", async () => {
    mockFetch((url, init) => {
      if (url === "/api/items") return { body: [makeItem({ id: "k1", title: "Lista K" })] };
      if (url === "/api/courses") return { body: [] };
      if (url === "/api/items/k1/state" && init?.method === "PATCH")
        return { status: 500, body: { error: { code: "HTTP_ERROR", message: "Erro no servidor." } } };
      return { body: {} };
    });
    renderWithClient(<KanbanBoard />);
    const inbox = await screen.findByTestId("column-INBOX");
    expect(within(inbox).getByText("Lista K")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Ações para Lista K" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Fazendo" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível mover o card");
    await waitFor(() =>
      expect(within(screen.getByTestId("column-INBOX")).getByText("Lista K")).toBeInTheDocument(),
    );
    expect(within(screen.getByTestId("column-DOING")).queryByText("Lista K")).not.toBeInTheDocument();
  });

  it("arquivar tira o card do quadro", async () => {
    mockFetch((url, init) => {
      if (url === "/api/items") return { body: [makeItem({ id: "k2", title: "Velho" })] };
      if (url === "/api/items/k2/state" && init?.method === "PATCH")
        return { body: makeItem({ id: "k2", kanban_status: "ARCHIVED" }) };
      return { body: [] };
    });
    renderWithClient(<KanbanBoard />);
    await userEvent.click(await screen.findByRole("button", { name: "Ações para Velho" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Arquivar" }));
    await waitFor(() => expect(screen.queryByText("Velho")).not.toBeInTheDocument());
  });
});

// ---- 5.6 Biblioteca -----------------------------------------------------------------------
describe("LibraryGroups", () => {
  it("agrupa por disciplina com a cor e abre em nova aba", () => {
    renderWithClient(
      <LibraryGroups
        groups={[
          {
            course: { id: "c1", name: "Cálculo I", color_hex: "#2563EB" },
            materials: [
              { id: "a1", title: "Lista3.pdf", file_type: "PDF", storage_provider: "GOOGLE_DRIVE", url: "https://drive/x", mime_type: null, item_id: "i1", item_title: "Lista 3", created_at: "2026-12-07T14:00:00Z" },
            ],
          },
          {
            course: { id: "c2", name: "Física I", color_hex: "#DC2626" },
            materials: [
              { id: "a2", title: "Aula1.pptx", file_type: "SLIDE", storage_provider: "GOOGLE_DRIVE", url: "https://drive/y", mime_type: null, item_id: "i2", item_title: "Aula 1", created_at: "2026-12-07T14:00:00Z" },
            ],
          },
        ]}
      />,
    );
    const calc = screen.getByRole("region", { name: "Cálculo I" });
    expect(within(calc).getByRole("heading")).toHaveStyle({ backgroundColor: "#2563EB" });
    const link = within(calc).getByRole("link");
    expect(link).toHaveAttribute("href", "https://drive/x");
    expect(link).toHaveAttribute("target", "_blank");
    expect(within(screen.getByRole("region", { name: "Física I" })).getByText("Aula1.pptx")).toBeInTheDocument();
  });

  it("estado vazio", () => {
    renderWithClient(<LibraryGroups groups={[]} />);
    expect(screen.getByText("Nenhum material encontrado.")).toBeInTheDocument();
  });
});

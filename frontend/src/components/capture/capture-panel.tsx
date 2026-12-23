"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, LoaderCircle, Paperclip, RefreshCw, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/api";
import { formatManaus } from "@/lib/dates";
import { useCourses, useRefreshBoard } from "@/lib/queries";
import { clearShared } from "@/lib/share-store";
import type { IngestStatus } from "@/lib/types";
import type { CapturePrefill } from "./capture-context";

const ACCEPT = "application/pdf,image/png,image/jpeg,image/webp";
const MAX_BYTES = 15 * 1024 * 1024;

export const AI_NOT_CONFIGURED_MESSAGE =
  "A IA não está configurada no servidor: peça para definir a GEMINI_API_KEY no arquivo .env " +
  "e reiniciar a API e o worker. Enquanto isso, as capturas não podem ser processadas.";

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "AI_NOT_CONFIGURED") return AI_NOT_CONFIGURED_MESSAGE;
    return err.message;
  }
  return "Não foi possível enviar a captura. Tente novamente.";
}

function Summary({ status }: { status: IngestStatus }) {
  if (status.status === "IGNORED") {
    return (
      <p className="rounded-lg bg-slate-100 p-3 text-sm text-slate-700">
        Mensagem ignorada: {status.reason ?? "sem conteúdo acadêmico acionável."}
      </p>
    );
  }
  const created = status.items.filter((i) => i.outcome === "created").length;
  const merged = status.items.length - created;
  const parts = [];
  if (created) parts.push(`${created} ${created === 1 ? "item criado" : "itens criados"}`);
  if (merged) parts.push(`${merged} ${merged === 1 ? "item mesclado" : "itens mesclados"}`);
  return (
    <div className="space-y-2">
      <p className="flex items-center gap-2 text-sm font-medium text-emerald-700">
        <CircleCheck className="size-4" aria-hidden /> {parts.join(" e ")}
      </p>
      <ul className="space-y-1 text-sm">
        {status.items.map((i) => (
          <li key={i.id} className="rounded-lg bg-slate-50 px-3 py-2">
            <span className="font-medium">{i.title}</span>{" "}
            <span className="text-slate-500">
              · {i.course_name}
              {i.due_date ? ` · ${formatManaus(i.due_date)}` : ""}
              {i.outcome === "merged" ? " · mesclado a um card existente" : ""}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function CapturePanel({
  prefill,
  onClose,
}: {
  prefill?: CapturePrefill;
  onClose: () => void;
}) {
  const courses = useCourses();
  const refresh = useRefreshBoard();
  const [text, setText] = useState(prefill?.text ?? "");
  const [file, setFile] = useState<File | null>(prefill?.file ?? null);
  const [courseId, setCourseId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [ingestId, setIngestId] = useState<string | null>(null);
  const textRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    textRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const status = useQuery({
    queryKey: ["ingest", ingestId],
    queryFn: () => api.ingestStatus(ingestId!),
    enabled: !!ingestId,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "PENDING" ? false : 1500),
  });
  const done = status.data && status.data.status !== "PENDING";

  useEffect(() => {
    if (done) void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [done]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!text.trim() && !file) {
      setError("Cole um texto ou anexe um PDF/imagem.");
      return;
    }
    if (file && file.size > MAX_BYTES) {
      setError("Arquivo grande demais: o limite é 15 MB.");
      return;
    }
    const form = new FormData();
    if (text.trim()) form.set("text", text.trim());
    if (file) form.set("file", file, file.name);
    if (courseId) form.set("course_id", courseId);
    if (prefill?.fromShare) form.set("origin", "share");
    setSending(true);
    try {
      const accepted = await api.capture(form);
      setIngestId(accepted.id);
      if (prefill?.fromShare) await clearShared().catch(() => {});
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSending(false);
    }
  }

  async function retry() {
    if (!ingestId) return;
    try {
      await api.retryIngest(ingestId);
      await status.refetch();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  const processing = !!ingestId && !done;

  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-slate-900/40 sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="capture-title"
        className="max-h-[92dvh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-lg sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 id="capture-title" className="flex items-center gap-2 text-lg font-semibold">
            <Sparkles className="size-5 text-indigo-600" aria-hidden /> Nova Captura
          </h2>
          <button onClick={onClose} aria-label="Fechar" className="rounded p-1 hover:bg-slate-100">
            <X className="size-5" />
          </button>
        </div>

        {!ingestId ? (
          <form onSubmit={submit} className="space-y-3">
            <label htmlFor="capture-text" className="sr-only">
              Texto da captura
            </label>
            <textarea
              id="capture-text"
              ref={textRef}
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={6}
              placeholder="Cole aqui a mensagem do grupo da turma, um aviso ou um cronograma…"
              className="w-full resize-y rounded-lg border border-slate-300 p-3 text-sm focus:border-indigo-500 focus:outline-none"
            />
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50">
                <Paperclip className="size-4" aria-hidden />
                {file ? "Trocar arquivo" : "Anexar PDF ou imagem"}
                <input
                  type="file"
                  accept={ACCEPT}
                  className="sr-only"
                  data-testid="capture-file"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </label>
              {file && (
                <span className="flex items-center gap-1 text-sm text-slate-600">
                  {file.name}
                  <button type="button" aria-label="Remover arquivo" onClick={() => setFile(null)}>
                    <X className="size-4" />
                  </button>
                </span>
              )}
            </div>
            <div>
              <label htmlFor="capture-course" className="mb-1 block text-xs font-medium text-slate-600">
                Disciplina (opcional)
              </label>
              <select
                id="capture-course"
                value={courseId}
                onChange={(e) => setCourseId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="">Detectar automaticamente</option>
                {courses.data?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            {error && (
              <p role="alert" className="flex gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-700">
                <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /> {error}
              </p>
            )}
            <button
              type="submit"
              disabled={sending}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {sending && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
              Capturar
            </button>
          </form>
        ) : (
          <div className="space-y-4" aria-live="polite">
            {processing && (
              <p className="flex items-center gap-2 text-sm text-slate-700">
                <LoaderCircle className="size-4 animate-spin text-indigo-600" aria-hidden />
                Processando…
              </p>
            )}
            {status.data?.status === "FAILED" && (
              <div className="space-y-2">
                <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">
                  {status.data.error_message ?? "Não foi possível processar a captura."}
                </p>
                <button
                  onClick={retry}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <RefreshCw className="size-4" aria-hidden /> Tentar de novo
                </button>
              </div>
            )}
            {done && status.data?.status !== "FAILED" && status.data && (
              <Summary status={status.data} />
            )}
            {error && <p className="text-sm text-red-600">{error}</p>}
            <div className="flex justify-end gap-2">
              {done && (
                <button
                  onClick={() => {
                    setIngestId(null);
                    setText("");
                    setFile(null);
                  }}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  Nova captura
                </button>
              )}
              <button
                onClick={onClose}
                className="rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white"
              >
                {done ? "Concluir" : "Fechar (continua em segundo plano)"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

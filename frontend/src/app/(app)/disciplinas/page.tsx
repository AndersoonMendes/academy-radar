"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, LoaderCircle, LogIn, Plus, RefreshCw, Users } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { useToast } from "@/components/toast";
import { api, ApiError } from "@/lib/api";
import { keys, useCourses, useRefreshBoard } from "@/lib/queries";
import type { Course } from "@/lib/types";

const PALETTE = [
  "#2563EB", "#DC2626", "#059669", "#B45309", "#7C3AED",
  "#DB2777", "#0E7490", "#4D7C0F", "#C2410C", "#4F46E5",
];

function SyncCard() {
  const toast = useToast();
  const refresh = useRefreshBoard();
  const qc = useQueryClient();
  const [syncId, setSyncId] = useState<string | null>(null);
  const [notConnected, setNotConnected] = useState(false);

  const start = useMutation({
    mutationFn: api.syncClassroom,
    onSuccess: (r) => {
      setSyncId(r.sync_id);
      void qc.invalidateQueries({ queryKey: keys.courses });
    },
    onError: (err) => {
      if (err instanceof ApiError && (err.code === "CLASSROOM_NOT_CONNECTED" || err.code === "CLASSROOM_RECONNECT_REQUIRED")) {
        setNotConnected(true);
      }
      toast(err.message, "error");
    },
  });

  const status = useQuery({
    queryKey: ["sync", syncId],
    queryFn: () => api.syncStatus(syncId!),
    enabled: !!syncId,
    refetchInterval: (q) => (q.state.data && q.state.data.state !== "RUNNING" ? false : 1500),
  });
  const finished = status.data && status.data.state !== "RUNNING";

  useEffect(() => {
    if (!finished) return;
    void refresh();
    void qc.invalidateQueries({ queryKey: keys.courses });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finished]);

  const running = start.isPending || (!!syncId && !finished);
  const s = status.data;

  return (
    <section className="rounded-xl bg-white p-4 ring-1 ring-slate-200">
      <h2 className="mb-1 font-semibold">Google Classroom</h2>
      <p className="mb-3 text-sm text-slate-500">
        Importa suas turmas, atividades, avisos do mural e materiais (links do Drive).
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <button
          onClick={() => start.mutate()}
          disabled={running}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          {running ? (
            <LoaderCircle className="size-4 animate-spin" aria-hidden />
          ) : (
            <RefreshCw className="size-4" aria-hidden />
          )}
          Sincronizar Classroom
        </button>
        {notConnected && (
          <a
            href="/api/auth/google/login?next=/disciplinas"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <LogIn className="size-4" aria-hidden /> Conectar com Google
          </a>
        )}
      </div>
      {s && (
        <p className="mt-3 text-sm text-slate-600" aria-live="polite">
          {s.state === "RUNNING" && `Sincronizando ${s.courses} disciplina(s)… `}
          {s.state === "DONE" && "Sincronização concluída: "}
          {s.state === "FAILED" && `Falha na sincronização: ${s.error ?? ""} `}
          {s.new} novo(s), {s.existing} já existente(s), {s.failed} com falha.
        </p>
      )}
    </section>
  );
}

function CourseRow({ course }: { course: Course }) {
  const toast = useToast();
  const qc = useQueryClient();
  const refresh = useRefreshBoard();
  const setColor = useMutation({
    mutationFn: (color: string) => api.setCourseColor(course.id, color),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.courses });
      void refresh();
    },
    onError: (err) => toast(err.message, "error"),
  });

  async function copy() {
    if (!course.invite_code) return;
    try {
      await navigator.clipboard.writeText(course.invite_code);
      toast(`Código ${course.invite_code} copiado`, "success");
    } catch {
      toast(`Código de convite: ${course.invite_code}`);
    }
  }

  return (
    <li className="flex flex-wrap items-center gap-3 rounded-xl bg-white p-3 ring-1 ring-slate-200">
      <span className="size-4 rounded-full" style={{ backgroundColor: course.color_hex }} aria-hidden />
      <div className="min-w-0 flex-1 basis-48">
        <p className="truncate font-medium">{course.name}</p>
        <p className="text-xs text-slate-500">
          {[course.code, course.term, course.from_classroom ? "Classroom" : course.is_personal ? "Pessoal" : "Criada manualmente", course.role === "CURATOR" ? "Curador(a)" : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-1" role="group" aria-label={`Cor de ${course.name}`}>
        {PALETTE.map((c) => (
          <button
            key={c}
            aria-label={`Usar cor ${c}`}
            aria-pressed={course.color_hex.toUpperCase() === c}
            onClick={() => setColor.mutate(c)}
            className={`size-5 rounded-full ${course.color_hex.toUpperCase() === c ? "ring-2 ring-slate-900 ring-offset-1" : ""}`}
            style={{ backgroundColor: c }}
          />
        ))}
      </div>
      {course.invite_code && (
        <button
          onClick={copy}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2 py-1 font-mono text-sm"
          aria-label={`Copiar código de convite ${course.invite_code}`}
        >
          {course.invite_code} <Copy className="size-3.5" aria-hidden />
        </button>
      )}
    </li>
  );
}

export default function CoursesPage() {
  const toast = useToast();
  const qc = useQueryClient();
  const courses = useCourses();
  const refresh = useRefreshBoard();
  const [name, setName] = useState("");
  const [code, setCode] = useState("");

  const done = () => {
    void qc.invalidateQueries({ queryKey: keys.courses });
    void refresh();
  };
  const create = useMutation({
    mutationFn: () => api.createCourse({ name: name.trim() }),
    onSuccess: (c) => {
      setName("");
      toast(`Disciplina criada. Código de convite: ${c.invite_code}`, "success");
      done();
    },
    onError: (err) => toast(err.message, "error"),
  });
  const join = useMutation({
    mutationFn: () => api.joinCourse(code.trim()),
    onSuccess: (c) => {
      setCode("");
      toast(`Você entrou em ${c.name}`, "success");
      done();
    },
    onError: (err) => toast(err.message, "error"),
  });

  const submit = (fn: () => void) => (e: FormEvent) => {
    e.preventDefault();
    fn();
  };

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-xl font-semibold">Disciplinas</h1>
      <SyncCard />
      <div className="grid gap-4 sm:grid-cols-2">
        <form onSubmit={submit(() => name.trim() && create.mutate())} className="rounded-xl bg-white p-4 ring-1 ring-slate-200">
          <label htmlFor="new-course" className="mb-2 block font-semibold">
            Criar disciplina
          </label>
          <div className="flex gap-2">
            <input
              id="new-course"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Ex.: Cálculo I"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">
              <Plus className="size-4" aria-hidden /> Criar
            </button>
          </div>
        </form>
        <form onSubmit={submit(() => code.trim() && join.mutate())} className="rounded-xl bg-white p-4 ring-1 ring-slate-200">
          <label htmlFor="invite" className="mb-2 block font-semibold">
            Entrar com código de convite
          </label>
          <div className="flex gap-2">
            <input
              id="invite"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="K7QX2M"
              maxLength={12}
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm uppercase"
            />
            <button className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">
              <Users className="size-4" aria-hidden /> Entrar
            </button>
          </div>
        </form>
      </div>
      {courses.isPending ? (
        <p className="text-sm text-slate-500">Carregando…</p>
      ) : courses.isError ? (
        <p role="alert" className="text-sm text-red-600">{courses.error.message}</p>
      ) : (
        <ul className="space-y-2">
          {courses.data.map((c) => (
            <CourseRow key={c.id} course={c} />
          ))}
        </ul>
      )}
    </div>
  );
}

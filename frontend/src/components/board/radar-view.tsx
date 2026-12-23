"use client";

import { LoaderCircle, Radar } from "lucide-react";

import { useToast } from "@/components/toast";
import { useDashboard, useVerifyDate } from "@/lib/queries";
import type { Dashboard } from "@/lib/types";
import { ItemCard } from "./item-card";

function Metric({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-lg bg-white px-3 py-2 ring-1 ring-slate-200">
      <p className={`text-lg font-semibold ${tone ?? ""}`}>{value}</p>
      <p className="text-[11px] leading-tight text-slate-500">{label}</p>
    </div>
  );
}

export function RadarList({
  data,
  onConfirm,
  onCorrect,
}: {
  data: Dashboard;
  onConfirm: (id: string) => void;
  onCorrect: (id: string, iso: string) => void;
}) {
  const m = data.metrics;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        <Metric label="vencem hoje" value={m.due_today} tone={m.due_today ? "text-amber-600" : ""} />
        <Metric label="em 7 dias" value={m.due_next_7_days} />
        <Metric
          label="datas a confirmar"
          value={m.pending_verification}
          tone={m.pending_verification ? "text-violet-700" : ""}
        />
      </div>
      {m.processing > 0 && (
        <p className="flex items-center gap-2 text-xs text-slate-500">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden />
          {m.processing} {m.processing === 1 ? "captura em processamento" : "capturas em processamento"}
        </p>
      )}
      {data.urgent.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
          Nada vencendo nos próximos 7 dias
        </p>
      ) : (
        <ul className="space-y-2">
          {data.urgent.map((item) => (
            <li key={item.id}>
              <ItemCard
                item={item}
                onConfirm={(i) => onConfirm(i.id)}
                onCorrect={(i, iso) => onCorrect(i.id, iso)}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function RadarView() {
  const toast = useToast();
  const dashboard = useDashboard();
  const verify = useVerifyDate((msg) => toast(msg, "error"));

  return (
    <section aria-labelledby="radar-title" className="space-y-3">
      <h2 id="radar-title" className="flex items-center gap-2 text-base font-semibold">
        <Radar className="size-5 text-indigo-600" aria-hidden /> Radar Urgente
      </h2>
      {dashboard.isPending ? (
        <p className="text-sm text-slate-500">Carregando…</p>
      ) : dashboard.isError ? (
        <p role="alert" className="text-sm text-red-600">
          {dashboard.error.message}
        </p>
      ) : (
        <RadarList
          data={dashboard.data}
          onConfirm={(id) => verify.mutate({ id })}
          onCorrect={(id, iso) => verify.mutate({ id, dueDate: iso })}
        />
      )}
    </section>
  );
}

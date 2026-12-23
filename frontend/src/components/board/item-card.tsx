"use client";

import { CalendarClock, Check, Pencil, Sparkles } from "lucide-react";
import { useState, type ReactNode } from "react";

import { formatManaus, fromManausInput, relativeLabel, toManausInput } from "@/lib/dates";
import type { Item } from "@/lib/types";
import { CATEGORY, FILE_ICON } from "./meta";

export function DueLine({ item }: { item: Item }) {
  if (!item.due_date) return <span className="text-xs text-slate-400">Sem prazo</span>;
  const rel = relativeLabel(item.due_date);
  const late = rel === "atrasado" && item.kanban_status !== "DONE";
  return (
    <span className={`flex flex-wrap items-center gap-x-1 gap-y-0.5 text-xs ${late ? "text-red-600" : "text-slate-600"}`}>
      <CalendarClock className="size-3.5 shrink-0" aria-hidden />
      <span className="whitespace-nowrap">{formatManaus(item.due_date)}</span>
      {rel && (
        <span
          className={`rounded px-1.5 py-0.5 font-medium ${
            late ? "bg-red-100" : rel === "hoje" || rel === "amanhã" ? "bg-amber-100 text-amber-800" : "bg-slate-100"
          }`}
        >
          {rel}
        </span>
      )}
    </span>
  );
}

export function InferredBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2 py-0.5 text-[11px] font-medium text-violet-800">
      <Sparkles className="size-3" aria-hidden /> Data inferida pela IA
    </span>
  );
}

export function ItemCard({
  item,
  onConfirm,
  onCorrect,
  actions,
  compact = false,
}: {
  item: Item;
  onConfirm?: (item: Item) => void;
  onCorrect?: (item: Item, isoDate: string) => void;
  actions?: ReactNode;
  compact?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(item.due_date ? toManausInput(item.due_date) : "");
  const cat = CATEGORY[item.category];
  const Icon = cat.icon;
  const needsCheck = item.is_date_inferred && !item.is_verified && !!item.due_date;

  return (
    <article
      className="relative overflow-hidden rounded-xl bg-white p-3 pl-4 shadow-sm ring-1 ring-slate-200"
      aria-label={item.title}
    >
      <span
        className="absolute inset-y-0 left-0 w-1.5"
        style={{ backgroundColor: item.course.color_hex }}
        aria-hidden
      />
      <div className="flex items-start gap-2">
        <Icon className="mt-0.5 size-4 shrink-0 text-slate-500" aria-label={cat.label} />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <h3 className="text-sm font-medium leading-snug">{item.title}</h3>
            {actions}
          </div>
          <p className="truncate text-xs" style={{ color: item.course.color_hex }}>
            {item.course.name} · {cat.label}
          </p>
          {!compact && item.summary && (
            <p className="mt-1 line-clamp-2 text-xs text-slate-600">{item.summary}</p>
          )}
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <DueLine item={item} />
            {needsCheck && <InferredBadge />}
          </div>
          {item.attachments.length > 0 && !compact && (
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {item.attachments.slice(0, 3).map((a) => {
                const FIcon = FILE_ICON[a.file_type];
                return (
                  <li key={a.id}>
                    <a
                      href={a.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex max-w-48 items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-700 hover:bg-slate-200"
                    >
                      <FIcon className="size-3 shrink-0" aria-hidden />
                      <span className="truncate">{a.title}</span>
                    </a>
                  </li>
                );
              })}
            </ul>
          )}
          {needsCheck && onConfirm && onCorrect && (
            <div className="mt-2">
              {editing ? (
                <form
                  className="flex flex-wrap items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (value) {
                      onCorrect(item, fromManausInput(value));
                      setEditing(false);
                    }
                  }}
                >
                  <label className="sr-only" htmlFor={`due-${item.id}`}>
                    Nova data (horário de Manaus)
                  </label>
                  <input
                    id={`due-${item.id}`}
                    type="datetime-local"
                    value={value}
                    onChange={(e) => setValue(e.target.value)}
                    className="rounded border border-slate-300 px-2 py-1 text-xs"
                  />
                  <button type="submit" className="rounded bg-indigo-600 px-2 py-1 text-xs text-white">
                    Salvar
                  </button>
                  <button type="button" onClick={() => setEditing(false)} className="text-xs text-slate-500">
                    Cancelar
                  </button>
                </form>
              ) : (
                <div className="flex gap-2">
                  <button
                    onClick={() => onConfirm(item)}
                    className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 text-xs font-medium text-white hover:bg-emerald-700"
                  >
                    <Check className="size-3.5" aria-hidden /> Confirmar
                  </button>
                  <button
                    onClick={() => setEditing(true)}
                    className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs hover:bg-slate-50"
                  >
                    <Pencil className="size-3.5" aria-hidden /> Corrigir data
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </article>
  );
}

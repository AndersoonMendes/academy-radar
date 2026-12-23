"use client";

import { ExternalLink, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { formatManaus } from "@/lib/dates";
import { useMaterials } from "@/lib/queries";
import type { MaterialGroup } from "@/lib/types";
import { FILE_ICON, FILE_LABEL } from "./meta";

export function LibraryGroups({ groups }: { groups: MaterialGroup[] }) {
  if (groups.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
        Nenhum material encontrado.
      </p>
    );
  }
  return (
    <div className="space-y-4">
      {groups.map((g) => (
        <section key={g.course.id} aria-label={g.course.name} className="overflow-hidden rounded-xl bg-white ring-1 ring-slate-200">
          <h3
            className="flex items-center gap-2 px-3 py-2 text-sm font-semibold text-white"
            style={{ backgroundColor: g.course.color_hex }}
          >
            {g.course.name}
            <span className="ml-auto rounded-full bg-white/25 px-2 text-xs font-medium">
              {g.materials.length}
            </span>
          </h3>
          <ul className="divide-y divide-slate-100">
            {g.materials.map((m) => {
              const Icon = FILE_ICON[m.file_type];
              return (
                <li key={m.id}>
                  <a
                    href={m.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-3 px-3 py-2 hover:bg-slate-50"
                  >
                    <Icon className="size-5 shrink-0" style={{ color: g.course.color_hex }} aria-label={FILE_LABEL[m.file_type]} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{m.title}</span>
                      <span className="block truncate text-xs text-slate-500">
                        {m.item_title} · {formatManaus(m.created_at)}
                      </span>
                    </span>
                    <ExternalLink className="size-4 shrink-0 text-slate-400" aria-hidden />
                  </a>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function LibraryView() {
  const [q, setQ] = useState("");
  const [fileType, setFileType] = useState("");
  const deferredQ = useDeferredValue(q.trim());
  const materials = useMaterials({ q: deferredQ || undefined, file_type: fileType || undefined });

  return (
    <section aria-label="Biblioteca de PDFs" className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <label className="relative min-w-48 flex-1">
          <span className="sr-only">Buscar materiais</span>
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-slate-400" aria-hidden />
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Buscar por título…"
            className="w-full rounded-lg border border-slate-300 bg-white py-1.5 pl-8 pr-3 text-sm"
          />
        </label>
        <select
          aria-label="Filtrar por tipo"
          value={fileType}
          onChange={(e) => setFileType(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm"
        >
          <option value="">Todos os tipos</option>
          {Object.entries(FILE_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </div>
      {materials.isPending ? (
        <p className="text-sm text-slate-500">Carregando…</p>
      ) : materials.isError ? (
        <p role="alert" className="text-sm text-red-600">
          {materials.error.message}
        </p>
      ) : (
        <LibraryGroups groups={materials.data} />
      )}
    </section>
  );
}

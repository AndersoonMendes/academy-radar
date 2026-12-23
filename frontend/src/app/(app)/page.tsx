"use client";

import { Library, Radar, SquareKanban } from "lucide-react";
import { useState } from "react";

import { KanbanBoard } from "@/components/board/kanban-board";
import { LibraryView } from "@/components/board/library-view";
import { RadarView } from "@/components/board/radar-view";

type Tab = "radar" | "kanban" | "library";

const TABS: { id: Tab; label: string; icon: typeof Radar; mobileOnly?: boolean }[] = [
  { id: "radar", label: "Radar", icon: Radar, mobileOnly: true },
  { id: "kanban", label: "Kanban", icon: SquareKanban },
  { id: "library", label: "Biblioteca", icon: Library },
];

export default function HomePage() {
  // Celular: abas, abrindo no Radar. Desktop: Radar fixo à esquerda + abas Kanban/Biblioteca.
  const [tab, setTab] = useState<Tab>("radar");
  const rightTab: Tab = tab === "library" ? "library" : "kanban";

  return (
    <div className="md:grid md:grid-cols-[minmax(300px,380px)_1fr] md:gap-6">
      <div role="tablist" aria-label="Visões" className="mb-4 flex gap-1 rounded-xl bg-slate-200/70 p-1 md:hidden">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-sm ${
              tab === t.id ? "bg-white font-medium shadow-sm" : "text-slate-600"
            }`}
          >
            <t.icon className="size-4" aria-hidden /> {t.label}
          </button>
        ))}
      </div>

      <div className={tab === "radar" ? "block" : "hidden md:block"}>
        <RadarView />
      </div>

      <div className={tab === "radar" ? "hidden md:block" : "block"}>
        <div role="tablist" aria-label="Visões" className="mb-4 hidden gap-1 border-b border-slate-200 md:flex">
          {TABS.filter((t) => !t.mobileOnly).map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={rightTab === t.id}
              onClick={() => setTab(t.id)}
              className={`-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm ${
                rightTab === t.id
                  ? "border-indigo-600 font-medium text-indigo-700"
                  : "border-transparent text-slate-600 hover:text-slate-900"
              }`}
            >
              <t.icon className="size-4" aria-hidden /> {t.label}
            </button>
          ))}
        </div>
        {rightTab === "library" ? (
          <LibraryView />
        ) : (
          <KanbanBoard />
        )}
      </div>
    </div>
  );
}

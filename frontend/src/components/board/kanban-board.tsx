"use client";

import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  TouchSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { EllipsisVertical } from "lucide-react";
import { useState } from "react";

import { useToast } from "@/components/toast";
import { useCourses, useItems, useMoveItem } from "@/lib/queries";
import type { Item, KanbanStatus } from "@/lib/types";
import { ItemCard } from "./item-card";
import { CATEGORY, COLUMNS } from "./meta";

const MOVE_OPTIONS: { status: KanbanStatus; label: string }[] = [
  ...COLUMNS,
  { status: "ARCHIVED", label: "Arquivar" },
];

function CardMenu({ item, onMove }: { item: Item; onMove: (s: KanbanStatus) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative" onPointerDown={(e) => e.stopPropagation()}>
      <button
        aria-label={`Ações para ${item.title}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
      >
        <EllipsisVertical className="size-4" />
      </button>
      {open && (
        <ul
          role="menu"
          className="absolute right-0 z-20 mt-1 w-40 rounded-lg bg-white py-1 text-sm shadow-lg ring-1 ring-slate-200"
        >
          <li className="px-3 py-1 text-[11px] uppercase tracking-wide text-slate-400">Mover para…</li>
          {MOVE_OPTIONS.filter((o) => o.status !== item.kanban_status).map((o) => (
            <li key={o.status}>
              <button
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  onMove(o.status);
                }}
                className="w-full px-3 py-1.5 text-left hover:bg-slate-50"
              >
                {o.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DraggableCard({ item, onMove }: { item: Item; onMove: (s: KanbanStatus) => void }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: item.id });
  return (
    <li
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      style={transform ? { transform: `translate(${transform.x}px, ${transform.y}px)` } : undefined}
      className={`touch-manipulation ${isDragging ? "relative z-10 opacity-80" : ""}`}
    >
      <ItemCard item={item} compact actions={<CardMenu item={item} onMove={onMove} />} />
    </li>
  );
}

function Column({
  status,
  label,
  items,
  onMove,
}: {
  status: KanbanStatus;
  label: string;
  items: Item[];
  onMove: (id: string, s: KanbanStatus) => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: status });
  return (
    <section
      ref={setNodeRef}
      aria-label={label}
      data-testid={`column-${status}`}
      className={`flex min-h-32 flex-col rounded-xl p-2 transition-colors ${
        isOver ? "bg-indigo-50 ring-2 ring-indigo-300" : "bg-slate-100"
      }`}
    >
      <h3 className="mb-2 flex items-center justify-between px-1 text-sm font-medium text-slate-700">
        {label}
        <span className="rounded-full bg-white px-2 text-xs text-slate-500">{items.length}</span>
      </h3>
      <ul className="space-y-2">
        {items.map((item) => (
          <DraggableCard key={item.id} item={item} onMove={(s) => onMove(item.id, s)} />
        ))}
      </ul>
    </section>
  );
}

export function KanbanColumns({
  items,
  onMove,
}: {
  items: Item[];
  onMove: (id: string, status: KanbanStatus) => void;
}) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 8 } }),
    useSensor(KeyboardSensor),
  );

  function onDragEnd(e: DragEndEvent) {
    const target = e.over?.id as KanbanStatus | undefined;
    const item = items.find((i) => i.id === e.active.id);
    if (target && item && item.kanban_status !== target) onMove(item.id, target);
  }

  return (
    <DndContext sensors={sensors} onDragEnd={onDragEnd}>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {COLUMNS.map((c) => (
          <Column
            key={c.status}
            status={c.status}
            label={c.label}
            items={items.filter((i) => i.kanban_status === c.status)}
            onMove={onMove}
          />
        ))}
      </div>
    </DndContext>
  );
}

export function KanbanBoard() {
  const toast = useToast();
  const courses = useCourses();
  const [courseId, setCourseId] = useState("");
  const [category, setCategory] = useState("");
  const items = useItems({ course_id: courseId || undefined, category: category || undefined });
  const move = useMoveItem((msg) => toast(`Não foi possível mover o card: ${msg}`, "error"));

  return (
    <section aria-label="Quadro Kanban" className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <select
          aria-label="Filtrar por disciplina"
          value={courseId}
          onChange={(e) => setCourseId(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm"
        >
          <option value="">Todas as disciplinas</option>
          {courses.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filtrar por categoria"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm"
        >
          <option value="">Todas as categorias</option>
          {Object.entries(CATEGORY).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </select>
      </div>
      {items.isPending ? (
        <p className="text-sm text-slate-500">Carregando…</p>
      ) : items.isError ? (
        <p role="alert" className="text-sm text-red-600">
          {items.error.message}
        </p>
      ) : (
        <KanbanColumns
          items={items.data}
          onMove={(id, status) => move.mutate({ id, status })}
        />
      )}
    </section>
  );
}

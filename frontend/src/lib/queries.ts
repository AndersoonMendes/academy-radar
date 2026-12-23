"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { Item, KanbanStatus } from "./types";

export const keys = {
  me: ["me"] as const,
  courses: ["courses"] as const,
  dashboard: ["dashboard"] as const,
  items: (filters: Record<string, string | undefined> = {}) => ["items", filters] as const,
  materials: (filters: Record<string, string | undefined> = {}) => ["materials", filters] as const,
};

export const useMe = () => useQuery({ queryKey: keys.me, queryFn: api.me });
export const useCourses = () => useQuery({ queryKey: keys.courses, queryFn: api.courses });
export const useDashboard = () => useQuery({ queryKey: keys.dashboard, queryFn: api.dashboard });

export const useItems = (filters: { course_id?: string; category?: string } = {}) =>
  useQuery({ queryKey: keys.items(filters), queryFn: () => api.items(filters) });

export const useMaterials = (filters: { course_id?: string; file_type?: string; q?: string }) =>
  useQuery({ queryKey: keys.materials(filters), queryFn: () => api.materials(filters) });

/** Recarrega tudo que depende dos itens (após captura, sync, confirmação de data). */
export function useRefreshBoard() {
  const qc = useQueryClient();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ["dashboard"] }),
      qc.invalidateQueries({ queryKey: ["items"] }),
      qc.invalidateQueries({ queryKey: ["materials"] }),
    ]);
}

function patchItemInCaches(
  qc: ReturnType<typeof useQueryClient>,
  id: string,
  patch: (item: Item) => Item,
) {
  qc.setQueriesData<Item[]>({ queryKey: ["items"] }, (old) =>
    old?.map((i) => (i.id === id ? patch(i) : i)),
  );
}

/** Move um card no Kanban com atualização otimista e reversão em caso de erro. */
export function useMoveItem(onError?: (message: string) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: KanbanStatus }) =>
      api.setItemState(id, { kanban_status: status }),
    onMutate: async ({ id, status }) => {
      await qc.cancelQueries({ queryKey: ["items"] });
      const snapshot = qc.getQueriesData<Item[]>({ queryKey: ["items"] });
      patchItemInCaches(qc, id, (i) => ({ ...i, kanban_status: status }));
      return { snapshot };
    },
    onError: (err, _vars, ctx) => {
      ctx?.snapshot.forEach(([key, data]) => qc.setQueryData(key, data));
      onError?.(err instanceof Error ? err.message : "Não foi possível mover o card.");
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["dashboard"] }),
  });
}

/** Confirma (sem due_date) ou corrige (com due_date ISO / null) a data de um item. */
export function useVerifyDate(onError?: (message: string) => void) {
  const qc = useQueryClient();
  const refresh = useRefreshBoard();
  return useMutation({
    mutationFn: ({ id, dueDate }: { id: string; dueDate?: string | null }) =>
      api.verifyDate(id, dueDate),
    onMutate: async ({ id, dueDate }) => {
      const patch = (i: Item): Item => ({
        ...i,
        is_verified: true,
        ...(dueDate !== undefined ? { due_date: dueDate } : {}),
      });
      patchItemInCaches(qc, id, patch);
      qc.setQueryData(keys.dashboard, (old: ReturnType<typeof useDashboard>["data"]) =>
        old
          ? {
              ...old,
              urgent: old.urgent.map((i) => (i.id === id ? patch(i) : i)),
              pending_verification: old.pending_verification.filter((i) => i.id !== id),
            }
          : old,
      );
    },
    onError: (err) => onError?.(err instanceof Error ? err.message : "Falha ao confirmar."),
    onSettled: () => refresh(),
  });
}

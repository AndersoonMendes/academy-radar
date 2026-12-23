// Conteúdo recebido pelo Web Share Target, guardado no IndexedDB pelo service worker até o
// usuário confirmar a captura (sobrevive ao redirecionamento para o login). Design D11.

import { openDB } from "idb";

const DB_NAME = "radar-share";
const STORE = "pending";
const KEY = "latest";

export interface SharedFile {
  name: string;
  type: string;
  blob: Blob;
}

export interface SharedPayload {
  title?: string;
  text?: string;
  url?: string;
  files: SharedFile[];
  createdAt: number;
}

function db() {
  return openDB(DB_NAME, 1, {
    upgrade(d) {
      d.createObjectStore(STORE);
    },
  });
}

export async function saveShared(payload: SharedPayload): Promise<void> {
  await (await db()).put(STORE, payload, KEY);
}

export async function loadShared(): Promise<SharedPayload | undefined> {
  return (await db()).get(STORE, KEY);
}

export async function clearShared(): Promise<void> {
  await (await db()).delete(STORE, KEY);
}

/** Junta título, texto e URL compartilhados num único texto de captura. */
export function sharedText(p: SharedPayload): string {
  const text = p.text?.trim() ?? "";
  const parts: string[] = [];
  // Título e URL só entram se ainda não estiverem no texto (apps costumam repetir).
  if (p.title?.trim() && !text.includes(p.title.trim())) parts.push(p.title.trim());
  if (text) parts.push(text);
  if (p.url?.trim() && !text.includes(p.url.trim())) parts.push(p.url.trim());
  return parts.join("\n");
}

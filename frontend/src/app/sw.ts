/// <reference lib="webworker" />
// Service worker do PWA (Serwist). Compilado para public/sw.js no `next build`.
// - Precache da casca (assets do Next) e da página /offline.
// - /api/* nunca vem do cache: dados acadêmicos sempre frescos (NetworkOnly).
// - Navegação sem rede cai em /offline.
// - POST /share-target (Web Share Target) grava o conteúdo no IndexedDB e redireciona
//   para /?share=pending, onde o painel de captura abre preenchido (design D11).

import { defaultCache } from "@serwist/next/worker";
import type { PrecacheEntry, SerwistGlobalConfig } from "serwist";
import { NetworkOnly, Serwist } from "serwist";

import { saveShared, type SharedFile } from "@/lib/share-store";

declare global {
  interface WorkerGlobalScope extends SerwistGlobalConfig {
    __SW_MANIFEST: (PrecacheEntry | string)[] | undefined;
  }
}

declare const self: ServiceWorkerGlobalScope;

const MAX_SHARED_FILES = 1; // a captura aceita um arquivo por envio

async function handleShare(request: Request): Promise<Response> {
  try {
    const form = await request.formData();
    const str = (k: string) => {
      const v = form.get(k);
      return typeof v === "string" && v.trim() ? v : undefined;
    };
    const files: SharedFile[] = form
      .getAll("files")
      .filter((f): f is File => f instanceof File && f.size > 0)
      .slice(0, MAX_SHARED_FILES)
      .map((f) => ({ name: f.name || "arquivo", type: f.type, blob: f }));
    await saveShared({ title: str("title"), text: str("text"), url: str("url"), files, createdAt: Date.now() });
  } catch {
    // Mesmo se a leitura falhar, levamos o usuário ao app (o painel simplesmente não abre).
  }
  return Response.redirect("/?share=pending", 303);
}

// Registrado ANTES do Serwist para tratar o POST antes de qualquer rota.
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method === "POST" && url.origin === self.location.origin && url.pathname === "/share-target") {
    event.respondWith(handleShare(event.request));
  }
});

const serwist = new Serwist({
  precacheEntries: self.__SW_MANIFEST,
  skipWaiting: true,
  clientsClaim: true,
  navigationPreload: true,
  runtimeCaching: [
    {
      matcher: ({ url, sameOrigin }) => sameOrigin && url.pathname.startsWith("/api/"),
      handler: new NetworkOnly(),
    },
    ...defaultCache,
  ],
  fallbacks: {
    entries: [{ url: "/offline", matcher: ({ request }) => request.destination === "document" }],
  },
});

serwist.addEventListeners();

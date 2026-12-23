import type { Metadata } from "next";
import { WifiOff } from "lucide-react";

export const metadata: Metadata = { title: "Sem conexão" };

// Página estática pré-cacheada pelo service worker; exibida quando a navegação falha sem rede.
export default function OfflinePage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-slate-50 px-6 text-center">
      <WifiOff className="size-12 text-indigo-600" aria-hidden />
      <h1 className="text-xl font-semibold text-slate-900">Você está sem conexão</h1>
      <p className="max-w-sm text-sm text-slate-600">
        O Radar Acadêmico precisa de internet para buscar seus prazos e materiais. Assim que a
        conexão voltar, recarregue a página.
      </p>
      {/* Recarga completa de propósito: reenvia a navegação à rede em vez do roteador do cliente. */}
      {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
      <a
        href="/"
        className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
      >
        Tentar novamente
      </a>
    </main>
  );
}

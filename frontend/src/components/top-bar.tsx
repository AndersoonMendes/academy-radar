"use client";

import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, LogOut, Plus, Radar } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

import { api } from "@/lib/api";
import { useMe } from "@/lib/queries";
import { useCapture } from "./capture/capture-context";

export function TopBar() {
  const capture = useCapture();
  const me = useMe();
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();

  async function logout() {
    await api.logout().catch(() => {});
    qc.clear();
    router.replace("/login");
  }

  const navLink = (href: string, label: string) => (
    <Link
      href={href}
      className={`rounded-md px-2 py-1 text-sm ${
        pathname === href ? "font-medium text-indigo-700" : "text-slate-600 hover:text-slate-900"
      }`}
    >
      {label}
    </Link>
  );

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center gap-2 px-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2 font-semibold" aria-label="Radar Acadêmico">
          <span className="flex size-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Radar className="size-5" aria-hidden />
          </span>
          <span className="hidden md:inline">Radar Acadêmico</span>
        </Link>
        <nav className="ml-2 flex items-center gap-1" aria-label="Principal">
          {navLink("/", "Painel")}
          <Link
            href="/disciplinas"
            className={`flex items-center gap-1 rounded-md px-2 py-1 text-sm ${
              pathname === "/disciplinas"
                ? "font-medium text-indigo-700"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <BookOpen className="size-4 sm:hidden" aria-hidden />
            <span className="hidden sm:inline">Disciplinas</span>
            <span className="sr-only sm:hidden">Disciplinas</span>
          </Link>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={() => capture.open()}
            className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white shadow-sm hover:bg-indigo-700"
          >
            <Plus className="size-4" aria-hidden />
            <span className="hidden sm:inline">Nova Captura (Colar Texto / PDF)</span>
            <span className="sm:hidden">Capturar</span>
          </button>
          {me.data && (
            <span className="hidden max-w-40 truncate text-sm text-slate-500 lg:inline" title={me.data.email}>
              {me.data.full_name}
            </span>
          )}
          <button
            onClick={logout}
            aria-label="Sair"
            className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </header>
  );
}

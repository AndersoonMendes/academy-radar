"use client";

import { useQuery } from "@tanstack/react-query";
import { LogIn, Radar } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/api";

const ERRORS: Record<string, string> = {
  consent_denied: "Você cancelou a autorização no Google. Tente de novo quando quiser.",
  invalid_state: "A sessão de login expirou ou é inválida. Tente entrar novamente.",
  oauth_failed: "Não foi possível concluir o login com o Google. Tente novamente.",
};

function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

function LoginForm() {
  const params = useSearchParams();
  const router = useRouter();
  const next = safeNext(params.get("next"));
  const callbackError = params.get("error");
  const config = useQuery({ queryKey: ["auth-config"], queryFn: api.authConfig });
  const [email, setEmail] = useState("dev@radar.local");
  const [devError, setDevError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function devLogin(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setDevError(null);
    try {
      await api.devLogin(email.trim());
      router.replace(next);
    } catch (err) {
      setDevError(err instanceof ApiError ? err.message : "Falha no login.");
      setLoading(false);
    }
  }

  const googleEnabled = config.data?.google_enabled ?? false;

  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="w-full max-w-sm rounded-2xl bg-white p-8 shadow-sm ring-1 ring-slate-200">
        <div className="mb-6 flex items-center gap-3">
          <span className="flex size-11 items-center justify-center rounded-xl bg-indigo-600 text-white">
            <Radar className="size-6" aria-hidden />
          </span>
          <div>
            <h1 className="text-xl font-semibold">Radar Acadêmico</h1>
            <p className="text-sm text-slate-500">Seus prazos em um só lugar</p>
          </div>
        </div>

        {callbackError && (
          <p role="alert" className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">
            {ERRORS[callbackError] ?? "Não foi possível entrar. Tente novamente."}
          </p>
        )}

        <a
          href={googleEnabled ? `/api/auth/google/login?next=${encodeURIComponent(next)}` : undefined}
          aria-disabled={!googleEnabled}
          className={`flex w-full items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium ${
            googleEnabled
              ? "bg-indigo-600 text-white hover:bg-indigo-700"
              : "cursor-not-allowed bg-slate-100 text-slate-400"
          }`}
        >
          <LogIn className="size-4" aria-hidden />
          Entrar com Google
        </a>
        {config.data && !googleEnabled && (
          <p className="mt-2 text-xs text-slate-500">
            O login com Google não está configurado no servidor (defina GOOGLE_CLIENT_ID,
            GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI e TOKEN_ENCRYPTION_KEY no .env).
          </p>
        )}
        {config.isError && (
          <p role="alert" className="mt-2 text-xs text-red-600">
            Não foi possível falar com o servidor. Verifique se a API está rodando.
          </p>
        )}

        {config.data?.dev_login_enabled && (
          <form onSubmit={devLogin} className="mt-6 border-t border-slate-100 pt-6">
            <label htmlFor="dev-email" className="mb-1 block text-xs font-medium text-slate-600">
              Login de desenvolvimento
            </label>
            <div className="flex gap-2">
              <input
                id="dev-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={loading}
                className="rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
              >
                Entrar
              </button>
            </div>
            {devError && <p className="mt-2 text-xs text-red-600">{devError}</p>}
          </form>
        )}
      </div>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}

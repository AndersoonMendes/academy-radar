"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { loadShared, sharedText } from "@/lib/share-store";
import { useCapture } from "./capture-context";

/** Ao abrir `/?share=pending` (vindo do Web Share Target), abre a Nova Captura preenchida
 * com o conteúdo guardado pelo service worker no IndexedDB. */
function Receiver() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const capture = useCapture();
  const pending = params.get("share") === "pending";

  useEffect(() => {
    if (!pending) return;
    let cancelled = false;
    loadShared()
      .then((payload) => {
        if (cancelled || !payload) return;
        const f = payload.files[0];
        capture.open({
          text: sharedText(payload),
          file: f ? new File([f.blob], f.name, { type: f.type }) : undefined,
          fromShare: true,
        });
      })
      .catch(() => {})
      .finally(() => router.replace(pathname));
    return () => {
      cancelled = true;
    };
  }, [pending, capture, router, pathname]);

  return null;
}

export function ShareReceiver() {
  return (
    <Suspense>
      <Receiver />
    </Suspense>
  );
}

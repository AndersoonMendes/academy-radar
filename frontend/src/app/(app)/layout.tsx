"use client";

import type { ReactNode } from "react";

import { CaptureProvider } from "@/components/capture/capture-context";
import { ShareReceiver } from "@/components/capture/share-receiver";
import { TopBar } from "@/components/top-bar";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <CaptureProvider>
      <TopBar />
      <ShareReceiver />
      <main className="mx-auto max-w-7xl px-3 py-4 sm:px-6 sm:py-6">{children}</main>
    </CaptureProvider>
  );
}

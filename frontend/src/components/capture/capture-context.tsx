"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

import { CapturePanel } from "./capture-panel";

export interface CapturePrefill {
  text?: string;
  file?: File;
  fromShare?: boolean;
}

interface CaptureApi {
  open: (prefill?: CapturePrefill) => void;
}

const CaptureContext = createContext<CaptureApi>({ open: () => {} });

export function useCapture() {
  return useContext(CaptureContext);
}

export function CaptureProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<{ open: boolean; prefill?: CapturePrefill; key: number }>({
    open: false,
    key: 0,
  });

  const open = useCallback(
    (prefill?: CapturePrefill) => setState((s) => ({ open: true, prefill, key: s.key + 1 })),
    [],
  );
  const value = useMemo(() => ({ open }), [open]);

  return (
    <CaptureContext.Provider value={value}>
      {children}
      {state.open && (
        <CapturePanel
          key={state.key}
          prefill={state.prefill}
          onClose={() => setState((s) => ({ ...s, open: false }))}
        />
      )}
    </CaptureContext.Provider>
  );
}

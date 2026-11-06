import { useEffect, useLayoutEffect, useReducer, useRef } from "react";
import type { Application } from "../types";

interface AutomaticScannerOptions {
  application: (Pick<Application, "id" | "cv_id" | "updated_at" | "scanner_status"> & {
    scanner_result?: Application["scanner_result"];
  }) | null;
  onScan: () => Promise<unknown>;
  enabled?: boolean;
}

/** Refresh saved inputs once after changes settle; leave failures for Retry. */
export function useAutomaticScanner({ application, onScan, enabled = true }: AutomaticScannerOptions) {
  const scanRef = useRef(onScan);
  const attemptedRef = useRef<string | null>(null);
  const runningRef = useRef(false);
  const mountedRef = useRef(false);
  const [settled, markSettled] = useReducer((value: number) => value + 1, 0);
  const status = application?.scanner_status ?? (application?.scanner_result ? "current" : "not_scanned");
  const key = application?.cv_id && status !== "current"
    ? JSON.stringify([application.id, application.cv_id, application.updated_at, status])
    : null;

  useLayoutEffect(() => { scanRef.current = onScan; }, [onScan]);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    if (!enabled || !key || runningRef.current || attemptedRef.current === key) return;
    const timer = window.setTimeout(() => {
      attemptedRef.current = key;
      runningRef.current = true;
      void scanRef.current().catch(() => {
        // The owning scanner UI displays its error and provides manual retry.
        // A failed or incomplete analysis must not create an automatic loop.
      }).finally(() => {
        runningRef.current = false;
        if (mountedRef.current) markSettled();
      });
    }, 1_000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [enabled, key, settled]);
}

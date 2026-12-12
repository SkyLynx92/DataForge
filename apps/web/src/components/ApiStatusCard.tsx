"use client";

import { useCallback, useEffect, useState } from "react";

import { fetchApiHealth } from "@/lib/api";

const HEALTH_TIMEOUT_MS = 10_000;

type HealthState = "loading" | "connected" | "error";

export function ApiStatusCard() {
  const [state, setState] = useState<HealthState>("loading");

  const checkHealth = useCallback(async (signal?: AbortSignal) => {
    setState("loading");
    const requestController = new AbortController();
    let timedOut = false;
    const timeoutId = window.setTimeout(() => {
      timedOut = true;
      requestController.abort();
    }, HEALTH_TIMEOUT_MS);

    const handleCallerAbort = () => {
      requestController.abort();
    };
    if (signal) {
      if (signal.aborted) {
        window.clearTimeout(timeoutId);
        return;
      }
      signal.addEventListener("abort", handleCallerAbort, { once: true });
    }

    try {
      await fetchApiHealth(requestController.signal);
      if (signal?.aborted) {
        return;
      }
      setState("connected");
    } catch (error) {
      if (signal?.aborted) {
        return;
      }
      const reportedError = timedOut
        ? new Error(`API health check timed out after ${HEALTH_TIMEOUT_MS}ms.`)
        : error;
      console.error("[Zelphi] API health check failed:", reportedError);
      setState("error");
    } finally {
      window.clearTimeout(timeoutId);
      signal?.removeEventListener("abort", handleCallerAbort);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void checkHealth(controller.signal);
    return () => controller.abort();
  }, [checkHealth]);

  const unavailableMessage =
    process.env.NODE_ENV === "production"
      ? "Zelphi is temporarily unavailable. Please try again shortly."
      : "We're having trouble connecting to the Zelphi service right now. Please try again in a moment.";

  const statusPillClass =
    state === "connected"
      ? "border-emerald-200 bg-[#E6F4EC] text-[#006239] dark:border-[#3ECF8E]/30 dark:bg-[#006239]/15 dark:text-[#3ECF8E]"
      : state === "loading"
        ? "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800/60 dark:bg-amber-950/40 dark:text-amber-300"
        : "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800/70 dark:bg-rose-950/50 dark:text-rose-300";

  const statusDotClass =
    state === "connected"
      ? "bg-[#006239] dark:bg-[#3ECF8E]"
      : state === "loading"
        ? "bg-amber-500 dark:bg-amber-400"
        : "bg-rose-600 dark:bg-rose-400";

  const statusLabel =
    state === "connected"
      ? "Connected"
      : state === "loading"
        ? "Connecting..."
        : "Disconnected";

  return (
    <section
      aria-labelledby="api-status-heading"
      className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] px-5 py-3.5 shadow-sm dark:border-[#232323] dark:bg-[#171717]"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h2
              id="api-status-heading"
              className="text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]"
            >
              Connection
            </h2>
            <span
              aria-live="polite"
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${statusPillClass}`}
            >
              <span
                aria-hidden="true"
                className={`inline-block h-2 w-2 rounded-full ${statusDotClass}`}
              />
              <span>{statusLabel}</span>
            </span>
          </div>

          {state === "error" ? (
            <p role="alert" className="mt-1.5 text-xs text-rose-700 dark:text-rose-300">
              {unavailableMessage}
            </p>
          ) : null}
        </div>

        <button
          type="button"
          disabled={state === "loading"}
          onClick={() => void checkHealth()}
          className="shrink-0 rounded-lg border border-[#D6D0C2] bg-[#FCFBF8] px-3 py-1.5 text-xs font-medium text-[#5E5A50] hover:bg-[#F0ECE3] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#006239] disabled:cursor-not-allowed disabled:opacity-60 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C] dark:focus-visible:outline-[#3ECF8E]"
        >
          {state === "loading" ? "Refreshing..." : "Refresh"}
        </button>
      </div>
    </section>
  );
}

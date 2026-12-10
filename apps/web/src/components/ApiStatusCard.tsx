"use client";

import { useCallback, useEffect, useState } from "react";

import { fetchApiHealth, type HealthResponse } from "@/lib/api";

const HEALTH_TIMEOUT_MS = 10_000;

type HealthState =
  | { status: "loading" }
  | { status: "connected"; data: HealthResponse }
  | { status: "error" };

export function ApiStatusCard() {
  const [state, setState] = useState<HealthState>({ status: "loading" });

  const checkHealth = useCallback(async (signal?: AbortSignal) => {
    setState({ status: "loading" });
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
      const data = await fetchApiHealth(requestController.signal);
      if (signal?.aborted) {
        return;
      }
      setState({ status: "connected", data });
    } catch (error) {
      if (signal?.aborted) {
        return;
      }
      const reportedError = timedOut
        ? new Error(`API health check timed out after ${HEALTH_TIMEOUT_MS}ms.`)
        : error;
      console.error("[Zelphi] API health check failed:", reportedError);
      setState({ status: "error" });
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

  return (
    <section
      aria-labelledby="api-status-heading"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2
            id="api-status-heading"
            className="text-base font-semibold text-slate-900 dark:text-[#EDEDED]"
          >
            Backend API Health
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-[#898989]">
            Live connection status for the Zelphi analysis service.
          </p>
        </div>

        <button
          type="button"
          disabled={state.status === "loading"}
          onClick={() => void checkHealth()}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#006239] disabled:cursor-not-allowed disabled:opacity-60 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C] dark:focus-visible:outline-[#3ECF8E]"
        >
          Recheck connection
        </button>
      </div>

      <div className="mt-4" aria-live="polite">
        {state.status === "loading" ? (
          <p className="text-sm text-slate-600 dark:text-[#898989]">
            Checking backend connectivity…
          </p>
        ) : null}

        {state.status === "connected" ? (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950 dark:border-[#3ECF8E]/30 dark:bg-[#006239]/15 dark:text-[#3ECF8E]">
            <div className="flex items-center gap-2 font-medium">
              <span
                aria-hidden="true"
                className="inline-block h-2.5 w-2.5 rounded-full bg-[#006239] dark:bg-[#3ECF8E]"
              />
              <span>Connected</span>
            </div>
            <dl className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="text-xs text-emerald-800 dark:text-[#3ECF8E]">Service</dt>
                <dd className="font-medium">{state.data.service}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800 dark:text-[#3ECF8E]">Version</dt>
                <dd className="font-medium">{state.data.version}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800 dark:text-[#3ECF8E]">Environment</dt>
                <dd className="font-medium">{state.data.environment}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800 dark:text-[#3ECF8E]">Timestamp</dt>
                <dd className="truncate font-mono text-xs">{state.data.timestamp}</dd>
              </div>
            </dl>
          </div>
        ) : null}

        {state.status === "error" ? (
          <div
            role="alert"
            className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-800/80 dark:bg-amber-950/60 dark:text-amber-100"
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="font-semibold">Unable to connect to Zelphi</p>
                <p className="mt-1 text-amber-900 dark:text-amber-200">{unavailableMessage}</p>
              </div>
              <button
                type="button"
                onClick={() => void checkHealth()}
                className="shrink-0 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-medium text-amber-950 hover:bg-amber-100/70 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#006239] dark:border-amber-700 dark:bg-amber-900/50 dark:text-amber-100 dark:hover:bg-amber-900/80 dark:focus-visible:outline-[#3ECF8E]"
              >
                Retry connection
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}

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
      console.error("[DataForge] API health check failed:", reportedError);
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
      ? "DataForge is temporarily unavailable. Please try again shortly."
      : "We're having trouble connecting to the DataForge service right now. Please try again in a moment.";

  return (
    <section
      aria-labelledby="api-status-heading"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2
            id="api-status-heading"
            className="text-base font-semibold text-slate-900 dark:text-slate-50"
          >
            Backend API Health
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Live connection status for the DataForge analysis service.
          </p>
        </div>

        <button
          type="button"
          disabled={state.status === "loading"}
          onClick={() => void checkHealth()}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 dark:focus-visible:outline-indigo-400"
        >
          Recheck connection
        </button>
      </div>

      <div className="mt-4" aria-live="polite">
        {state.status === "loading" ? (
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Checking backend connectivity…
          </p>
        ) : null}

        {state.status === "connected" ? (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950 dark:border-emerald-800/80 dark:bg-emerald-950/60 dark:text-emerald-100">
            <div className="flex items-center gap-2 font-medium">
              <span
                aria-hidden="true"
                className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-600 dark:bg-emerald-400"
              />
              <span>Connected</span>
            </div>
            <dl className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="text-xs text-emerald-800 dark:text-emerald-300">Service</dt>
                <dd className="font-medium">{state.data.service}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800 dark:text-emerald-300">Version</dt>
                <dd className="font-medium">{state.data.version}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800 dark:text-emerald-300">Environment</dt>
                <dd className="font-medium">{state.data.environment}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800 dark:text-emerald-300">Timestamp</dt>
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
                <p className="font-semibold">Unable to connect to DataForge</p>
                <p className="mt-1 text-amber-900 dark:text-amber-200">{unavailableMessage}</p>
              </div>
              <button
                type="button"
                onClick={() => void checkHealth()}
                className="shrink-0 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-medium text-amber-950 hover:bg-amber-100/70 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 dark:border-amber-700 dark:bg-amber-900/50 dark:text-amber-100 dark:hover:bg-amber-900/80 dark:focus-visible:outline-indigo-400"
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

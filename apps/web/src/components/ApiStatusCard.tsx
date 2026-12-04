"use client";

import { useCallback, useEffect, useState } from "react";

import { fetchApiHealth, getApiBaseUrl, type HealthResponse } from "@/lib/api";

type HealthState =
  | { status: "loading" }
  | { status: "connected"; data: HealthResponse }
  | { status: "error"; message: string };

export function ApiStatusCard() {
  const [state, setState] = useState<HealthState>({ status: "loading" });

  const checkHealth = useCallback(async (signal?: AbortSignal) => {
    setState({ status: "loading" });
    try {
      const data = await fetchApiHealth(signal);
      setState({ status: "connected", data });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }
      const message =
        error instanceof Error ? error.message : "Unable to reach the FastAPI service.";
      setState({ status: "error", message });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void checkHealth(controller.signal);
    return () => controller.abort();
  }, [checkHealth]);

  const apiBaseUrl = getApiBaseUrl();

  return (
    <section
      aria-labelledby="api-status-heading"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 id="api-status-heading" className="text-base font-semibold text-slate-900">
            Backend API Health
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Target endpoint:{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-800">
              {apiBaseUrl}/api/v1/health
            </code>
          </p>
        </div>

        <button
          type="button"
          onClick={() => void checkHealth()}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600"
        >
          Recheck connection
        </button>
      </div>

      <div className="mt-4" aria-live="polite">
        {state.status === "loading" ? (
          <p className="text-sm text-slate-600">Checking backend connectivity…</p>
        ) : null}

        {state.status === "connected" ? (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950">
            <div className="flex items-center gap-2 font-medium">
              <span
                aria-hidden="true"
                className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-600"
              />
              <span>Connected</span>
            </div>
            <dl className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="text-xs text-emerald-800">Service</dt>
                <dd className="font-medium">{state.data.service}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Version</dt>
                <dd className="font-medium">{state.data.version}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Environment</dt>
                <dd className="font-medium">{state.data.environment}</dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Timestamp</dt>
                <dd className="truncate font-mono text-xs">{state.data.timestamp}</dd>
              </div>
            </dl>
          </div>
        ) : null}

        {state.status === "error" ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
            <p className="font-medium">Backend unreachable</p>
            <p className="mt-1 text-amber-900">{state.message}</p>
            <p className="mt-2 text-xs text-amber-900">
              Start the API locally with{" "}
              <code className="rounded bg-amber-100 px-1.5 py-0.5">
                uv run uvicorn services.api.app.main:app --reload --port 8000
              </code>
              .
            </p>
          </div>
        ) : null}
      </div>
    </section>
  );
}

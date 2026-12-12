"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { useAuth } from "@/components/AuthProvider";
import {
  getExperimentInferenceSchema,
  listExperiments,
  predictWithExperiment,
  type ExperimentRecord,
  type InferenceFeatureSchema,
  type InferenceSchemaResponse,
  type PredictResponse,
} from "@/lib/api";

function formatModelName(name: string | null): string {
  if (!name) return "—";
  return name
    .split("_")
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function buildDefaultFormValues(features: InferenceFeatureSchema[]): Record<string, string> {
  const values: Record<string, string> = {};
  for (const feat of features) {
    values[feat.name] =
      feat.default_value !== null && feat.default_value !== undefined
        ? String(feat.default_value)
        : "";
  }
  return values;
}

export function PlaygroundWorkspace() {
  const { user, accessToken, loading: authLoading } = useAuth();
  const searchParams = useSearchParams();
  const requestedExperimentId = searchParams.get("experimentId") ?? "";

  const [experiments, setExperiments] = useState<ExperimentRecord[]>([]);
  const [selectedExperimentId, setSelectedExperimentId] = useState<string>("");
  const [schema, setSchema] = useState<InferenceSchemaResponse | null>(null);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [prediction, setPrediction] = useState<PredictResponse | null>(null);

  const [loadingList, setLoadingList] = useState(false);
  const [loadingSchema, setLoadingSchema] = useState(false);
  const [predicting, setPredicting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadSucceededExperiments = useCallback(
    async (signal?: AbortSignal) => {
      if (!accessToken) {
        setExperiments([]);
        return;
      }
      setLoadingList(true);
      setErrorMessage(null);
      try {
        const result = await listExperiments(accessToken, {
          status: "succeeded",
          limit: 100,
          signal,
        });
        const usable = result.items.filter((exp) => Boolean(exp.artifact_path));
        setExperiments(usable);
        setSelectedExperimentId((prev) => {
          if (requestedExperimentId && usable.some((e) => e.id === requestedExperimentId)) {
            return requestedExperimentId;
          }
          if (prev && usable.some((e) => e.id === prev)) {
            return prev;
          }
          return usable[0]?.id ?? "";
        });
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setErrorMessage(
          error instanceof Error ? error.message : "Failed to load trained models.",
        );
      } finally {
        setLoadingList(false);
      }
    },
    [accessToken, requestedExperimentId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSucceededExperiments(controller.signal);
    return () => controller.abort();
  }, [loadSucceededExperiments]);

  useEffect(() => {
    if (!accessToken || !selectedExperimentId) {
      setSchema(null);
      setFormValues({});
      setPrediction(null);
      return;
    }

    const controller = new AbortController();
    setLoadingSchema(true);
    setErrorMessage(null);
    setPrediction(null);

    void getExperimentInferenceSchema(accessToken, selectedExperimentId, controller.signal)
      .then((loaded) => {
        setSchema(loaded);
        setFormValues(buildDefaultFormValues(loaded.features));
      })
      .catch((error) => {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setSchema(null);
        setFormValues({});
        setErrorMessage(
          error instanceof Error ? error.message : "Failed to load model input schema.",
        );
      })
      .finally(() => {
        setLoadingSchema(false);
      });

    return () => controller.abort();
  }, [accessToken, selectedExperimentId]);

  const selectedExperiment = useMemo(
    () => experiments.find((exp) => exp.id === selectedExperimentId) ?? null,
    [experiments, selectedExperimentId],
  );

  function handleResetDefaults() {
    if (!schema) return;
    setFormValues(buildDefaultFormValues(schema.features));
    setPrediction(null);
    setErrorMessage(null);
  }

  async function handleRunPrediction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !selectedExperimentId || !schema) return;

    setPredicting(true);
    setErrorMessage(null);
    try {
      const payload: Record<string, string | number | null> = {};
      for (const feat of schema.features) {
        const raw = (formValues[feat.name] ?? "").trim();
        if (!raw) {
          payload[feat.name] = null;
        } else if (feat.kind === "numeric") {
          const parsed = Number(raw);
          payload[feat.name] = Number.isNaN(parsed) ? raw : parsed;
        } else {
          payload[feat.name] = raw;
        }
      }
      const result = await predictWithExperiment(accessToken, selectedExperimentId, payload);
      setPrediction(result);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to run prediction.");
    } finally {
      setPredicting(false);
    }
  }

  if (authLoading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
        Checking authentication status…
      </div>
    );
  }

  if (!user || !accessToken) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
        <h1 className="text-xl font-semibold text-slate-900 dark:text-[#EDEDED]">
          Interactive Inference Playground
        </h1>
        <p className="mt-2 text-sm text-slate-600 dark:text-[#898989]">
          Sign in to test your trained Zelphi models interactively with live feature inputs.
        </p>
        <Link
          href="/auth"
          className="mt-4 inline-block rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-sm font-medium text-white hover:bg-[#007746] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
        >
          Go to sign in
        </Link>
      </section>
    );
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-5 dark:border-[#2A2A2A]">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[#006239] dark:text-[#3ECF8E]">
            Live Model Inference
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900 dark:text-[#EDEDED]">
            Interactive Inference Playground
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-[#898989]">
            Select any trained model and enter feature values to preview real-time predictions
            through its fitted preprocessing pipeline.
          </p>
        </div>

        <Link
          href="/experiments"
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
        >
          Back to Experiments
        </Link>
      </header>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>
      ) : null}

      {loadingList ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
          Loading trained models…
        </div>
      ) : experiments.length === 0 ? (
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
          <h2 className="text-base font-semibold text-slate-900 dark:text-[#EDEDED]">
            No trained models ready for inference yet
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-[#898989]">
            Train a classification or regression model inside any dataset&apos;s Model Lab to test
            live predictions here.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Link
              href="/projects"
              className="rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-xs font-medium text-white hover:bg-[#007746] dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
            >
              Open Projects
            </Link>
            <Link
              href="/datasets"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
            >
              Browse Datasets
            </Link>
          </div>
        </section>
      ) : (
        <>
          <section
            aria-label="Model selection"
            className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]"
          >
            <div className="grid gap-4 lg:grid-cols-4 lg:items-end">
              <div className="lg:col-span-2">
                <label
                  htmlFor="playground-model-select"
                  className="block text-xs font-medium text-slate-700 dark:text-[#A1A1A1]"
                >
                  Trained Experiment
                </label>
                <select
                  id="playground-model-select"
                  value={selectedExperimentId}
                  onChange={(e) => setSelectedExperimentId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#006239] focus:outline-none dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:focus:border-[#3ECF8E]"
                >
                  {experiments.map((exp) => (
                    <option key={exp.id} value={exp.id}>
                      {exp.name} ({exp.task_type} · {exp.target_column})
                    </option>
                  ))}
                </select>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 dark:border-[#2A2A2A] dark:bg-[#232323]">
                <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-[#898989]">
                  Task &amp; Target
                </p>
                <p className="mt-0.5 text-sm font-medium text-slate-900 dark:text-[#EDEDED]">
                  <span className="capitalize">
                    {schema?.task_type ?? selectedExperiment?.task_type ?? "—"}
                  </span>{" "}
                  ·{" "}
                  <span className="font-mono text-xs">
                    {schema?.target_column ?? selectedExperiment?.target_column ?? "—"}
                  </span>
                </p>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 dark:border-[#2A2A2A] dark:bg-[#232323]">
                <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-[#898989]">
                  Best Model
                </p>
                <p className="mt-0.5 text-sm font-medium text-[#006239] dark:text-[#3ECF8E]">
                  {formatModelName(
                    schema?.best_model_name ?? selectedExperiment?.best_model_name ?? null,
                  )}
                </p>
              </div>
            </div>
          </section>

          <div className="grid gap-6 lg:grid-cols-12">
            <section
              aria-label="Feature inputs"
              className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717] lg:col-span-7"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4 dark:border-[#2A2A2A]">
                <div>
                  <h2 className="text-base font-semibold text-slate-900 dark:text-[#EDEDED]">
                    Feature Inputs
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-[#898989]">
                    Pre-filled with training imputer defaults. Leave blank to test missing-value
                    imputation.
                  </p>
                </div>
                {schema ? (
                  <button
                    type="button"
                    onClick={handleResetDefaults}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
                  >
                    Reset to Defaults
                  </button>
                ) : null}
              </div>

              {loadingSchema ? (
                <p className="mt-4 text-sm text-slate-600 dark:text-[#898989]">
                  Loading feature schema…
                </p>
              ) : schema ? (
                <form onSubmit={(e) => void handleRunPrediction(e)} className="mt-5 space-y-5">
                  <div className="grid gap-4 sm:grid-cols-2">
                    {schema.features.map((feat) => {
                      const inputId = `feat-${feat.name}`;
                      const value = formValues[feat.name] ?? "";
                      return (
                        <div key={feat.name}>
                          <label
                            htmlFor={inputId}
                            className="flex items-center justify-between gap-2 text-xs font-medium text-slate-700 dark:text-[#A1A1A1]"
                          >
                            <span className="truncate font-mono">{feat.name}</span>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] uppercase text-slate-600 dark:bg-[#232323] dark:text-[#898989]">
                              {feat.kind}
                            </span>
                          </label>

                          {feat.kind === "categorical" && feat.options && feat.options.length > 0 ? (
                            <select
                              id={inputId}
                              value={value}
                              onChange={(e) =>
                                setFormValues((prev) => ({
                                  ...prev,
                                  [feat.name]: e.target.value,
                                }))
                              }
                              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-[#006239] focus:outline-none dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:focus:border-[#3ECF8E]"
                            >
                              <option value="">— Missing / Impute —</option>
                              {feat.options.map((opt) => (
                                <option key={opt} value={opt}>
                                  {opt}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <input
                              id={inputId}
                              type={feat.kind === "numeric" ? "number" : "text"}
                              step={feat.kind === "numeric" ? "any" : undefined}
                              value={value}
                              placeholder={feat.kind === "numeric" ? "Enter number…" : "Enter value…"}
                              onChange={(e) =>
                                setFormValues((prev) => ({
                                  ...prev,
                                  [feat.name]: e.target.value,
                                }))
                              }
                              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#006239] focus:outline-none dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:placeholder:text-[#898989] dark:focus:border-[#3ECF8E]"
                            />
                          )}
                        </div>
                      );
                    })}
                  </div>

                  <div className="flex justify-end border-t border-slate-100 pt-4 dark:border-[#2A2A2A]">
                    <button
                      type="submit"
                      disabled={predicting || loadingSchema}
                      className="rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-5 py-2 text-sm font-medium text-white hover:bg-[#007746] disabled:cursor-not-allowed disabled:opacity-50 dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
                    >
                      {predicting ? "Running Prediction…" : "Run Prediction"}
                    </button>
                  </div>
                </form>
              ) : (
                <p className="mt-4 text-sm text-slate-600 dark:text-[#898989]">
                  Select a trained model to inspect its input schema.
                </p>
              )}
            </section>

            <section
              aria-label="Prediction result"
              className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717] lg:col-span-5"
            >
              <h2 className="border-b border-slate-100 pb-4 text-base font-semibold text-slate-900 dark:border-[#2A2A2A] dark:text-[#EDEDED]">
                Prediction Result
              </h2>

              {!prediction ? (
                <div className="mt-6 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600 dark:border-[#333333] dark:bg-[#232323]/60 dark:text-[#898989]">
                  Adjust feature values on the left and click{" "}
                  <span className="font-medium text-slate-900 dark:text-[#EDEDED]">
                    Run Prediction
                  </span>{" "}
                  to inspect the model output.
                </div>
              ) : (
                <div className="mt-5 space-y-5">
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 dark:border-[#3ECF8E]/30 dark:bg-[#006239]/15">
                    <p className="text-xs font-medium uppercase tracking-wide text-[#006239] dark:text-[#3ECF8E]">
                      Predicted {prediction.target_column}
                    </p>
                    <p className="mt-2 text-2xl font-bold tracking-tight text-slate-900 dark:text-[#EDEDED]">
                      {typeof prediction.predicted_value === "number"
                        ? prediction.predicted_value.toLocaleString(undefined, {
                            maximumFractionDigits: 4,
                          })
                        : String(prediction.predicted_value)}
                    </p>
                  </div>

                  {prediction.probabilities && prediction.probabilities.length > 0 ? (
                    <div className="space-y-3">
                      <p className="text-xs font-semibold uppercase tracking-wide text-slate-600 dark:text-[#A1A1A1]">
                        Class Probabilities
                      </p>
                      <ul className="space-y-2.5">
                        {prediction.probabilities.map((entry) => {
                          const pct = Math.max(0, Math.min(100, entry.probability * 100));
                          return (
                            <li key={entry.label} className="space-y-1">
                              <div className="flex items-center justify-between text-xs">
                                <span className="font-medium text-slate-800 dark:text-[#EDEDED]">
                                  {entry.label}
                                </span>
                                <span className="font-mono text-slate-600 dark:text-[#A1A1A1]">
                                  {pct.toFixed(1)}%
                                </span>
                              </div>
                              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-[#232323]">
                                <div
                                  className="h-full rounded-full bg-[#006239] transition-all dark:bg-[#3ECF8E]"
                                  style={{ width: `${pct.toFixed(1)}%` }}
                                />
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ) : null}

                  {prediction.contributions && prediction.contributions.length > 0 ? (
                    <div className="space-y-3 border-t border-slate-100 pt-4 dark:border-[#2A2A2A]">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-wide text-slate-600 dark:text-[#A1A1A1]">
                          Top Prediction Drivers
                        </p>
                        <p className="text-[11px] text-slate-500 dark:text-[#898989]">
                          Why this prediction? Impact vs. training baseline default.
                        </p>
                      </div>
                      {(() => {
                        const maxAbs = Math.max(
                          ...prediction.contributions.map((c) => Math.abs(c.impact)),
                          1e-6,
                        );
                        return (
                          <ul className="space-y-2.5">
                            {prediction.contributions.map((driver) => {
                              const isPositive = driver.impact >= 0;
                              const pctWidth = Math.max(
                                4,
                                Math.min(100, (Math.abs(driver.impact) / maxAbs) * 100),
                              );
                              const formattedImpact =
                                prediction.task_type === "classification"
                                  ? `${isPositive ? "+" : ""}${(driver.impact * 100).toFixed(1)}%`
                                  : `${isPositive ? "+" : ""}${driver.impact.toFixed(2)}`;
                              const inputVal =
                                driver.value === null ? "Missing" : String(driver.value);
                              const baselineVal =
                                driver.baseline_value === null
                                  ? "Missing"
                                  : String(driver.baseline_value);

                              return (
                                <li key={driver.feature} className="space-y-1">
                                  <div className="flex items-center justify-between gap-2 text-xs">
                                    <div className="min-w-0 truncate">
                                      <span className="font-mono font-medium text-slate-900 dark:text-[#EDEDED]">
                                        {driver.feature}
                                      </span>
                                      <span className="ml-1.5 text-[11px] text-slate-500 dark:text-[#898989]">
                                        {inputVal} vs. {baselineVal}
                                      </span>
                                    </div>
                                    <span
                                      className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold ${
                                        isPositive
                                          ? "bg-emerald-50 text-[#006239] dark:bg-[#006239]/15 dark:text-[#3ECF8E]"
                                          : "bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-400"
                                      }`}
                                    >
                                      {formattedImpact}
                                    </span>
                                  </div>
                                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-[#232323]">
                                    <div
                                      className={`h-full rounded-full transition-all ${
                                        isPositive
                                          ? "bg-[#006239] dark:bg-[#3ECF8E]"
                                          : "bg-rose-600 dark:bg-rose-400"
                                      }`}
                                      style={{ width: `${pctWidth.toFixed(1)}%` }}
                                    />
                                  </div>
                                </li>
                              );
                            })}
                          </ul>
                        );
                      })()}
                    </div>
                  ) : null}

                  {prediction.warnings.length > 0 ? (
                    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950 dark:border-amber-800/80 dark:bg-amber-950/60 dark:text-amber-200">
                      {prediction.warnings.map((w) => (
                        <p key={w}>{w}</p>
                      ))}
                    </div>
                  ) : null}
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}

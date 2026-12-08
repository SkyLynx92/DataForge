"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuth } from "@/components/AuthProvider";
import {
  createProjectReport,
  deleteReport,
  downloadReportPdf,
  listDatasetExperiments,
  listProjectDatasets,
  listProjectReports,
  listProjects,
  listReports,
  type Dataset,
  type ExperimentRecord,
  type Project,
  type ReportRecord,
  type ReportType,
} from "@/lib/api";

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ReportsWorkspace({
  initialProjectId,
  initialDatasetId,
}: {
  initialProjectId?: string;
  initialDatasetId?: string;
}) {
  const { user, accessToken, loading: authLoading } = useAuth();

  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState(initialProjectId ?? "");
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [selectedDatasetId, setSelectedDatasetId] = useState(initialDatasetId ?? "");
  const [experiments, setExperiments] = useState<ExperimentRecord[]>([]);
  const [selectedExperimentId, setSelectedExperimentId] = useState("");

  const [title, setTitle] = useState("");
  const [reportType, setReportType] = useState<ReportType>("full");
  const [includeProfile, setIncludeProfile] = useState(true);
  const [includeEda, setIncludeEda] = useState(true);
  const [includeExperiment, setIncludeExperiment] = useState(true);
  const [includeAiSummary, setIncludeAiSummary] = useState(true);

  const [reports, setReports] = useState<ReportRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadInitialData = useCallback(
    async (signal?: AbortSignal) => {
      if (!accessToken) return;
      setLoading(true);
      setErrorMessage(null);
      try {
        const [projRes, reportsRes] = await Promise.all([
          listProjects(accessToken, { signal }),
          initialProjectId
            ? listProjectReports(accessToken, initialProjectId, signal)
            : listReports(accessToken, signal),
        ]);
        setProjects(projRes.items);
        setReports(reportsRes.items);
        if (projRes.items.length > 0) {
          setSelectedProjectId((prev) => prev || projRes.items[0].id);
        }
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setErrorMessage(error instanceof Error ? error.message : "Failed to load reports.");
      } finally {
        setLoading(false);
      }
    },
    [accessToken, initialProjectId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadInitialData(controller.signal);
    return () => controller.abort();
  }, [loadInitialData]);

  useEffect(() => {
    if (!accessToken || !selectedProjectId) {
      setDatasets([]);
      return;
    }
    const controller = new AbortController();
    void listProjectDatasets(accessToken, selectedProjectId, { signal: controller.signal })
      .then((res) => {
        setDatasets(res.items);
        if (initialDatasetId && res.items.some((ds) => ds.id === initialDatasetId)) {
          setSelectedDatasetId(initialDatasetId);
        } else if (res.items.length > 0) {
          setSelectedDatasetId((prev) =>
            res.items.some((ds) => ds.id === prev) ? prev : res.items[0].id,
          );
        } else {
          setSelectedDatasetId("");
        }
      })
      .catch((error) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setErrorMessage(error instanceof Error ? error.message : "Failed to load datasets.");
      });
    return () => controller.abort();
  }, [accessToken, selectedProjectId, initialDatasetId]);

  useEffect(() => {
    if (!accessToken || !selectedDatasetId) {
      setExperiments([]);
      setSelectedExperimentId("");
      return;
    }
    const controller = new AbortController();
    void listDatasetExperiments(accessToken, selectedDatasetId, controller.signal)
      .then((res) => {
        const succeeded = res.items.filter((exp) => exp.status === "succeeded");
        setExperiments(succeeded);
        setSelectedExperimentId(succeeded[0]?.id ?? "");
      })
      .catch((error) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setErrorMessage(error instanceof Error ? error.message : "Failed to load experiments.");
      });
    return () => controller.abort();
  }, [accessToken, selectedDatasetId]);

  async function handleGenerateReport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !selectedProjectId || !selectedDatasetId) {
      setErrorMessage("Select a project and dataset before generating a report.");
      return;
    }
    setGenerating(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const created = await createProjectReport(accessToken, selectedProjectId, {
        dataset_id: selectedDatasetId,
        experiment_id: selectedExperimentId || null,
        title: title.trim() || null,
        report_type: reportType,
        include_profile: includeProfile,
        include_eda: includeEda,
        include_experiment: includeExperiment && Boolean(selectedExperimentId),
        include_ai_summary: includeAiSummary,
      });
      setReports((prev) => [created, ...prev]);
      setTitle("");
      setStatusMessage(`Generated PDF report "${created.title}".`);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to generate report.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleDownload(report: ReportRecord) {
    if (!accessToken) return;
    setDownloadingId(report.id);
    setErrorMessage(null);
    try {
      const blob = await downloadReportPdf(accessToken, report.id);
      const safeName = report.title.replace(/[^A-Za-z0-9._-]+/g, "_") || "dataforge_report";
      triggerBlobDownload(blob, `${safeName}.pdf`);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to download PDF.");
    } finally {
      setDownloadingId(null);
    }
  }

  async function handleDelete(reportId: string) {
    if (!accessToken) return;
    setErrorMessage(null);
    try {
      await deleteReport(accessToken, reportId);
      setReports((prev) => prev.filter((item) => item.id !== reportId));
      setStatusMessage("Report deleted.");
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to delete report.");
    }
  }

  if (authLoading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
        Checking authentication status…
      </div>
    );
  }

  if (!user || !accessToken) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <h1 className="text-xl font-semibold text-slate-900 dark:text-slate-50">
          Reports &amp; Exports
        </h1>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          Sign in to build deterministic PDF reports and manage exported summaries.
        </p>
        <Link
          href="/auth"
          className="mt-4 inline-block rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 dark:bg-indigo-600 dark:text-white dark:hover:bg-indigo-500"
        >
          Go to sign in
        </Link>
      </section>
    );
  }

  return (
    <div className="space-y-6">
      {!initialDatasetId ? (
        <header className="border-b border-slate-200 pb-5 dark:border-slate-800">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
            Reports &amp; Exports
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Compile deterministic profiling, EDA, and experiment results into reproducible PDF
            reports with optional grounded Groq AI executive summaries.
          </p>
        </header>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>
      ) : null}

      {statusMessage ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900 dark:border-emerald-800/80 dark:bg-emerald-950/60 dark:text-emerald-200"
        >
          {statusMessage}
        </div>
      ) : null}

      <form
        onSubmit={(e) => void handleGenerateReport(e)}
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
      >
        <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">
          Report Builder
        </h2>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {!initialProjectId ? (
            <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
              Project
              <select
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              >
                {projects.length === 0 ? (
                  <option value="">No projects found</option>
                ) : (
                  projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))
                )}
              </select>
            </label>
          ) : null}

          {!initialDatasetId ? (
            <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
              Dataset
              <select
                value={selectedDatasetId}
                onChange={(e) => setSelectedDatasetId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              >
                {datasets.length === 0 ? (
                  <option value="">No datasets in project</option>
                ) : (
                  datasets.map((ds) => (
                    <option key={ds.id} value={ds.id}>
                      {ds.name}
                    </option>
                  ))
                )}
              </select>
            </label>
          ) : null}

          <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
            Experiment (optional)
            <select
              value={selectedExperimentId}
              onChange={(e) => setSelectedExperimentId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            >
              <option value="">None</option>
              {experiments.map((exp) => (
                <option key={exp.id} value={exp.id}>
                  {exp.name} ({exp.task_type})
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">
            Report Type
            <select
              value={reportType}
              onChange={(e) => setReportType(e.target.value as ReportType)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
            >
              <option value="full">Full Analysis &amp; ML Report</option>
              <option value="profile_eda">Profiling &amp; EDA Only</option>
              <option value="experiment">Experiment Evaluation Only</option>
            </select>
          </label>

          <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 sm:col-span-2">
            Report Title (optional)
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Q4 Churn Baseline Evaluation Report"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100 dark:placeholder:text-slate-500"
            />
          </label>
        </div>

        <div className="flex flex-wrap gap-4 text-xs text-slate-700 dark:text-slate-300">
          <label className="inline-flex items-center gap-2">
            <input
              type="checkbox"
              checked={includeProfile}
              onChange={(e) => setIncludeProfile(e.target.checked)}
              className="accent-indigo-600 dark:accent-indigo-400"
            />
            Include Profiling Summary
          </label>
          <label className="inline-flex items-center gap-2">
            <input
              type="checkbox"
              checked={includeEda}
              onChange={(e) => setIncludeEda(e.target.checked)}
              className="accent-indigo-600 dark:accent-indigo-400"
            />
            Include EDA Highlights
          </label>
          <label className="inline-flex items-center gap-2">
            <input
              type="checkbox"
              checked={includeExperiment}
              onChange={(e) => setIncludeExperiment(e.target.checked)}
              className="accent-indigo-600 dark:accent-indigo-400"
            />
            Include Selected Experiment Metrics
          </label>
          <label className="inline-flex items-center gap-2 font-medium text-indigo-900 dark:text-indigo-300">
            <input
              type="checkbox"
              checked={includeAiSummary}
              onChange={(e) => setIncludeAiSummary(e.target.checked)}
              className="accent-indigo-600 dark:accent-indigo-400"
            />
            Include Grounded AI-Assisted Executive Summary (falls back safely if unavailable)
          </label>
        </div>

        <button
          type="submit"
          disabled={generating || !selectedProjectId || !selectedDatasetId}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-indigo-600 dark:text-white dark:hover:bg-indigo-500"
        >
          {generating ? "Building PDF Report…" : "Generate PDF Report"}
        </button>
      </form>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-base font-semibold text-slate-900 dark:text-slate-50">
          Generated Reports
        </h2>

        {loading ? (
          <p className="mt-3 text-sm text-slate-600 dark:text-slate-400">Loading reports…</p>
        ) : reports.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">
            No generated reports yet. Use the Report Builder above to compile a PDF report.
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-100 dark:divide-slate-800">
            {reports.map((report) => (
              <li key={report.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {report.title}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                      {report.report_type}
                    </span>
                    {report.include_ai_summary ? (
                      <span
                        className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                          report.sections_json.ai_assisted_used
                            ? "bg-indigo-100 text-indigo-900 dark:bg-indigo-950/70 dark:text-indigo-200"
                            : "bg-amber-100 text-amber-900 dark:bg-amber-950/70 dark:text-amber-200"
                        }`}
                      >
                        {report.sections_json.ai_assisted_used
                          ? `AI-Assisted (${report.ai_model ?? "Groq AI"})`
                          : "Deterministic Fallback"}
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    Size: {formatBytes(report.file_size_bytes)} · Created:{" "}
                    {new Date(report.created_at).toLocaleString()}
                  </p>
                </div>

                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={downloadingId === report.id}
                    onClick={() => void handleDownload(report)}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                  >
                    {downloadingId === report.id ? "Downloading…" : "Download PDF"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDelete(report.id)}
                    className="rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50 dark:border-rose-800/80 dark:bg-slate-900 dark:text-rose-300 dark:hover:bg-rose-950/60"
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

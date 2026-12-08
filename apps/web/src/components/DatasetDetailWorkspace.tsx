"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/AuthProvider";
import { DatasetEdaPanel } from "@/components/DatasetEdaPanel";
import { DatasetModelLabPanel } from "@/components/DatasetModelLabPanel";
import { DatasetPreprocessingPanel } from "@/components/DatasetPreprocessingPanel";
import { DatasetProfilePanel } from "@/components/DatasetProfilePanel";
import { ReportsWorkspace } from "@/components/ReportsWorkspace";
import {
  getDataset,
  getDatasetPreview,
  updateDatasetSchema,
  type Dataset,
  type DatasetPreviewResponse,
  type SemanticDataType,
} from "@/lib/api";

const PREVIEW_PAGE_SIZE = 100;
const SEMANTIC_TYPES: SemanticDataType[] = [
  "numeric",
  "categorical",
  "boolean",
  "datetime",
  "text",
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DatasetDetailWorkspace({ datasetId }: { datasetId: string }) {
  const { user, accessToken, loading: authLoading } = useAuth();

  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [preview, setPreview] = useState<DatasetPreviewResponse | null>(null);
  const [offset, setOffset] = useState(0);
  const [activeTab, setActiveTab] = useState<
    "preview" | "schema" | "profile" | "eda" | "preprocessing" | "model_lab" | "reports"
  >("preview");
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [savingCol, setSavingCol] = useState<string | null>(null);
  const [schemaMessage, setSchemaMessage] = useState<string | null>(null);

  const loadDatasetAndPreview = useCallback(
    async (pageOffset: number, signal?: AbortSignal) => {
      if (!accessToken) return;
      setLoading(true);
      setErrorMessage(null);
      try {
        const [ds, prev] = await Promise.all([
          getDataset(accessToken, datasetId, signal),
          getDatasetPreview(accessToken, datasetId, {
            offset: pageOffset,
            limit: PREVIEW_PAGE_SIZE,
            signal,
          }),
        ]);
        setDataset(ds);
        setPreview(prev);
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        setErrorMessage(error instanceof Error ? error.message : "Failed to load dataset.");
      } finally {
        setLoading(false);
      }
    },
    [accessToken, datasetId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadDatasetAndPreview(offset, controller.signal);
    return () => controller.abort();
  }, [loadDatasetAndPreview, offset]);

  async function handleTypeChange(columnName: string, selectedValue: string) {
    if (!accessToken) return;
    const overrideValue: SemanticDataType | null =
      selectedValue === "auto" ? null : (selectedValue as SemanticDataType);
    setSavingCol(columnName);
    setSchemaMessage(null);
    setErrorMessage(null);
    try {
      const updated = await updateDatasetSchema(accessToken, datasetId, {
        [columnName]: overrideValue,
      });
      setDataset(updated);
      setSchemaMessage(`Updated column "${columnName}" type.`);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to update column type.");
    } finally {
      setSavingCol(null);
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
          Dataset Inspection
        </h1>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          Sign in to inspect dataset rows and column schemas.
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

  const columns = dataset?.schema_json?.columns ?? preview?.columns ?? [];
  const totalRows = dataset?.row_count ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + PREVIEW_PAGE_SIZE < totalRows;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <Link href="/datasets" className="hover:text-slate-800 dark:hover:text-slate-200">
          Datasets
        </Link>
        <span>/</span>
        <span className="font-medium text-slate-800 dark:text-slate-200">
          {dataset?.name ?? "Inspection"}
        </span>
      </div>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading && !dataset ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading dataset preview and schema…
        </div>
      ) : dataset ? (
        <>
          <header className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-5 dark:border-slate-800">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
                {dataset.name}
              </h1>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Original file stored privately and immutably ({dataset.storage_path})
              </p>
            </div>
            <Link
              href={`/projects/${dataset.project_id}`}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              Back to project
            </Link>
          </header>

          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <dt className="text-xs text-slate-500 dark:text-slate-400">Rows</dt>
              <dd className="mt-1 text-lg font-semibold text-slate-900 dark:text-slate-50">
                {dataset.row_count?.toLocaleString() ?? "—"}
              </dd>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <dt className="text-xs text-slate-500 dark:text-slate-400">Columns</dt>
              <dd className="mt-1 text-lg font-semibold text-slate-900 dark:text-slate-50">
                {dataset.column_count ?? "—"}
              </dd>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <dt className="text-xs text-slate-500 dark:text-slate-400">File Size</dt>
              <dd className="mt-1 text-lg font-semibold text-slate-900 dark:text-slate-50">
                {formatBytes(dataset.file_size_bytes)}
              </dd>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
              <dt className="text-xs text-slate-500 dark:text-slate-400">Memory Estimate</dt>
              <dd className="mt-1 text-lg font-semibold text-slate-900 dark:text-slate-50">
                {dataset.schema_json
                  ? formatBytes(dataset.schema_json.memory_estimate_bytes)
                  : "—"}
              </dd>
            </div>
          </dl>

          <div
            className="flex gap-2 overflow-x-auto border-b border-slate-200 dark:border-slate-800"
            role="tablist"
            aria-label="Dataset views"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "preview"}
              onClick={() => setActiveTab("preview")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "preview"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              Data Preview
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "schema"}
              onClick={() => setActiveTab("schema")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "schema"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              Schema &amp; Types ({columns.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "profile"}
              onClick={() => setActiveTab("profile")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "profile"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              Data Profile
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "eda"}
              onClick={() => setActiveTab("eda")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "eda"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              EDA Workspace
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "preprocessing"}
              onClick={() => setActiveTab("preprocessing")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "preprocessing"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              Cleaning &amp; Preprocessing
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "model_lab"}
              onClick={() => setActiveTab("model_lab")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "model_lab"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              Model Lab
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "reports"}
              onClick={() => setActiveTab("reports")}
              className={`whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium ${
                activeTab === "reports"
                  ? "border-slate-900 text-slate-900 dark:border-indigo-400 dark:text-slate-50"
                  : "border-transparent text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              Reports
            </button>
          </div>

          {activeTab === "preview" ? (
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-400">
                <span>
                  Showing rows {totalRows === 0 ? 0 : offset + 1}–
                  {Math.min(offset + (preview?.rows.length ?? 0), totalRows)} of{" "}
                  {totalRows.toLocaleString()}
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={!hasPrev || loading}
                    onClick={() => setOffset((prev) => Math.max(0, prev - PREVIEW_PAGE_SIZE))}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={!hasNext || loading}
                    onClick={() => setOffset((prev) => prev + PREVIEW_PAGE_SIZE)}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                  >
                    Next
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs dark:divide-slate-800">
                  <thead className="bg-slate-50 dark:bg-slate-800/70">
                    <tr>
                      {columns.map((col) => (
                        <th
                          key={col.name}
                          className="whitespace-nowrap px-4 py-3 font-semibold text-slate-900 dark:text-slate-100"
                        >
                          <div>{col.name}</div>
                          <span className="mt-0.5 inline-block rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-medium text-slate-700 dark:bg-slate-700 dark:text-slate-200">
                            {col.effective_type}
                          </span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {(preview?.rows ?? []).map((row, rowIdx) => (
                      <tr key={rowIdx} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                        {columns.map((col) => {
                          const cell = row[col.name];
                          return (
                            <td
                              key={col.name}
                              className="max-w-xs truncate whitespace-nowrap px-4 py-2 text-slate-700 dark:text-slate-300"
                            >
                              {cell === null || cell === undefined ? (
                                <span className="rounded bg-amber-50 px-1.5 py-0.5 font-mono text-[10px] text-amber-800 dark:bg-amber-950/70 dark:text-amber-200">
                                  null
                                </span>
                              ) : (
                                String(cell)
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : activeTab === "schema" ? (
            <section className="space-y-4">
              {schemaMessage ? (
                <p
                  role="status"
                  className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900 dark:border-emerald-800/80 dark:bg-emerald-950/60 dark:text-emerald-200"
                >
                  {schemaMessage}
                </p>
              ) : null}

              <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900">
                <table className="min-w-full divide-y divide-slate-200 text-left text-sm dark:divide-slate-800">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-600 dark:bg-slate-800/70 dark:text-slate-300">
                    <tr>
                      <th className="px-4 py-3">Column</th>
                      <th className="px-4 py-3">Safe ID</th>
                      <th className="px-4 py-3">Nulls</th>
                      <th className="px-4 py-3">Inferred</th>
                      <th className="px-4 py-3">Effective Type</th>
                      <th className="px-4 py-3">Override</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                    {columns.map((col) => (
                      <tr key={col.name} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                        <td className="px-4 py-3 font-medium text-slate-900 dark:text-slate-100">
                          {col.name}
                        </td>
                        <td className="px-4 py-3 font-mono text-slate-600 dark:text-slate-400">
                          {col.safe_name}
                        </td>
                        <td className="px-4 py-3 text-slate-700 dark:text-slate-300">
                          {col.null_count}
                        </td>
                        <td className="px-4 py-3 text-slate-700 dark:text-slate-300">
                          {col.inferred_type}
                        </td>
                        <td className="px-4 py-3">
                          <span className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-800 dark:bg-indigo-950/70 dark:text-indigo-200">
                            {col.effective_type}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <label htmlFor={`override-${col.safe_name}`} className="sr-only">
                            Override type for {col.name}
                          </label>
                          <select
                            id={`override-${col.safe_name}`}
                            aria-label={`Override type for ${col.name}`}
                            disabled={savingCol === col.name}
                            value={col.override_type ?? "auto"}
                            onChange={(e) => void handleTypeChange(col.name, e.target.value)}
                            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
                          >
                            <option value="auto">Auto ({col.inferred_type})</option>
                            {SEMANTIC_TYPES.map((typeOption) => (
                              <option key={typeOption} value={typeOption}>
                                {typeOption}
                              </option>
                            ))}
                          </select>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : activeTab === "profile" ? (
            <DatasetProfilePanel datasetId={datasetId} accessToken={accessToken} />
          ) : activeTab === "eda" ? (
            <DatasetEdaPanel datasetId={datasetId} accessToken={accessToken} />
          ) : activeTab === "preprocessing" ? (
            <DatasetPreprocessingPanel
              datasetId={datasetId}
              accessToken={accessToken}
              columns={columns}
            />
          ) : activeTab === "model_lab" ? (
            <DatasetModelLabPanel
              datasetId={datasetId}
              accessToken={accessToken}
              columns={columns}
            />
          ) : (
            <ReportsWorkspace
              initialProjectId={dataset.project_id}
              initialDatasetId={dataset.id}
            />
          )}
        </>
      ) : null}
    </div>
  );
}

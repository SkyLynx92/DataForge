"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { AiExplanationCard } from "@/components/AiExplanationCard";
import { useTheme } from "@/components/ThemeProvider";
import {
  ApiError,
  exportDatasetAnalysis,
  getAnalysisJob,
  getDatasetEda,
  startDatasetEda,
  type AnalysisJob,
  type DatasetEdaResult,
} from "@/lib/api";
import { getChartTheme } from "@/lib/theme";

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

function correlationCellClass(value: number | null): string {
  if (value === null) return "bg-[#F0ECE3] text-[#5E5A50] dark:bg-[#1F1F1F] dark:text-[#898989]";
  const absVal = Math.abs(value);
  if (absVal >= 0.7) {
    return value >= 0
      ? "bg-[#006239] text-white dark:bg-[#3ECF8E] dark:text-[#121212]"
      : "bg-rose-600 text-white dark:bg-rose-500 dark:text-white";
  }
  if (absVal >= 0.35) {
    return value >= 0
      ? "bg-emerald-100 text-emerald-950 dark:bg-[#006239]/20 dark:text-[#3ECF8E]"
      : "bg-rose-100 text-rose-950 dark:bg-rose-900/70 dark:text-rose-100";
  }
  return "bg-[#F0ECE3] text-[#5E5A50] dark:bg-[#232323] dark:text-[#A1A1A1]";
}

export function DatasetEdaPanel({
  datasetId,
  accessToken,
}: {
  datasetId: string;
  accessToken: string;
}) {
  const { resolvedTheme } = useTheme();
  const chartTheme = getChartTheme(resolvedTheme);
  const tooltipContentStyle = {
    backgroundColor: chartTheme.tooltipBackground,
    borderColor: chartTheme.tooltipBorder,
    borderRadius: "0.5rem",
    color: chartTheme.tooltipText,
    fontSize: "12px",
  };
  const tooltipLabelStyle = { color: chartTheme.tooltipLabel, fontWeight: 600 };
  const tooltipItemStyle = { color: chartTheme.tooltipText };
  const [result, setResult] = useState<DatasetEdaResult | null>(null);
  const [activeJob, setActiveJob] = useState<AnalysisJob | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [selectedHistCol, setSelectedHistCol] = useState<string>("");
  const [selectedCatCol, setSelectedCatCol] = useState<string>("");
  const [scatterX, setScatterX] = useState<string>("");
  const [scatterY, setScatterY] = useState<string>("");

  const loadLatestEda = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setErrorMessage(null);
      try {
        const res = await getDatasetEda(accessToken, datasetId, signal);
        setResult(res);
        if (res.eda.histograms.length > 0) {
          setSelectedHistCol((prev) => prev || res.eda.histograms[0].column);
        }
        if (res.eda.categorical_bars.length > 0) {
          setSelectedCatCol((prev) => prev || res.eda.categorical_bars[0].column);
        }
        if (res.eda.scatter_plots.length > 0) {
          setScatterX((prev) => prev || res.eda.scatter_plots[0].x_column);
          setScatterY((prev) => prev || res.eda.scatter_plots[0].y_column);
        }
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        if (error instanceof ApiError && error.status === 404) {
          setResult(null);
          return;
        }
        setErrorMessage(error instanceof Error ? error.message : "Failed to load EDA results.");
      } finally {
        setLoading(false);
      }
    },
    [accessToken, datasetId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadLatestEda(controller.signal);
    return () => controller.abort();
  }, [loadLatestEda]);

  useEffect(() => {
    if (!activeJob || (activeJob.status !== "queued" && activeJob.status !== "running")) {
      return;
    }
    const timer = window.setTimeout(() => {
      void getAnalysisJob(accessToken, activeJob.id)
        .then((updated) => {
          setActiveJob(updated);
          if (updated.status === "succeeded") {
            void loadLatestEda();
          } else if (updated.status === "failed") {
            setErrorMessage(updated.error_message_safe ?? "EDA job failed.");
          }
        })
        .catch((err) => {
          setErrorMessage(err instanceof Error ? err.message : "Failed to poll EDA job.");
        });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [accessToken, activeJob, loadLatestEda]);

  async function handleRunEda(customX?: string, customY?: string) {
    setErrorMessage(null);
    try {
      const job = await startDatasetEda(accessToken, datasetId, {
        selectedX: customX || undefined,
        selectedY: customY || undefined,
      });
      setActiveJob(job);
      if (job.status === "succeeded") {
        await loadLatestEda();
      } else if (job.status === "failed") {
        setErrorMessage(job.error_message_safe ?? "EDA job failed.");
      }
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : "Failed to start EDA job.");
    }
  }

  const isRunning = activeJob?.status === "queued" || activeJob?.status === "running";
  const activeHist =
    result?.eda.histograms.find((h) => h.column === selectedHistCol) ?? result?.eda.histograms[0];
  const activeCat =
    result?.eda.categorical_bars.find((c) => c.column === selectedCatCol) ??
    result?.eda.categorical_bars[0];
  const activeScatter = result?.eda.scatter_plots[0] ?? null;

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
        <div>
          <h2 className="text-base font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
            Exploratory Data Analysis
          </h2>
          <p className="mt-1 text-xs text-[#5E5A50] dark:text-[#898989]">
            Histograms, box plot summaries, categorical frequencies, correlation heatmaps, and
            scatter plots generated by backend Python services.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {result ? (
            <>
              <button
                type="button"
                onClick={() => {
                  void exportDatasetAnalysis(accessToken, datasetId, "csv", "eda")
                    .then((blob) => triggerBlobDownload(blob, "eda_analysis.csv"))
                    .catch((err) =>
                      setErrorMessage(err instanceof Error ? err.message : "Export failed."),
                    );
                }}
                className="rounded-lg border border-[#D6D0C2] bg-[#FCFBF8] px-3 py-2 text-xs font-medium text-[#5E5A50] hover:bg-[#F0ECE3] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
              >
                Export EDA CSV
              </button>
              <button
                type="button"
                onClick={() => {
                  void exportDatasetAnalysis(accessToken, datasetId, "json", "eda")
                    .then((blob) => triggerBlobDownload(blob, "eda_analysis.json"))
                    .catch((err) =>
                      setErrorMessage(err instanceof Error ? err.message : "Export failed."),
                    );
                }}
                className="rounded-lg border border-[#D6D0C2] bg-[#FCFBF8] px-3 py-2 text-xs font-medium text-[#5E5A50] hover:bg-[#F0ECE3] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
              >
                Export EDA JSON
              </button>
            </>
          ) : null}
          <button
            type="button"
            disabled={isRunning}
            onClick={() => void handleRunEda(scatterX, scatterY)}
            className="rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-sm font-medium text-white hover:bg-[#004F2E] disabled:opacity-50 dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
          >
            {isRunning ? "Generating EDA…" : result ? "Regenerate EDA" : "Generate EDA"}
          </button>
        </div>
      </div>

      {isRunning && activeJob ? (
        <div
          role="status"
          className="rounded-xl border border-emerald-200 bg-[#E6F4EC] p-4 text-sm dark:border-[#3ECF8E]/30 dark:bg-[#006239]/15"
        >
          <div className="flex items-center justify-between font-medium text-emerald-950 dark:text-[#3ECF8E]">
            <span>EDA job ({activeJob.status})</span>
            <span>{activeJob.progress}%</span>
          </div>
          <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-emerald-200 dark:bg-[#006239]/25">
            <div
              className="h-full bg-[#006239] transition-all dark:bg-[#3ECF8E]"
              style={{ width: `${activeJob.progress}%` }}
            />
          </div>
        </div>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading && !result ? (
        <div className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 text-sm text-[#5E5A50] dark:border-[#2A2A2A] dark:bg-[#171717] dark:text-[#898989]">
          Loading EDA visualizations…
        </div>
      ) : !result ? (
        <div className="rounded-xl border border-dashed border-[#D6D0C2] bg-[#FCFBF8] p-8 text-center text-sm text-[#5E5A50] dark:border-[#333333] dark:bg-[#171717] dark:text-[#898989]">
          No EDA visualizations generated yet. Click <strong>Generate EDA</strong> above to compute
          chart summaries.
        </div>
      ) : (
        <div className="space-y-6">
          {result.eda.sampled ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950 dark:border-amber-800/80 dark:bg-amber-950/60 dark:text-amber-200">
              Showing deterministic sample of{" "}
              <strong>{result.eda.analyzed_row_count.toLocaleString()}</strong> rows out of{" "}
              <strong>{result.eda.total_row_count.toLocaleString()}</strong> total rows for fast
              interactive EDA.
            </div>
          ) : null}

          <div className="grid gap-6 lg:grid-cols-2">
            {activeHist ? (
              <article className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
                <div className="mb-4 flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                    Numeric Histogram
                  </h3>
                  <select
                    aria-label="Histogram column"
                    value={activeHist.column}
                    onChange={(e) => setSelectedHistCol(e.target.value)}
                    className="rounded-md border border-[#D6D0C2] bg-[#FCFBF8] px-2 py-1 text-xs text-[#1F1E1B] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED]"
                  >
                    {result.eda.histograms.map((h) => (
                      <option key={h.column} value={h.column}>
                        {h.column}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={activeHist.bins}>
                      <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
                      <XAxis
                        dataKey="label"
                        stroke={chartTheme.axis}
                        tick={{ fill: chartTheme.tick, fontSize: 10 }}
                      />
                      <YAxis
                        stroke={chartTheme.axis}
                        tick={{ fill: chartTheme.tick, fontSize: 11 }}
                      />
                      <Tooltip
                        contentStyle={tooltipContentStyle}
                        labelStyle={tooltipLabelStyle}
                        itemStyle={tooltipItemStyle}
                        cursor={{ fill: chartTheme.cursorFill }}
                      />
                      <Bar dataKey="count" fill={chartTheme.primarySeries} radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </article>
            ) : null}

            {activeCat ? (
              <article className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
                <div className="mb-4 flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                    Top Categories ({activeCat.unique_count} unique)
                  </h3>
                  <select
                    aria-label="Categorical column"
                    value={activeCat.column}
                    onChange={(e) => setSelectedCatCol(e.target.value)}
                    className="rounded-md border border-[#D6D0C2] bg-[#FCFBF8] px-2 py-1 text-xs text-[#1F1E1B] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED]"
                  >
                    {result.eda.categorical_bars.map((c) => (
                      <option key={c.column} value={c.column}>
                        {c.column}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={activeCat.bars}>
                      <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
                      <XAxis
                        dataKey="category"
                        stroke={chartTheme.axis}
                        tick={{ fill: chartTheme.tick, fontSize: 11 }}
                      />
                      <YAxis
                        stroke={chartTheme.axis}
                        tick={{ fill: chartTheme.tick, fontSize: 11 }}
                      />
                      <Tooltip
                        contentStyle={tooltipContentStyle}
                        labelStyle={tooltipLabelStyle}
                        itemStyle={tooltipItemStyle}
                        cursor={{ fill: chartTheme.cursorFill }}
                      />
                      <Bar
                        dataKey="count"
                        fill={chartTheme.secondarySeries}
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </article>
            ) : null}
          </div>

          {result.eda.box_plots.length > 0 ? (
            <article className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
              <h3 className="mb-3 text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                Box Plot Quartiles &amp; Whiskers
              </h3>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {result.eda.box_plots.map((bp) => (
                  <div
                    key={bp.column}
                    className="rounded-lg border border-[#E4DFD3] bg-[#F0ECE3] p-3 text-xs dark:border-[#2A2A2A] dark:bg-[#1F1F1F]"
                  >
                    <div className="flex items-center justify-between font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                      <span>{bp.column}</span>
                      <span className="text-[#5E5A50] dark:text-[#898989]">
                        {bp.outlier_count} outliers
                      </span>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-1 text-[#5E5A50] dark:text-[#A1A1A1]">
                      <div>Min: {bp.min ?? "—"}</div>
                      <div>Max: {bp.max ?? "—"}</div>
                      <div>Q25: {bp.q25 ?? "—"}</div>
                      <div>Q75: {bp.q75 ?? "—"}</div>
                      <div>Median: {bp.median ?? "—"}</div>
                      <div>
                        Whiskers: {bp.whisker_low ?? "—"} – {bp.whisker_high ?? "—"}
                      </div>
                    </dl>
                  </div>
                ))}
              </div>
            </article>
          ) : null}

          {result.eda.correlation_matrix ? (
            <article className="space-y-3 rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
              <div>
                <h3 className="text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                  Numeric Correlation Heatmap (Pearson)
                </h3>
                <p className="mt-0.5 text-xs text-[#5E5A50] dark:text-[#898989]">
                  {result.eda.correlation_matrix.note}
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="border-collapse text-xs">
                  <thead>
                    <tr>
                      <th className="p-2 text-left text-[#5E5A50] dark:text-[#898989]">Column</th>
                      {result.eda.correlation_matrix.columns.map((col) => (
                        <th
                          key={col}
                          className="p-2 text-center font-medium text-[#5E5A50] dark:text-[#A1A1A1]"
                        >
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.eda.correlation_matrix.columns.map((rowCol, rIdx) => (
                      <tr key={rowCol}>
                        <td className="p-2 font-medium text-[#1F1E1B] dark:text-[#EDEDED]">
                          {rowCol}
                        </td>
                        {result.eda.correlation_matrix!.matrix[rIdx].map((cellVal, cIdx) => (
                          <td
                            key={`${rowCol}-${cIdx}`}
                            className={`border border-white p-2 text-center font-mono dark:border-[#2A2A2A] ${correlationCellClass(
                              cellVal,
                            )}`}
                          >
                            {cellVal === null ? "—" : cellVal.toFixed(2)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>
          ) : null}

          {activeScatter ? (
            <article className="rounded-xl border border-[#E4DFD3] bg-[#FCFBF8] p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-[#1F1E1B] dark:text-[#EDEDED]">
                    Scatter Plot ({activeScatter.x_column} vs {activeScatter.y_column})
                  </h3>
                  <p className="text-xs text-[#5E5A50] dark:text-[#898989]">
                    Showing {activeScatter.sampled_points} of {activeScatter.total_valid_points}{" "}
                    valid points
                  </p>
                </div>
                {result.eda.numeric_columns.length >= 2 ? (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <select
                      aria-label="Scatter X column"
                      value={scatterX || activeScatter.x_column}
                      onChange={(e) => setScatterX(e.target.value)}
                      className="rounded-md border border-[#D6D0C2] bg-[#FCFBF8] px-2 py-1 text-[#1F1E1B] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED]"
                    >
                      {result.eda.numeric_columns.map((c) => (
                        <option key={c} value={c}>
                          X: {c}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Scatter Y column"
                      value={scatterY || activeScatter.y_column}
                      onChange={(e) => setScatterY(e.target.value)}
                      className="rounded-md border border-[#D6D0C2] bg-[#FCFBF8] px-2 py-1 text-[#1F1E1B] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED]"
                    >
                      {result.eda.numeric_columns.map((c) => (
                        <option key={c} value={c}>
                          Y: {c}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={isRunning}
                      onClick={() =>
                        void handleRunEda(
                          scatterX || activeScatter.x_column,
                          scatterY || activeScatter.y_column,
                        )
                      }
                      className="rounded-md border border-[#D6D0C2] bg-[#FCFBF8] px-2.5 py-1 font-medium text-[#5E5A50] hover:bg-[#F0ECE3] dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
                    >
                      Update pair
                    </button>
                  </div>
                ) : null}
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart>
                    <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.grid} />
                    <XAxis
                      type="number"
                      dataKey="x"
                      name={activeScatter.x_column}
                      stroke={chartTheme.axis}
                      tick={{ fill: chartTheme.tick, fontSize: 11 }}
                    />
                    <YAxis
                      type="number"
                      dataKey="y"
                      name={activeScatter.y_column}
                      stroke={chartTheme.axis}
                      tick={{ fill: chartTheme.tick, fontSize: 11 }}
                    />
                    <Tooltip
                      contentStyle={tooltipContentStyle}
                      labelStyle={tooltipLabelStyle}
                      itemStyle={tooltipItemStyle}
                      cursor={{ stroke: chartTheme.cursorStroke, strokeDasharray: "3 3" }}
                    />
                    <Scatter data={activeScatter.points} fill={chartTheme.primarySeries} />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </article>
          ) : null}

          <AiExplanationCard
            accessToken={accessToken}
            datasetId={datasetId}
            scope="eda"
            title="AI EDA Insights"
          />
        </div>
      )}
    </section>
  );
}

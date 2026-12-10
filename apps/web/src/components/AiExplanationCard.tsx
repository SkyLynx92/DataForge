"use client";

import { useState } from "react";

import {
  explainDataset,
  type ExplanationResponse,
  type ExplanationScope,
} from "@/lib/api";

export function AiExplanationCard({
  accessToken,
  datasetId,
  scope,
  experimentId,
  title,
  disabled = false,
  disabledReason,
}: {
  accessToken: string;
  datasetId: string;
  scope: ExplanationScope;
  experimentId?: string | null;
  title: string;
  disabled?: boolean;
  disabledReason?: string;
}) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ExplanationResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleExplain() {
    setLoading(true);
    setErrorMessage(null);
    try {
      const response = await explainDataset(accessToken, datasetId, {
        scope,
        experiment_id: experimentId ?? undefined,
        question: question.trim() || undefined,
      });
      setResult(response);
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Failed to generate grounded explanation.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-[#2A2A2A] dark:bg-[#171717]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900 dark:text-[#EDEDED]">{title}</h3>
          <p className="mt-1 text-xs text-slate-600 dark:text-[#898989]">
            Explanations run strictly server-side using compact computed summaries only—raw dataset
            rows are never uploaded to external AI providers.
          </p>
        </div>
        {result ? (
          <span
            className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
              result.is_ai_assisted
                ? "bg-emerald-100 text-emerald-900 dark:bg-[#006239]/15 dark:text-[#3ECF8E]"
                : "bg-amber-100 text-amber-900 dark:bg-amber-950/70 dark:text-amber-200"
            }`}
          >
            {result.is_ai_assisted ? "AI-Assisted" : "Deterministic Fallback"}
          </span>
        ) : null}
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <label htmlFor={`explain-question-${scope}`} className="sr-only">
          Optional question about computed results
        </label>
        <input
          id={`explain-question-${scope}`}
          type="text"
          value={question}
          disabled={disabled || loading}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Optional question about these computed metrics..."
          className="min-w-[220px] flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#006239] focus:outline-none disabled:bg-slate-50 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:placeholder:text-[#898989] dark:focus:border-[#3ECF8E] dark:disabled:bg-[#1F1F1F]"
        />
        <button
          type="button"
          disabled={disabled || loading}
          onClick={() => void handleExplain()}
          className="rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-4 py-2 text-xs font-medium text-white hover:bg-[#007746] disabled:opacity-50 dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
        >
          {loading ? "Generating..." : result ? "Regenerate AI Explanation" : "Generate AI Explanation"}
        </button>
      </div>

      {disabled && disabledReason ? (
        <p className="mt-2 text-xs text-slate-500 dark:text-[#898989]">{disabledReason}</p>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900 dark:border-rose-800/80 dark:bg-rose-950/60 dark:text-rose-200"
        >
          {errorMessage}
        </div>
      ) : null}

      {result ? (
        <div className="mt-4 space-y-3 border-t border-slate-100 pt-4 text-xs dark:border-[#2A2A2A]">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600 dark:text-[#898989]">
            <span className="font-semibold text-slate-800 dark:text-[#EDEDED]">{result.label}</span>
            {result.model_name ? (
              <span className="rounded bg-slate-100 px-2 py-0.5 font-mono dark:bg-[#232323] dark:text-[#A1A1A1]">
                model: {result.model_name}
              </span>
            ) : null}
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono dark:bg-[#232323] dark:text-[#A1A1A1]">
              prompt: {result.prompt_version}
            </span>
          </div>

          {result.fallback_used && result.fallback_reason ? (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900 dark:border-amber-800/80 dark:bg-amber-950/60 dark:text-amber-200">
              Fallback notice: {result.fallback_reason}
            </p>
          ) : null}

          <p className="leading-relaxed text-slate-800 dark:text-[#EDEDED]">{result.narrative}</p>

          {result.key_points.length > 0 ? (
            <div>
              <h4 className="font-semibold text-slate-900 dark:text-[#EDEDED]">
                Key Computed Takeaways
              </h4>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-slate-700 dark:text-[#A1A1A1]">
                {result.key_points.map((point, idx) => (
                  <li key={idx}>{point}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {result.caveats.length > 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-slate-700 dark:border-[#2A2A2A] dark:bg-[#1F1F1F] dark:text-[#A1A1A1]">
              <p className="font-semibold text-slate-800 dark:text-[#EDEDED]">
                Uncertainty &amp; Caveats
              </p>
              <ul className="mt-1 list-disc space-y-1 pl-4">
                {result.caveats.map((caveat, idx) => (
                  <li key={idx}>{caveat}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <details className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-[#2A2A2A] dark:bg-[#1F1F1F]">
            <summary className="cursor-pointer font-medium text-slate-700 dark:text-[#EDEDED]">
              Inspect grounded summary JSON sent for explanation
            </summary>
            <pre className="mt-2 max-h-60 overflow-auto rounded bg-white p-2 text-[11px] text-slate-700 dark:bg-[#232323] dark:text-[#A1A1A1]">
              {JSON.stringify(result.grounded_summary, null, 2)}
            </pre>
          </details>
        </div>
      ) : null}
    </article>
  );
}

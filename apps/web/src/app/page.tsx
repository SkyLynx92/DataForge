import { ApiStatusCard } from "@/components/ApiStatusCard";
import { AppShell } from "@/components/AppShell";

const WORKFLOW_STAGES = [
  {
    step: "1. Ingest & Validate",
    milestone: "Milestone 2",
    summary:
      "Validate CSV/XLSX structure, preserve immutable original files, and inspect inferred schemas.",
  },
  {
    step: "2. Profile & EDA",
    milestone: "Milestone 3",
    summary:
      "Compute deterministic missingness, cardinality, outliers, and aggregated chart payloads in Python.",
  },
  {
    step: "3. Leakage-Safe Baseline ML",
    milestone: "Milestones 4–5",
    summary:
      "Build reproducible scikit-learn Pipelines on train-only splits with dummy baselines and held-out metrics.",
  },
  {
    step: "4. Grounded Reports",
    milestone: "Milestone 6",
    summary:
      "Export deterministic PDF/CSV/JSON artifacts and request server-side Gemini explanations of computed results.",
  },
];

export default function HomePage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <header className="border-b border-slate-200 pb-6">
          <p className="text-xs font-semibold uppercase tracking-wider text-indigo-700">
            Milestone 0 Foundation
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
            DataForge Workspace
          </h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-600">
            Reproducible tabular data analysis and baseline machine learning. All dataset
            statistics and model metrics are computed in Python; natural-language summaries remain
            strictly grounded in computed outputs.
          </p>
        </header>

        <ApiStatusCard />

        <section aria-labelledby="workflow-heading" className="space-y-4">
          <h2 id="workflow-heading" className="text-base font-semibold text-slate-900">
            Planned Workflow Architecture
          </h2>
          <div className="grid gap-4 md:grid-cols-2">
            {WORKFLOW_STAGES.map((stage) => (
              <article
                key={stage.step}
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
              >
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-900">{stage.step}</h3>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                    {stage.milestone}
                  </span>
                </div>
                <p className="mt-2 text-sm text-slate-600">{stage.summary}</p>
              </article>
            ))}
          </div>
        </section>
      </div>
    </AppShell>
  );
}

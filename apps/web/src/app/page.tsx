import Link from "next/link";

import { ApiStatusCard } from "@/components/ApiStatusCard";
import { AppShell } from "@/components/AppShell";

const WORKFLOW_STAGES = [
  {
    step: "1. Ingest & Validate",
    milestone: "Milestones 1–2",
    summary:
      "Upload CSV/XLSX files into private Supabase Storage, preserve immutable originals, and inspect or override inferred schemas.",
  },
  {
    step: "2. Profile & EDA",
    milestone: "Milestone 3",
    summary:
      "Run background jobs to compute missingness, duplicates, IQR outliers, histograms, box plots, correlation matrices, and scatter plots.",
  },
  {
    step: "3. Preprocess & Train",
    milestone: "Milestones 4–5",
    summary:
      "Save leak-free scikit-learn ColumnTransformer pipelines, inspect target leakage risks, and benchmark baseline + ML models.",
  },
  {
    step: "4. Explain & Report",
    milestone: "Milestones 6–7",
    summary:
      "Request server-side Groq AI explanations grounded strictly in computed summaries, export CSV/JSON/models, and compile PDF reports.",
  },
];

export default function HomePage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-indigo-700">
              AI Data Analysis &amp; Baseline AutoML
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
              DataForge Workspace
            </h1>
            <p className="mt-2 max-w-3xl text-sm text-slate-600">
              Reproducible tabular data analysis and baseline machine learning. All dataset
              statistics and model metrics are computed deterministically in Python; Groq AI
              explanations remain strictly grounded in computed summaries.
            </p>
          </div>
          <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-900">
            v0.1.0 · Release Ready
          </span>
        </header>

        <ApiStatusCard />

        <section
          aria-labelledby="quickstart-heading"
          className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
        >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 id="quickstart-heading" className="text-base font-semibold text-slate-900">
                Quick-Start &amp; Sample Dataset
              </h2>
              <p className="mt-1 max-w-2xl text-sm text-slate-600">
                New to DataForge? Download the 40-row synthetic customer churn CSV below, create a
                project, and follow the guided pipeline from profiling through PDF reporting.
              </p>
            </div>
            <a
              href="/sample-datasets/customer_churn_demo.csv"
              download="customer_churn_demo.csv"
              className="rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-900 hover:bg-indigo-100"
            >
              Download Sample CSV (customer_churn_demo.csv)
            </a>
          </div>

          <div className="mt-4 flex flex-wrap gap-3">
            <Link
              href="/projects"
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
            >
              Open Projects
            </Link>
            <Link
              href="/datasets"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Browse Datasets
            </Link>
            <Link
              href="/reports"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Open Reports &amp; Exports
            </Link>
            <Link
              href="/auth"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Sign in / Account
            </Link>
          </div>
        </section>

        <section aria-labelledby="workflow-heading" className="space-y-4">
          <h2 id="workflow-heading" className="text-base font-semibold text-slate-900">
            End-to-End Workflow Architecture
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

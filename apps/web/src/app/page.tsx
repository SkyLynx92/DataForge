import Link from "next/link";

import { ApiStatusCard } from "@/components/ApiStatusCard";
import { AppShell } from "@/components/AppShell";
import { QuickStartAccountLink } from "@/components/QuickStartAccountLink";

const WORKFLOW_STAGES = [
  {
    step: "1. Ingest & Validate",
    summary:
      "Upload CSV/XLSX files into secure dataset storage, preserve immutable originals, and inspect or override inferred schemas.",
  },
  {
    step: "2. Profile & EDA",
    summary:
      "Run background jobs to compute missingness, duplicates, IQR outliers, histograms, box plots, correlation matrices, and scatter plots.",
  },
  {
    step: "3. Preprocess & Train",
    summary:
      "Save leak-free automated preprocessing and machine learning pipelines, inspect target leakage risks, and benchmark baseline + ML models.",
  },
  {
    step: "4. Explain & Report",
    summary:
      "Request AI-assisted insights and automated reporting grounded strictly in computed summaries, export CSV/JSON/models, and compile PDF reports.",
  },
];

export default function HomePage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <header className="border-b border-slate-200 pb-6 dark:border-slate-800">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-blue-700 dark:text-blue-400">
              Beyond Data. Into Intelligence.
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">
              Zelphi Workspace
            </h1>
            <p className="mt-2 max-w-3xl text-sm text-slate-600 dark:text-slate-400">
              Turn raw data into meaningful insights. Explore datasets, uncover patterns, prepare
              your data, and build machine learning models through one unified workspace.
            </p>
          </div>
        </header>

        <ApiStatusCard />

        <section
          aria-labelledby="quickstart-heading"
          className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2
                id="quickstart-heading"
                className="text-base font-semibold text-slate-900 dark:text-slate-50"
              >
                Quick-Start &amp; Sample Dataset
              </h2>
              <p className="mt-1 max-w-2xl text-sm text-slate-600 dark:text-slate-400">
                New to Zelphi? Download the 40-row synthetic customer churn CSV below, create a
                project, and follow the guided pipeline from profiling through PDF reporting.
              </p>
            </div>
            <a
              href="/sample-datasets/customer_churn_demo.csv"
              download="customer_churn_demo.csv"
              className="rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-900 hover:bg-indigo-100 dark:border-indigo-800/80 dark:bg-indigo-950/70 dark:text-indigo-200 dark:hover:bg-indigo-900/70"
            >
              Download Sample CSV (customer_churn_demo.csv)
            </a>
          </div>

          <div className="mt-4 flex flex-wrap gap-3">
            <Link
              href="/projects"
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 dark:bg-indigo-600 dark:text-white dark:hover:bg-indigo-500"
            >
              Open Projects
            </Link>
            <Link
              href="/datasets"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              Browse Datasets
            </Link>
            <Link
              href="/experiments"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              Experiments Hub
            </Link>
            <Link
              href="/reports"
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              Open Reports &amp; Exports
            </Link>
            <QuickStartAccountLink />
          </div>
        </section>

        <section aria-labelledby="workflow-heading" className="space-y-4">
          <h2
            id="workflow-heading"
            className="text-base font-semibold text-slate-900 dark:text-slate-50"
          >
            End-to-End Workflow
          </h2>
          <div className="grid gap-4 md:grid-cols-2">
            {WORKFLOW_STAGES.map((stage) => (
              <article
                key={stage.step}
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
              >
                <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-50">
                  {stage.step}
                </h3>
                <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">{stage.summary}</p>
              </article>
            ))}
          </div>
        </section>
      </div>
    </AppShell>
  );
}

import type { User } from "@supabase/supabase-js";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AiExplanationCard } from "@/components/AiExplanationCard";
import { AuthContext, type AuthContextValue } from "@/components/AuthProvider";
import { DatasetModelLabPanel } from "@/components/DatasetModelLabPanel";
import { ReportsWorkspace } from "@/components/ReportsWorkspace";
import type { ColumnSchemaItem } from "@/lib/api";

const MOCK_USER = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "alice@example.com",
} as User;

const COLUMNS: ColumnSchemaItem[] = [
  {
    name: "age",
    safe_name: "age",
    index: 0,
    inferred_type: "numeric",
    override_type: null,
    effective_type: "numeric",
    null_count: 0,
  },
  {
    name: "churn",
    safe_name: "churn",
    index: 1,
    inferred_type: "categorical",
    override_type: null,
    effective_type: "categorical",
    null_count: 0,
  },
];

function renderWithAuth(ui: React.ReactElement, overrides: Partial<AuthContextValue> = {}) {
  const value: AuthContextValue = {
    user: MOCK_USER,
    accessToken: "jwt-alice",
    loading: false,
    configured: true,
    signIn: vi.fn(),
    signUp: vi.fn(),
    signOut: vi.fn(),
    ...overrides,
  };
  return render(<AuthContext.Provider value={value}>{ui}</AuthContext.Provider>);
}

describe("Milestone 6 explanations, reports, and model export security", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders grounded AI-Assisted explanation with model, prompt version, and caveats", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          dataset_id: "ds-1",
          scope: "profile",
          experiment_id: null,
          is_ai_assisted: true,
          label: "AI-Assisted Explanation (Grounded in Computed Results)",
          model_name: "openai/gpt-oss-20b",
          prompt_version: "v1.0.0",
          narrative: "Dataset has 200 rows and 0.5% missingness.",
          key_points: ["No constant columns detected."],
          caveats: ["Correlation does not imply causation."],
          fallback_used: false,
          fallback_reason: null,
          grounded_summary: { raw_rows_included: false, dataset: { id: "ds-1" } },
          generated_at: "2026-12-05T10:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderWithAuth(
      <AiExplanationCard
        accessToken="jwt-alice"
        datasetId="ds-1"
        scope="profile"
        title="AI Profile Insights"
      />,
    );

    fireEvent.change(screen.getByPlaceholderText(/Optional question/i), {
      target: { value: "Are there quality issues?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Generate AI Explanation" }));

    await waitFor(() => {
      expect(screen.getByText("AI-Assisted")).toBeInTheDocument();
    });
    expect(screen.getByText(/model: openai\/gpt-oss-20b/i)).toBeInTheDocument();
    expect(screen.getByText(/prompt: v1.0.0/i)).toBeInTheDocument();
    expect(screen.getByText(/Dataset has 200 rows and 0.5% missingness/i)).toBeInTheDocument();
    expect(screen.getByText(/No constant columns detected/i)).toBeInTheDocument();
    expect(screen.getByText(/"raw_rows_included": false/i)).toBeInTheDocument();
  });

  it("renders deterministic fallback cleanly when Groq AI is unavailable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          dataset_id: "ds-1",
          scope: "eda",
          experiment_id: null,
          is_ai_assisted: false,
          label: "Deterministic Summary (AI Unavailable Fallback)",
          model_name: null,
          prompt_version: "v1.0.0",
          narrative: "Deterministic summary for churn.csv (200 rows, 4 columns).",
          key_points: ["Strongest linear correlation: age vs spend (r=0.61)."],
          caveats: ["Correlations do not establish causal relationships."],
          fallback_used: true,
          fallback_reason: "Groq API key is not configured on the server.",
          grounded_summary: { raw_rows_included: false },
          generated_at: "2026-12-05T10:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderWithAuth(
      <AiExplanationCard
        accessToken="jwt-alice"
        datasetId="ds-1"
        scope="eda"
        title="AI EDA Insights"
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Generate AI Explanation" }));

    await waitFor(() => {
      expect(screen.getByText("Deterministic Fallback")).toBeInTheDocument();
    });
    expect(screen.getByText(/Groq API key is not configured/i)).toBeInTheDocument();
    expect(screen.getByText(/Deterministic summary for churn\.csv/i)).toBeInTheDocument();
  });

  it("builds, lists, downloads, and deletes PDF reports in ReportsWorkspace", async () => {
    Object.defineProperty(URL, "createObjectURL", {
      value: vi.fn(() => "blob:mock-pdf"),
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: vi.fn(),
      configurable: true,
      writable: true,
    });

    const reportRecord = {
      id: "rep-1",
      project_id: "proj-1",
      dataset_id: "ds-1",
      experiment_id: "exp-1",
      owner_id: "11111111-1111-1111-1111-111111111111",
      title: "Churn Evaluation PDF",
      report_type: "full",
      sections_json: { ai_assisted_used: true },
      storage_path: "u/reports/rep-1/report.pdf",
      content_type: "application/pdf",
      file_size_bytes: 2048,
      include_ai_summary: true,
      ai_model: "openai/gpt-oss-20b",
      prompt_version: "v1.0.0",
      created_at: "2026-12-05T10:00:00Z",
    };

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/v1/projects") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "proj-1",
                owner_id: "u",
                name: "Churn Project",
                description: null,
                created_at: "2026-12-05T09:00:00Z",
                updated_at: "2026-12-05T09:00:00Z",
                archived_at: null,
              },
            ],
            limit: 50,
            offset: 0,
            count: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/reports") && method === "GET") {
        return new Response(JSON.stringify({ items: [], limit: 50, offset: 0, count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/projects/proj-1/datasets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "ds-1",
                project_id: "proj-1",
                owner_id: "u",
                name: "churn.csv",
                storage_path: "u/ds-1/churn.csv",
                file_type: "csv",
                file_size_bytes: 1024,
                row_count: 100,
                column_count: 4,
                schema_json: null,
                status: "ready",
                created_at: "2026-12-05T09:00:00Z",
              },
            ],
            limit: 50,
            offset: 0,
            count: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/datasets/ds-1/experiments")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "exp-1",
                project_id: "proj-1",
                dataset_id: "ds-1",
                owner_id: "u",
                name: "Baseline Run",
                task_type: "classification",
                target_column: "churn",
                status: "succeeded",
                config_json: {
                  task_type: "classification",
                  target_column: "churn",
                  models: ["logistic_regression"],
                  test_size: 0.2,
                  random_seed: 42,
                  stratify: true,
                  preprocessing: {},
                },
                metrics_json: null,
                best_model_name: "logistic_regression",
                artifact_path: null,
                created_at: "2026-12-05T09:00:00Z",
              },
            ],
            limit: 50,
            offset: 0,
            count: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/projects/proj-1/reports") && method === "POST") {
        return new Response(JSON.stringify(reportRecord), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/reports/rep-1/download")) {
        return new Response("%PDF-1.4\n%%EOF\n", {
          status: 200,
          headers: { "Content-Type": "application/pdf" },
        });
      }
      if (url.endsWith("/api/v1/reports/rep-1") && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      throw new Error(`Unexpected fetch: ${method} ${url}`);
    });

    renderWithAuth(<ReportsWorkspace />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Generate PDF Report" })).toBeEnabled();
    });

    fireEvent.click(screen.getByRole("button", { name: "Generate PDF Report" }));

    await waitFor(() => {
      expect(screen.getByText("Churn Evaluation PDF")).toBeInTheDocument();
    });
    expect(screen.getByText(/AI-Assisted \(openai\/gpt-oss-20b\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/api/v1/reports/rep-1/download"),
        expect.any(Object),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => {
      expect(screen.queryByText("Churn Evaluation PDF")).not.toBeInTheDocument();
    });
  });

  it("requires explicit security warning acknowledgement before downloading .joblib model artifact", async () => {
    Object.defineProperty(URL, "createObjectURL", {
      value: vi.fn(() => "blob:mock-joblib"),
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: vi.fn(),
      configurable: true,
      writable: true,
    });

    const completedExp = {
      id: "exp-1",
      project_id: "proj-1",
      dataset_id: "ds-1",
      preprocessing_config_id: null,
      job_id: "job-1",
      owner_id: "u-1",
      name: "Classification (churn)",
      task_type: "classification",
      target_column: "churn",
      status: "succeeded",
      config_json: {
        task_type: "classification",
        target_column: "churn",
        models: ["dummy_classifier", "logistic_regression"],
        test_size: 0.2,
        random_seed: 42,
        stratify: true,
        preprocessing: {},
      },
      metrics_json: {
        task_type: "classification",
        target_column: "churn",
        primary_metric: "f1_weighted",
        best_model_name: "logistic_regression",
        best_model_display_name: "Logistic Regression",
        baseline_model_name: "dummy_classifier",
        split: {
          rows_before_cleaning: 20,
          rows_after_cleaning: 20,
          train_rows: 16,
          test_rows: 4,
          train_outliers_removed: 0,
          test_size: 0.2,
          random_seed: 42,
          stratified: true,
          fitted_on_train_only: true,
        },
        class_distribution: [],
        models: [
          {
            model_name: "logistic_regression",
            display_name: "Logistic Regression",
            is_baseline: false,
            metrics: { accuracy: 0.9, f1_weighted: 0.9 },
          },
        ],
        warnings: [],
        disclosure: "Held-out test evaluation.",
      },
      best_model_name: "logistic_regression",
      artifact_path: "u-1/experiments/exp-1/best_model.joblib",
      created_at: "2026-12-05T09:00:00Z",
    };

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], limit: 50, offset: 0, count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [completedExp], limit: 50, offset: 0, count: 1 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response("joblib-binary", {
          status: 200,
          headers: { "Content-Type": "application/octet-stream" },
        }),
      );

    renderWithAuth(
      <DatasetModelLabPanel datasetId="ds-1" accessToken="jwt-alice" columns={COLUMNS} />,
    );

    const downloadBtn = await screen.findByRole("button", { name: "Download Model (.joblib)" });
    expect(downloadBtn).toBeDisabled();

    const ackCheckbox = screen.getByLabelText(
      /I understand serialized Python models should only be loaded from trusted sources/i,
    );
    fireEvent.click(ackCheckbox);
    expect(downloadBtn).toBeEnabled();

    fireEvent.click(downloadBtn);
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("acknowledge_security_warning=true"),
        expect.any(Object),
      );
    });
  });
});

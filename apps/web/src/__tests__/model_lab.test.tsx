import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DatasetModelLabPanel } from "@/components/DatasetModelLabPanel";
import type { ColumnSchemaItem } from "@/lib/api";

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

describe("DatasetModelLabPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("inspects target, starts training experiment, and renders evaluation metrics", async () => {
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
            metrics: {
              accuracy: 0.9,
              precision_weighted: 0.9,
              recall_weighted: 0.9,
              f1_macro: 0.89,
              f1_weighted: 0.9,
              roc_auc: 0.95,
              roc_auc_note: "Binary ROC-AUC computed.",
              confusion_matrix: {
                labels: ["no", "yes"],
                matrix: [
                  [2, 0],
                  [0, 2],
                ],
              },
            },
          },
        ],
        warnings: [],
        disclosure: "Evaluated strictly on held-out test rows.",
      },
      best_model_name: "logistic_regression",
      artifact_path: "u-1/experiments/exp-1/best_model.joblib",
      error_code: null,
      error_message_safe: null,
      created_at: "2026-12-05T00:00:00Z",
      started_at: null,
      finished_at: "2026-12-05T00:00:02Z",
    };

    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], limit: 50, offset: 0, count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], limit: 50, offset: 0, count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            dataset_id: "ds-1",
            target_column: "churn",
            inferred_target_type: "categorical",
            suggested_task: "classification",
            rationale: "Suggested classification because 'churn' is categorical with 2 classes.",
            row_count: 20,
            non_null_count: 20,
            null_count: 0,
            unique_count: 2,
            class_distribution: [],
            numeric_summary: null,
            imbalance_warning: null,
            leakage_warnings: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...completedExp, status: "queued", metrics_json: null }), {
          status: 202,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "job-1", progress: 100, status: "succeeded" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(completedExp), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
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
      );

    render(
      <DatasetModelLabPanel
        datasetId="ds-1"
        accessToken="token-user-a"
        columns={COLUMNS}
      />,
    );

    await screen.findByText(/No training experiments yet/i);
    fireEvent.click(screen.getByRole("button", { name: "Inspect" }));
    await screen.findByText(/Suggested classification because 'churn'/i);

    fireEvent.click(screen.getByRole("button", { name: "Start Training" }));
    await waitFor(() => {
      expect(screen.getByText(/Evaluation: Classification \(churn\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText("0.9500")).toBeInTheDocument();
    expect(screen.getByText(/Confusion Matrix/i)).toBeInTheDocument();
  });

  it("compares two historical experiments side by side", async () => {
    const expA = {
      id: "exp-a",
      project_id: "proj-1",
      dataset_id: "ds-1",
      preprocessing_config_id: null,
      job_id: "job-a",
      owner_id: "u-1",
      name: "Run A",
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
      metrics_json: null,
      best_model_name: "logistic_regression",
      artifact_path: null,
      error_code: null,
      error_message_safe: null,
      created_at: "2026-12-05T00:00:00Z",
      started_at: null,
      finished_at: null,
    };
    const expB = { ...expA, id: "exp-b", name: "Run B", best_model_name: "random_forest_classifier" };

    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], limit: 50, offset: 0, count: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [expA, expB], limit: 50, offset: 0, count: 2 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            task_type: "classification",
            primary_metric: "f1_weighted",
            items: [
              {
                experiment_id: "exp-a",
                name: "Run A",
                dataset_id: "ds-1",
                target_column: "churn",
                task_type: "classification",
                status: "succeeded",
                best_model_name: "logistic_regression",
                best_metrics: { f1_weighted: 0.85 },
                baseline_model_name: "dummy_classifier",
                baseline_metrics: { f1_weighted: 0.5 },
                created_at: "2026-12-05T00:00:00Z",
              },
              {
                experiment_id: "exp-b",
                name: "Run B",
                dataset_id: "ds-1",
                target_column: "churn",
                task_type: "classification",
                status: "succeeded",
                best_model_name: "random_forest_classifier",
                best_metrics: { f1_weighted: 0.92 },
                baseline_model_name: "dummy_classifier",
                baseline_metrics: { f1_weighted: 0.5 },
                created_at: "2026-12-05T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(
      <DatasetModelLabPanel
        datasetId="ds-1"
        accessToken="token-user-a"
        columns={COLUMNS}
      />,
    );

    await screen.findByText("Run A");
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[checkboxes.length - 2]!);
    fireEvent.click(checkboxes[checkboxes.length - 1]!);

    fireEvent.click(screen.getByRole("button", { name: /Compare Selected \(2\)/i }));
    await screen.findByText("0.9200");
    expect(screen.getByText("0.8500")).toBeInTheDocument();
  });
});

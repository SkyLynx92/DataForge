"""Unit tests for deterministic reporting, grounded summaries, CSV export, and PDF rendering."""

import csv
import io

from ml.reporting.builder import (
    build_deterministic_report_payload,
    build_grounded_summary,
    collect_package_versions,
    export_analysis_to_csv,
    export_experiment_metrics_to_csv,
)
from ml.reporting.pdf import render_report_pdf


def _sample_dataset() -> dict[str, object]:
    return {
        "id": "11111111-1111-1111-1111-111111111111",
        "name": "churn_data.csv",
        "file_type": "csv",
        "row_count": 200,
        "column_count": 4,
        "file_size_bytes": 4096,
        "schema_json": {
            "columns": [
                {"name": "age", "effective_type": "numeric", "null_count": 2},
                {"name": "monthly_spend", "effective_type": "numeric", "null_count": 0},
                {"name": "plan", "effective_type": "categorical", "null_count": 1},
                {"name": "churned", "effective_type": "boolean", "null_count": 0},
            ]
        },
    }


def _sample_profile() -> dict[str, object]:
    return {
        "summary": {
            "row_count": 200,
            "column_count": 4,
            "duplicate_row_count": 3,
            "duplicate_row_pct": 1.5,
            "total_missing_cells": 3,
            "total_missing_pct": 0.38,
            "iqr_multiplier": 1.5,
            "constant_columns": [],
            "potential_id_columns": [],
            "high_missing_columns": [],
        },
        "columns": [
            {
                "name": "age",
                "effective_type": "numeric",
                "non_null_count": 198,
                "missing_count": 2,
                "missing_pct": 1.0,
                "unique_count": 45,
                "cardinality_ratio": 0.2273,
                "is_constant": False,
                "is_potential_id": False,
                "numeric_stats": {
                    "mean": 37.5,
                    "median": 36.0,
                    "std": 10.2,
                    "min": 18.0,
                    "max": 72.0,
                    "q25": 29.0,
                    "q75": 45.0,
                    "iqr": 16.0,
                    "outlier_count": 2,
                    "outlier_pct": 1.01,
                    "skewness": 0.35,
                },
            }
        ],
    }


def _sample_eda() -> dict[str, object]:
    return {
        "total_row_count": 200,
        "analyzed_row_count": 200,
        "sampled": False,
        "numeric_columns": ["age", "monthly_spend"],
        "categorical_columns": ["plan", "churned"],
        "datetime_columns": [],
        "correlation_matrix": {
            "top_pairs": [
                {
                    "column_x": "age",
                    "column_y": "monthly_spend",
                    "correlation": 0.6123,
                    "abs_correlation": 0.6123,
                }
            ],
            "note": "Correlation measures linear association only and does not imply causation.",
        },
        "box_plots": [
            {
                "column": "age",
                "min": 18.0,
                "q25": 29.0,
                "median": 36.0,
                "q75": 45.0,
                "max": 72.0,
                "outlier_count": 2,
            }
        ],
        "categorical_bars": [
            {
                "column": "plan",
                "unique_count": 2,
                "bars": [{"category": "pro", "count": 120, "pct": 60.0}],
            }
        ],
        "scatter_plots": [],
        "time_trends": [],
    }


def _sample_experiment() -> dict[str, object]:
    return {
        "id": "22222222-2222-2222-2222-222222222222",
        "name": "Baseline Churn Model",
        "dataset_id": "11111111-1111-1111-1111-111111111111",
        "status": "succeeded",
        "task_type": "classification",
        "target_column": "churned",
        "best_model_name": "logistic_regression",
        "config_json": {
            "random_seed": 42,
            "test_size": 0.2,
            "stratify": True,
            "preprocessing": {"numeric_scaling": "standard"},
        },
        "metrics_json": {
            "primary_metric": "f1_weighted",
            "best_model_name": "logistic_regression",
            "baseline_model_name": "dummy_classifier",
            "split": {
                "train_rows": 160,
                "test_rows": 40,
                "random_seed": 42,
                "test_size": 0.2,
                "stratified": True,
                "fitted_on_train_only": True,
            },
            "models": [
                {
                    "model_name": "logistic_regression",
                    "display_name": "Logistic Regression",
                    "is_baseline": False,
                    "metrics": {"accuracy": 0.875, "f1_weighted": 0.8712},
                },
                {
                    "model_name": "dummy_classifier",
                    "display_name": "Dummy Classifier",
                    "is_baseline": True,
                    "metrics": {"accuracy": 0.6, "f1_weighted": 0.45},
                },
            ],
            "warnings": [],
            "disclosure": "Evaluated strictly on held-out test rows.",
        },
    }


def test_grounded_summary_excludes_raw_rows_and_preserves_computed_metrics() -> None:
    """Grounded summary stays compact, flags raw_rows_included=False, and retains computed stats."""
    summary = build_grounded_summary(
        dataset=_sample_dataset(),
        scope="experiment",
        profile=_sample_profile(),
        eda=_sample_eda(),
        experiment=_sample_experiment(),
        focus_columns=["age"],
    )
    assert summary["raw_rows_included"] is False
    assert "rows" not in summary["dataset"]
    assert summary["profile"]["duplicate_row_count"] == 3
    assert summary["eda"]["top_correlations"][0]["correlation"] == 0.6123
    assert summary["experiment"]["random_seed"] == 42
    assert summary["experiment"]["models"][0]["metrics"]["f1_weighted"] == 0.8712


def test_deterministic_report_and_pdf_render_exact_stored_results() -> None:
    """Deterministic report payload and PDF include dataset ID, seed, and exact metrics."""
    versions = collect_package_versions()
    assert "python" in versions and "scikit-learn" in versions

    payload = build_deterministic_report_payload(
        report_id="33333333-3333-3333-3333-333333333333",
        title="Churn Report (Special (chars) & Test)",
        report_type="full",
        project={"id": "44444444-4444-4444-4444-444444444444", "name": "Churn Study"},
        dataset=_sample_dataset(),
        profile=_sample_profile(),
        eda=_sample_eda(),
        experiment=_sample_experiment(),
        executive_summary={
            "is_ai_assisted": True,
            "label": "AI-Assisted Explanation",
            "model_name": "openai/gpt-oss-20b",
            "prompt_version": "v1.0.0",
            "narrative": "Logistic Regression reached 0.8712 weighted F1 vs 0.4500 baseline.",
            "key_points": ["Age and monthly_spend show r=0.6123 linear correlation."],
            "caveats": ["Correlation does not imply causation."],
        },
        package_versions=versions,
    )

    assert payload["dataset"]["id"] == "11111111-1111-1111-1111-111111111111"
    assert payload["experiment"]["random_seed"] == 42
    assert payload["package_versions"] == versions

    pdf_bytes = render_report_pdf(payload)
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    decoded = pdf_bytes.decode("latin-1")
    assert "AI-Assisted Executive Summary" in decoded
    assert "openai/gpt-oss-20b" in decoded
    assert "0.8712" in decoded
    assert "random_seed=42" in decoded
    assert "11111111-1111-1111-1111-111111111111" in decoded


def test_csv_exporters_emit_parseable_rows_and_neutralize_formulas() -> None:
    """CSV exporters preserve computed metrics and neutralize leading formula characters."""
    dataset = _sample_dataset()
    dataset["name"] = "=CMD()"
    analysis_csv = export_analysis_to_csv(
        dataset_name=str(dataset["name"]),
        profile=_sample_profile(),
        eda=_sample_eda(),
        section="all",
    )
    rows = list(csv.reader(io.StringIO(analysis_csv)))
    assert rows[0][0] == "section"
    assert any(row[0] == "profile_column" and row[2] == "age" for row in rows)
    assert any(row[0] == "eda_correlation" and row[4] == "0.6123" for row in rows)
    assert rows[1][1] == "'=CMD()"

    exp_csv = export_experiment_metrics_to_csv(
        experiment=_sample_experiment(),
        package_versions={"scikit-learn": "1.9.1"},
    )
    exp_rows = list(csv.reader(io.StringIO(exp_csv)))
    assert exp_rows[0][:6] == [
        "experiment_id",
        "experiment_name",
        "dataset_id",
        "task_type",
        "target_column",
        "random_seed",
    ]
    assert len(exp_rows) == 3
    assert exp_rows[1][5] == "42"
    assert exp_rows[1][7] == "logistic_regression"

"""Deterministic classification and regression evaluation utilities."""

import math
from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)


def _safe_float(value: Any, *, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, digits)


def evaluate_classification(
    y_true: Any,
    y_pred: Any,
    y_proba: Any = None,
    *,
    labels: list[Any] | None = None,
) -> dict[str, Any]:
    """Compute held-out classification metrics, confusion matrix, and safe ROC-AUC."""
    y_true_str = [str(val) for val in y_true]
    y_pred_str = [str(val) for val in y_pred]

    if labels is not None:
        label_strs = [str(lbl) for lbl in labels]
    else:
        seen: list[str] = []
        for item in [*y_true_str, *y_pred_str]:
            if item not in seen:
                seen.append(item)
        label_strs = sorted(seen)

    acc = _safe_float(accuracy_score(y_true_str, y_pred_str))
    prec_macro = _safe_float(
        precision_score(y_true_str, y_pred_str, average="macro", zero_division=0)
    )
    prec_weighted = _safe_float(
        precision_score(y_true_str, y_pred_str, average="weighted", zero_division=0)
    )
    rec_macro = _safe_float(recall_score(y_true_str, y_pred_str, average="macro", zero_division=0))
    rec_weighted = _safe_float(
        recall_score(y_true_str, y_pred_str, average="weighted", zero_division=0)
    )
    f1_macro = _safe_float(f1_score(y_true_str, y_pred_str, average="macro", zero_division=0))
    f1_weighted = _safe_float(f1_score(y_true_str, y_pred_str, average="weighted", zero_division=0))

    cm = confusion_matrix(y_true_str, y_pred_str, labels=label_strs).tolist()
    report_dict = classification_report(
        y_true_str,
        y_pred_str,
        labels=label_strs,
        output_dict=True,
        zero_division=0,
    )
    per_class_metrics: list[dict[str, Any]] = []
    for lbl in label_strs:
        entry = report_dict.get(lbl, {})
        per_class_metrics.append(
            {
                "label": lbl,
                "precision": _safe_float(entry.get("precision")),
                "recall": _safe_float(entry.get("recall")),
                "f1": _safe_float(entry.get("f1-score")),
                "support": int(entry.get("support", 0)),
            }
        )

    positive_class: str | None = label_strs[1] if len(label_strs) == 2 else None
    roc_auc: float | None = None
    roc_auc_note: str | None = None

    unique_true = set(y_true_str)
    if y_proba is None:
        roc_auc_note = "ROC-AUC unavailable because the estimator does not expose probabilities."
    else:
        proba_arr = np.asarray(y_proba, dtype=float)
        if len(label_strs) < 2 or len(unique_true) < 2:
            roc_auc_note = "ROC-AUC unavailable because fewer than 2 classes are present in y_true."
        elif len(label_strs) == 2:
            if proba_arr.ndim == 2 and proba_arr.shape[1] == 2:
                y_bin = np.asarray([1 if v == label_strs[1] else 0 for v in y_true_str], dtype=int)
                roc_auc = _safe_float(roc_auc_score(y_bin, proba_arr[:, 1]))
                roc_auc_note = f"Binary ROC-AUC computed with positive class '{label_strs[1]}'."
            else:
                roc_auc_note = "ROC-AUC unavailable due to unexpected probability array shape."
        else:
            if (
                len(unique_true) == len(label_strs)
                and proba_arr.ndim == 2
                and proba_arr.shape[1] == len(label_strs)
            ):
                roc_auc = _safe_float(
                    roc_auc_score(
                        y_true_str,
                        proba_arr,
                        multi_class="ovr",
                        average="weighted",
                        labels=label_strs,
                    )
                )
                roc_auc_note = "Multiclass One-vs-Rest weighted ROC-AUC."
            else:
                roc_auc_note = (
                    "Multiclass ROC-AUC unavailable because not all classes appear "
                    "in held-out test split."
                )

    return {
        "accuracy": acc,
        "precision_macro": prec_macro,
        "precision_weighted": prec_weighted,
        "recall_macro": rec_macro,
        "recall_weighted": rec_weighted,
        "f1_macro": f1_macro,
        "f1_weighted": f1_weighted,
        "roc_auc": roc_auc,
        "roc_auc_note": roc_auc_note,
        "positive_class": positive_class,
        "averaging_notes": (
            "Macro average weights classes equally; weighted average weights by true class support."
        ),
        "confusion_matrix": {"labels": label_strs, "matrix": cm},
        "per_class_metrics": per_class_metrics,
    }


def evaluate_regression(
    y_true: Any,
    y_pred: Any,
    *,
    max_plot_points: int = 200,
) -> dict[str, Any]:
    """Compute held-out regression metrics plus sampled actual-vs-predicted/residual points."""
    y_true_arr = np.asarray(y_true, dtype=float)
    y_pred_arr = np.asarray(y_pred, dtype=float)

    mae = _safe_float(mean_absolute_error(y_true_arr, y_pred_arr))
    mse = _safe_float(mean_squared_error(y_true_arr, y_pred_arr))
    rmse = _safe_float(math.sqrt(float(mean_squared_error(y_true_arr, y_pred_arr))))

    r2: float | None = None
    r2_note: str | None = None
    if len(y_true_arr) < 2 or float(np.std(y_true_arr)) == 0.0:
        r2_note = (
            "R2 unavailable because held-out target values have zero variance or fewer than 2 rows."
        )
    else:
        r2 = _safe_float(r2_score(y_true_arr, y_pred_arr))

    n_points = len(y_true_arr)
    if n_points > max_plot_points:
        indices = np.linspace(0, n_points - 1, num=max_plot_points, dtype=int)
    else:
        indices = np.arange(n_points, dtype=int)

    actual_vs_predicted: list[dict[str, float | None]] = []
    residuals: list[dict[str, float | None]] = []
    for idx in indices:
        actual = float(y_true_arr[idx])
        predicted = float(y_pred_arr[idx])
        resid = actual - predicted
        actual_vs_predicted.append(
            {"actual": _safe_float(actual), "predicted": _safe_float(predicted)}
        )
        residuals.append({"predicted": _safe_float(predicted), "residual": _safe_float(resid)})

    return {
        "mae": mae,
        "mse": mse,
        "rmse": rmse,
        "r2": r2,
        "r2_note": r2_note,
        "actual_vs_predicted": actual_vs_predicted,
        "residuals": residuals,
    }

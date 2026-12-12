"""Model-level feature importance extraction mapped back to original input columns."""

import contextlib
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.pipeline import Pipeline

_MAX_PERMUTATION_ROWS = 500


def _known_feature_groups(col_transformer: ColumnTransformer) -> tuple[list[str], list[str]]:
    numeric_features: list[str] = []
    categorical_features: list[str] = []
    for name, transformer, cols in col_transformer.transformers_:
        if cols == "drop" or transformer == "drop":
            continue
        col_list = [str(c) for c in cols] if isinstance(cols, (list, tuple)) else []
        if name == "numeric":
            numeric_features.extend(col_list)
        elif name == "categorical":
            categorical_features.extend(col_list)
    return numeric_features, categorical_features


def _map_transformed_to_original(transformed_name: str, known_features: list[str]) -> str:
    if transformed_name in known_features:
        return transformed_name
    for col in sorted(known_features, key=len, reverse=True):
        if transformed_name.startswith(f"{col}_"):
            return col
    return transformed_name


def _get_transformed_names(
    prep_pipe: Pipeline,
    col_transformer: ColumnTransformer,
    known_features: list[str],
    expected_len: int,
) -> list[str]:
    try:
        base_names = [str(name) for name in col_transformer.get_feature_names_out()]
    except Exception:
        base_names = list(known_features)

    selector = prep_pipe.named_steps.get("feature_selector")
    if selector is not None:
        with contextlib.suppress(Exception):
            base_names = [str(name) for name in selector.get_feature_names_out(base_names)]

    if len(base_names) == expected_len:
        return base_names
    return [f"feature_{idx}" for idx in range(expected_len)]


def _normalize_and_rank(raw_scores: dict[str, float], top_k: int) -> list[dict[str, Any]]:
    positive: dict[str, float] = {
        feat: float(val)
        for feat, val in raw_scores.items()
        if np.isfinite(val) and float(val) > 0.0
    }
    total = sum(positive.values())
    if total <= 0.0:
        return []

    ranked = sorted(positive.items(), key=lambda item: (-item[1], item[0]))[:top_k]
    return [
        {
            "feature": feat,
            "importance": round(float(val), 6),
            "normalized_importance": round(float(val / total), 6),
        }
        for feat, val in ranked
    ]


def extract_feature_importances(
    pipeline: Pipeline,
    *,
    X_eval: pd.DataFrame | None = None,  # noqa: N803
    y_eval: pd.Series | np.ndarray[Any, Any] | None = None,
    random_state: int = 42,
    top_k: int = 15,
) -> tuple[list[dict[str, Any]], str | None]:
    """Extract aggregated global feature importances mapped back to original columns."""
    prep_pipe = pipeline.named_steps.get("preprocessing")
    estimator = pipeline.named_steps.get("model")
    if not isinstance(prep_pipe, Pipeline) or estimator is None:
        return [], None
    if isinstance(estimator, (DummyClassifier, DummyRegressor)):
        return [], None

    col_transformer = prep_pipe.named_steps.get("preprocessor")
    if not isinstance(col_transformer, ColumnTransformer) or not hasattr(
        col_transformer, "transformers_"
    ):
        return [], None

    numeric_features, categorical_features = _known_feature_groups(col_transformer)
    known_features = [*numeric_features, *categorical_features]
    if not known_features:
        return [], None

    weights: np.ndarray[Any, Any] | None = None
    method: str | None = None

    if hasattr(estimator, "coef_"):
        coef = np.asarray(estimator.coef_, dtype=float)
        weights = np.mean(np.abs(coef), axis=0) if coef.ndim > 1 else np.abs(coef).ravel()
        method = "coefficients"
    elif hasattr(estimator, "feature_importances_"):
        weights = np.abs(np.asarray(estimator.feature_importances_, dtype=float).ravel())
        method = "impurity"
    elif isinstance(
        estimator,
        (HistGradientBoostingClassifier, HistGradientBoostingRegressor),
    ):
        if X_eval is None or y_eval is None or len(X_eval) == 0:
            return [], None
        if len(X_eval) > _MAX_PERMUTATION_ROWS:
            rng = np.random.default_rng(random_state)
            sample_idx = np.sort(rng.choice(len(X_eval), size=_MAX_PERMUTATION_ROWS, replace=False))
            x_sub = X_eval.iloc[sample_idx]
            y_sub = y_eval.iloc[sample_idx] if isinstance(y_eval, pd.Series) else y_eval[sample_idx]
        else:
            x_sub = X_eval
            y_sub = y_eval

        perm = permutation_importance(
            pipeline,
            x_sub,
            y_sub,
            n_repeats=5,
            random_state=random_state,
            n_jobs=1,
        )
        raw_perm: dict[str, float] = {}
        perm_means = np.asarray(perm.importances_mean, dtype=float).ravel()
        for col_name, val in zip(x_sub.columns, perm_means, strict=False):
            key = str(col_name)
            score = max(0.0, float(val)) if np.isfinite(val) else 0.0
            raw_perm[key] = raw_perm.get(key, 0.0) + score
        return _normalize_and_rank(raw_perm, top_k), "permutation"

    if weights is None or method is None or weights.size == 0:
        return [], None

    transformed_names = _get_transformed_names(
        prep_pipe, col_transformer, known_features, int(weights.size)
    )
    aggregated: dict[str, float] = {}
    for transformed_name, weight in zip(transformed_names, weights, strict=False):
        orig_name = _map_transformed_to_original(transformed_name, known_features)
        val = float(weight) if np.isfinite(weight) else 0.0
        aggregated[orig_name] = aggregated.get(orig_name, 0.0) + abs(val)

    return _normalize_and_rank(aggregated, top_k), method

"""Custom scikit-learn compatible transformers fitted strictly on training data."""

from typing import Any

import numpy as np
import scipy.sparse as sp  # type: ignore[import-untyped]
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.utils.validation import check_is_fitted


class Float32Transformer(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Cast numeric dense/sparse feature matrices to float32 and optionally densify."""

    def __init__(self, to_dense: bool = False) -> None:
        self.to_dense = to_dense

    def fit(self, X: Any, y: Any = None) -> "Float32Transformer":  # noqa: N803
        """No-op fit preserving pipeline compatibility."""
        del X, y
        return self

    def transform(self, X: Any) -> Any:  # noqa: N803
        """Cast numeric values to float32 while optionally converting sparse matrices to dense."""
        if sp.issparse(X):
            if self.to_dense:
                return np.asarray(X.toarray(), dtype=np.float32)
            return X.astype(np.float32, copy=False)
        if isinstance(X, np.ndarray):
            if np.issubdtype(X.dtype, np.number):
                return X.astype(np.float32, copy=False)
            return X
        arr = np.asarray(X)
        if np.issubdtype(arr.dtype, np.number):
            return arr.astype(np.float32, copy=False)
        return X

    def get_feature_names_out(
        self, input_features: Any = None
    ) -> np.ndarray[Any, np.dtype[np.str_]]:
        """Return input feature names unchanged."""
        if input_features is None:
            return np.asarray([], dtype=str)
        return np.asarray([str(name) for name in input_features], dtype=str)


class IQRClipper(BaseEstimator, TransformerMixin):  # type: ignore[misc]
    """Clip numeric feature columns to IQR fences learned during `fit`.

    Because bounds are computed exclusively inside `fit(X)` and reused in
    `transform(X)`, held-out test values never influence quantile thresholds.
    """

    def __init__(self, multiplier: float = 1.5) -> None:
        self.multiplier = multiplier

    def fit(self, X: Any, y: Any = None) -> "IQRClipper":  # noqa: N803
        """Compute per-column Q1, Q3, and IQR clipping fences from training data."""
        del y
        arr = np.asarray(X, dtype=float)
        if arr.ndim == 1:
            arr = arr.reshape(-1, 1)

        n_cols = arr.shape[1]
        lower = np.full(n_cols, -np.inf, dtype=float)
        upper = np.full(n_cols, np.inf, dtype=float)

        for col_idx in range(n_cols):
            col = arr[:, col_idx]
            valid = col[~np.isnan(col)]
            if valid.size == 0:
                continue
            q1, q3 = np.percentile(valid, [25.0, 75.0])
            iqr = float(q3 - q1)
            lower[col_idx] = float(q1 - self.multiplier * iqr)
            upper[col_idx] = float(q3 + self.multiplier * iqr)

        self.lower_bounds_ = lower
        self.upper_bounds_ = upper
        self.n_features_in_ = n_cols
        return self

    def transform(self, X: Any) -> np.ndarray[Any, np.dtype[np.float64]]:  # noqa: N803
        """Clip numeric columns using the fitted IQR bounds without refitting."""
        check_is_fitted(self, ["lower_bounds_", "upper_bounds_", "n_features_in_"])
        arr = np.asarray(X, dtype=float).copy()
        was_1d = arr.ndim == 1
        if was_1d:
            arr = arr.reshape(-1, 1)
        if arr.shape[1] != self.n_features_in_:
            raise ValueError(
                f"Expected {self.n_features_in_} features during transform, got {arr.shape[1]}."
            )

        for col_idx in range(self.n_features_in_):
            col = arr[:, col_idx]
            mask = ~np.isnan(col)
            col[mask] = np.clip(
                col[mask],
                self.lower_bounds_[col_idx],
                self.upper_bounds_[col_idx],
            )

        return arr[:, 0] if was_1d else arr

    def get_feature_names_out(
        self, input_features: Any = None
    ) -> np.ndarray[Any, np.dtype[np.str_]]:
        """Return output feature names unchanged (1-to-1 column mapping)."""
        check_is_fitted(self, ["n_features_in_"])
        if input_features is None:
            return np.asarray([f"x{i}" for i in range(self.n_features_in_)], dtype=str)
        return np.asarray([str(name) for name in input_features], dtype=str)

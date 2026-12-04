"""Smoke tests for the ML package."""

import ml


def test_ml_package_exposes_version() -> None:
    """Verify the ML package is importable and exposes a semantic version."""
    assert ml.__version__ == "0.1.0"

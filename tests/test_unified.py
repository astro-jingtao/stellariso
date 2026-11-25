"""Family-agnostic tests for the unified view's transformation machinery."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

from stellariso.core import FieldOrigin, FieldSpec
from stellariso.unified import UnifiedView


def _view(log_r: np.ndarray) -> UnifiedView:
    """A unified view exposing one transformed_native field over ``log_R``."""
    spec = FieldSpec(
        name="radius",
        native_name="log_R",
        unit="solRad",
        origin=FieldOrigin.TRANSFORMED_NATIVE,
        transformation="10 ** x",
    )
    return UnifiedView({"log_R": log_r}, {"radius": spec})


class TestTransformedNativeComputationWarnings:
    def test_extreme_value_surfaces_runtime_warning(self):
        # an extreme source value overflows the 10 ** x transformation:
        # the warning reaches the caller and the faithful result (inf)
        # passes through unmodified
        view = _view(np.array([400.0, 0.5]))
        with pytest.warns(RuntimeWarning, match="overflow"):
            out = view["radius"]
        assert np.isinf(out[0])
        assert np.isclose(out[1], 10.0**0.5)

    def test_tame_values_stay_silent(self):
        view = _view(np.array([-2.0, 0.0, 2.0]))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            out = view["radius"]
        assert np.allclose(out, np.array([0.01, 1.0, 100.0]))

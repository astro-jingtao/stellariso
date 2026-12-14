"""Sanity checks of the public API surface."""

from __future__ import annotations

from importlib.metadata import version as _dist_version

import stellariso
from stellariso import exceptions


def test_version():
    assert stellariso.__version__ == _dist_version("stellariso")


def test_error_hierarchy():
    for name in exceptions.__all__:
        obj = getattr(exceptions, name)
        if isinstance(obj, type) and name.endswith("Error"):
            assert issubclass(obj, exceptions.StellarIsoError), name

"""The unified facade: model-specific grid objects and ``construct()``.

``UnifiedIso`` is the abstract face of a loaded model product: selection by
(age, composition) plus point queries ``get_<field>(M, log_age, feh)`` that
combine conservative grid selection with within-isochrone interpolation.
``construct(model="mist/1.2")`` builds the right subclass from local paths
or from a built database.
"""

from __future__ import annotations

from abc import ABC
from collections.abc import Iterable
from pathlib import Path
import warnings

import numpy as np

from stellariso.database.core import Database, open_database
from stellariso.exceptions import UnsupportedModelError
from stellariso.grid import IsochroneGrid
from stellariso.interp import InterpolationRecord
from stellariso.isochrone import IsochroneSet
from stellariso.models import get_backend, parse_model_spec
from stellariso.warnings import PhaseMappingWarning

__all__ = ["MistIso", "PadovaIso", "ParsecIso", "UnifiedIso", "construct"]


class UnifiedIso(IsochroneGrid, ABC):
    """Abstract unified interface over one model's isochrone product.

    Concrete subclasses declare ``model_name`` and inherit the generic
    implementation; the per-model behavior lives in the backend the grid was
    built from.
    """

    model_name: str = ""

    def __init__(self, sets: Iterable[IsochroneSet]) -> None:
        """Bind the grid and clear the interpolation record."""
        super().__init__(sets)
        self.last_record: InterpolationRecord | None = None

    # -- point queries --------------------------------------------------------

    def get(
        self,
        field: str,
        mass: float,
        log_age: float | None = None,
        interp: str = "linear",
        selection: str = "nearest",
        **coordinates,
    ) -> float:
        """One quantity at (initial mass, grid coordinates).

        The interpolation record of the last call is kept on
        ``self.last_record``.

        Parameters
        ----------
        field : str
            The unified field queried.
        mass : float
            The initial mass interpolated at.
        log_age : float or None, optional
            The isochrone's log10 age; the backend coordinates below select
            the rest.
        interp : str, optional
            The within-isochrone method: ``linear`` or ``pchip``.
        selection : str, optional
            ``nearest`` (the default) snaps each coordinate to the nearest
            available value and warns and records any snapping; ``exact``
            requires an available grid point.
        **coordinates
            The backend coordinates that select the isochrone (MIST:
            ``initial_feh``, ``alpha_fe``, ``initial_rotation``; PARSEC:
            ``initial_z``; Padova: ``initial_z``, plus ``overshoot`` for
            2000).
        """
        value, _ = self.get_detailed(
            field, mass, log_age, interp=interp, selection=selection, **coordinates
        )
        return value

    def get_detailed(
        self,
        field: str,
        mass: float,
        log_age: float | None = None,
        interp: str = "linear",
        selection: str = "nearest",
        **coordinates,
    ) -> tuple[float, InterpolationRecord]:
        """One quantity plus its full interpolation record at (mass, coordinates)."""
        coords = dict(coordinates)
        if log_age is not None:
            coords["log_age"] = log_age
        iso = self.get_isochrone(method=selection, **coords)
        values, record = iso.at(mass, fields=field, method=interp, record=True)
        self.last_record = record
        return float(values), record

    # -- convenience queries (shared implementation) --------------------------

    def get_logg(self, mass: float, log_age: float | None = None, **kw) -> float:
        """log10 surface gravity [cm/s^2] at (mass, grid coordinates)."""
        return self.get("log_surface_gravity", mass, log_age=log_age, **kw)

    def get_log_teff(self, mass: float, log_age: float | None = None, **kw) -> float:
        """log10 effective temperature [K] at (mass, grid coordinates)."""
        return self.get("log_effective_temperature", mass, log_age=log_age, **kw)

    def get_log_luminosity(self, mass: float, log_age: float | None = None, **kw) -> float:
        """log10 luminosity [L_sun] at (mass, grid coordinates)."""
        return self.get("log_luminosity", mass, log_age=log_age, **kw)

    def get_log_radius(self, mass: float, log_age: float | None = None, **kw) -> float:
        """log10 radius [R_sun] at (mass, grid coordinates)."""
        return self.get("log_radius", mass, log_age=log_age, **kw)

    def get_current_mass(self, mass: float, log_age: float | None = None, **kw) -> float:
        """Current (evolved) mass [M_sun] at (mass, grid coordinates)."""
        return self.get("current_mass", mass, log_age=log_age, **kw)

    def get_phase(self, mass: float, log_age: float | None = None, **kw) -> str:
        """Unified stage at the given mass. Phases are discrete: the value is
        read from the bracketing nodes — their stage when they agree,
        ``unknown`` with a warning when the mass straddles a boundary."""
        coordinates = dict(kw)
        selection = coordinates.pop("selection", "nearest")
        if log_age is not None:
            coordinates["log_age"] = log_age
        iso = self.get_isochrone(method=selection, **coordinates)
        masses = np.asarray(iso.unified["initial_mass"], dtype=float)
        stages = iso.unified["phase"]
        i = int(np.searchsorted(masses, mass, side="right")) - 1
        i = min(max(i, 0), len(masses) - 1)
        if i < len(masses) - 1 and masses[i] != mass and i + 1 < len(masses):
            left, right = stages[i], stages[i + 1]
            if left != right:
                warnings.warn(
                    f"mass {mass} straddles a phase boundary "
                    f"({left} / {right}); returning 'unknown'",
                    PhaseMappingWarning,
                    stacklevel=2,
                )
                return "unknown"
        return str(stages[i])

    def describe(self) -> str:
        """A short human summary of the loaded product."""
        lines = [
            f"{type(self).__name__}: {self.identity.label}",
            f"product: {self.identity.product}",
            f"isochrones: {len(self)}",
        ]
        for name, values in self.axes.items():
            if values:
                lines.append(
                    f"axis {name}: {values if len(values) <= 8 else f'{values[0]}..{values[-1]} ({len(values)} values)'}"
                )
        return "\n".join(lines)


class MistIso(UnifiedIso):
    """MIST theoretical isochrones under the unified interface."""

    model_name = "mist"

    @classmethod
    def construct(cls, paths: str | Path | Iterable[str | Path] | None = None) -> MistIso:
        """Load MIST isochrones from local files or directories.

        MIST data is not fetched on demand: build a local database with
        ``stellariso.build_database(database=...)`` (the complete published
        tarballs) and load from it, or pass the files you hold.

        Parameters
        ----------
        paths : str or pathlib.Path or iterable of (str or pathlib.Path) or None, optional
            The MIST isochrone files of one product, or directories
            holding them; required — there is nothing to load without.
        """
        if paths is None:
            raise ValueError(
                "construct('mist') requires paths= of local files; MIST data "
                "is never fetched on demand — build a database first with "
                "stellariso.build_database(database=...)"
            )
        grid = IsochroneGrid.from_paths("mist", _as_path_list(paths))
        return cls(grid.sets)


class PadovaIso(UnifiedIso):
    """The legacy Padova isochrone archives under the unified interface."""

    model_name = "padova"

    @classmethod
    def construct(cls, paths: str | Path | Iterable[str | Path] | None = None) -> PadovaIso:
        """Load legacy Padova isochrones from local files or directories.

        The two releases live in static CDS/VizieR catalogs, not on the
        model team's site: ``padova/2000`` is one ``isochron.dat`` (with
        its ``isochsum.dat`` companion beside it, which the derived
        phase field requires), ``padova/1994`` is the ``table1``..
        ``table6`` files whose canonical names carry each table's (Z, Y).
        Obtain them from the catalogs (a local database built with
        ``stellariso.build_database`` archives both).

        Parameters
        ----------
        paths : str or pathlib.Path or iterable of (str or pathlib.Path) or None, optional
            Those catalog files, or directories holding them; required —
            the archives are never fetched on demand.
        """
        if paths is None:
            raise ValueError(
                "construct('padova/<release>') requires paths= to locally "
                "held VizieR tables (or a database built with "
                "stellariso.build_database); the archives are static "
                "catalog files, never fetched on demand"
            )
        grid = IsochroneGrid.from_paths("padova", _as_path_list(paths))
        return cls(grid.sets)


class ParsecIso(UnifiedIso):
    """PARSEC/PADova CMD isochrone tables under the unified interface."""

    model_name = "parsec"

    @classmethod
    def construct(cls, paths: str | Path | Iterable[str | Path] | None = None) -> ParsecIso:
        """Load CMD isochrone tables from local files.

        PARSEC publishes no isochrone packages: isochrones are computed by
        the official CMD web form on request. Fetch tables with the form
        client (``stellariso.models.parsec.cmd_form``, CLI
        ``tools/database/fetch_parsec_isochrones.py``) or submit the form in a
        browser; hand-obtained tables can be registered into a database
        with ``register_local_product``.

        Parameters
        ----------
        paths : str or pathlib.Path or iterable of (str or pathlib.Path) or None, optional
            The downloaded ``output*.dat`` tables, or directories holding
            them (a database product directory holds the two age grids of
            one cell; several such directories of one set give one grid
            over their compositions); required — nothing is fetched on
            demand.
        """
        if paths is None:
            raise ValueError(
                "construct('parsec/<release>') requires paths= to locally "
                "held CMD tables; PARSEC publishes no isochrone packages — "
                "fetch them from the official CMD web form "
                "(tools/database/fetch_parsec_isochrones.py or the browser form; "
                "see docs/data-sources.md)"
            )
        grid = IsochroneGrid.from_paths("parsec", _as_path_list(paths))
        return cls(grid.sets)


def _as_path_list(paths: str | Path | Iterable[str | Path]) -> list[Path]:
    if isinstance(paths, (str, Path)):
        return [paths]
    return list(paths)


_REGISTRY = {"mist": MistIso, "padova": PadovaIso, "parsec": ParsecIso}


def construct(
    model: str,
    paths: str | Path | Iterable[str | Path] | None = None,
    database: Database | str | Path | None = None,
    label: str | None = None,
) -> UnifiedIso:
    """Build the unified point-query facade for one model release.

    Data comes from local files or from a built database, never from the
    network; the release ``model`` names is validated against what the
    files state about themselves — a mismatch fails loudly.

    Parameters
    ----------
    model : str
        Version-qualified: ``"mist/1.2"``. A family that addresses its
        sets by a collection directory takes it in place of the release
        (PARSEC: ``"parsec/v1.2S_COLIBRI_web"`` names the set whose
        release is the whole COLIBRI chain).
    paths : str or pathlib.Path or iterable of (str or pathlib.Path) or None, optional
        Files or directories of the release that you hold; a directory
        expands to the files the family reads under it, and several
        directories of one release give one grid over their products
        (PARSEC: over compositions). Not together with ``database``.
    database : Database or str or pathlib.Path or None, optional
        A database built with ``stellariso.build_database``, given as the
        opened object or as its path; not together with ``paths``.
    label : str or None, optional
        With ``database``: picks one product when a release publishes
        several (e.g. rotation sets); required only where the choice is
        not unique.
    """
    family, release = parse_model_spec(model)
    if release is None:
        raise ValueError(f"model must be version-qualified, e.g. 'mist/1.2'; got {model!r}")
    try:
        cls = _REGISTRY[family]
    except KeyError:
        raise UnsupportedModelError(
            f"no unified class registered for model {model!r}; "
            f"registered families: {sorted(_REGISTRY)}"
        ) from None
    expected = get_backend(family).resolve_release(release)

    if database is not None:
        if paths is not None:
            raise ValueError("pass either paths= or database=, not both")
        db = database if isinstance(database, Database) else open_database(database)
        record = db.product(model, label=label)
        if record.release != expected:
            raise ValueError(
                f"model {model!r}: the product's MANIFEST records release "
                f"{record.release!r}, the current design {expected!r}; a build "
                "pass rewrites the manifest and fetches nothing"
            )
        grid = db.grid(model, label=label)
        obj = cls(grid.sets)
    else:
        obj = cls.construct(paths=paths)

    if obj.identity.release != expected:
        raise ValueError(
            f"model {model!r} does not match the data: the files state "
            f"release {obj.identity.release!r}"
        )
    return obj

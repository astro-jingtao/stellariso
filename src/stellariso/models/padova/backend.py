"""Padova backend: identity, parameters, computations, IsochroneSets.

The two legacy releases share this backend; everything release-specific
lives in the unified-parameter registry's two products and in the
reader's two layouts:

- padova/2000: every unified field except ``phase`` is a direct native
  column (Mini, Mact, logL, logTeff, logg); ``phase`` is anchored on the
  source's own isochsum.dat characteristic points.
- padova/1994: only log(Teff) is native; initial_mass (FLUM inversion),
  current_mass (M/Mwind branch), log_luminosity (Mbol zero point),
  log_surface_gravity (closure), and ``phase`` (shape rules) are all
  declared derived computations with their constants stated in the
  registry entry.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import math
import os
from pathlib import Path
from typing import TextIO
import warnings

import numpy as np

from stellariso.core import ModelIdentity
from stellariso.exceptions import DataIntegrityError, SourceUnavailableError
from stellariso.isochrone import Isochrone, IsochroneSet
from stellariso.models.padova.reader import (
    SALPETER_ALPHA,
    STAGE_ANCHOR_ALIASES,
    parse_padova1994,
    parse_padova2000,
    parse_padova2000_summary,
    read_data_lines,
    recognize_padova,
    sniff_layout,
)
from stellariso.native import NativeTable
from stellariso.provenance import Provenance
from stellariso.registry import field_spec_dict, references, resolve_parameters
from stellariso.unified import UnifiedView
from stellariso.warnings import PhaseMappingWarning

__all__ = [
    "MBOL_SUN_1994",
    "PADOVA_REFERENCES",
    "X_REFERENCE_1994",
    "Z_REFERENCE_1994",
    "Z_REFERENCE_2000",
    "feh_1994",
    "invert_flum",
    "padova_identity",
    "read_padova",
    "recognize_padova",
]

PADOVA_REFERENCES = references("padova")

#: solar Z each release's [Fe/H] conversion is anchored on (registry data)
Z_REFERENCE_2000 = 0.019
Z_REFERENCE_1994 = 0.02
#: solar X of the 1994 paper's composition grid (X_sun + Y_sun + Z_sun = 1
#: with Y_sun = 0.28, the published solar table): its [Fe/H] relation is
#: defined on the hydrogen fraction, log Z = log(X/X_sun) + log Z_sun + [Fe/H]
X_REFERENCE_1994 = 0.70

#: declared bolometric-magnitude zero point of the 1994 logL derivation
MBOL_SUN_1994 = 4.77

_LOG_G_SUN = 4.438  # log10(cm/s2)
_LOG_TEFF_SUN = math.log10(5777.0)

#: Y per published Z of the 2000 grid (catalog ReadMe description text)
_Y_OF_Z_2000 = {
    0.0004: 0.23,
    0.001: 0.23,
    0.004: 0.24,
    0.008: 0.25,
    0.019: 0.273,
    0.03: 0.30,
}

_FIELD_SPECS = {
    "2000": field_spec_dict("padova", "isochrones_2000"),
    "1994": field_spec_dict("padova", "isochrones_1994"),
}

_STAGE_OF_BOUNDARY = (
    "subgiant",
    "red_giant_branch",
    "core_helium_burning",
    "early_asymptotic_giant_branch",
    "thermally_pulsing_asymptotic_giant_branch",
)


# -- identity and parameters -----------------------------------------------------


def padova_identity(release: str) -> ModelIdentity:
    """ModelIdentity for one Padova release (1994 or 2000)."""
    if release == "2000":
        description = (
            "Girardi et al. 2000 theoretical isochrones (VizieR "
            "J/A+AS/141/371): ZAMS to TP-AGB or carbon ignition, 0.15 to "
            "7 Msun, overshooting grid plus a Schwarzschild-criterion "
            "solar comparison set"
        )
    else:
        description = (
            "Bertelli et al. 1994 theoretical isochrones (VizieR "
            "J/A+AS/106/275): ZAMS through the post-AGB/white-dwarf "
            "stage, 0.6 to 120 Msun, one (Z, Y) per table"
        )
    return ModelIdentity(
        family="padova",
        release=release,
        product="theoretical_isochrones",
        description=description,
    )


def _feh(z: float, z_reference: float) -> float:
    """[Fe/H] = log10(Z/Z_ref) at fixed solar X (the 2000 release's conversion)."""
    return math.log10(z / z_reference)


def feh_1994(z: float, y: float) -> float:
    """[Fe/H] of the 1994 paper's definition, on the published hydrogen fraction.

    Eq. (9) of Bertelli et al. 1994 (Sect. 6.2): log Z = log(X/X_sun) +
    log Z_sun + [Fe/H] with X_sun = 0.70, Z_sun = 0.020, and X = 1 - Y - Z
    of the table's own (Z, Y). The paper's linear fit (eq. 11,
    [Fe/H] = 1.024 log Z + 1.739) reproduces this to 0.016 dex over
    Z <= 0.008 and flattens beyond Z = 0.05; the definition is used.
    """
    x = 1.0 - y - z
    return math.log10(z) - math.log10(x / X_REFERENCE_1994) - math.log10(Z_REFERENCE_1994)


# -- padova/2000 phase: isochsum characteristic-point anchors ---------------------


def _stage_boundaries(anchors: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    """Anchor masses and their stage labels, in mass order.

    A boundary whose anchor label is absent extends the previous stage
    (the chain just skips it). Boundary masses must be non-decreasing;
    a violation means the summary rows do not describe this isochrone
    in mass order and is a data error, not a mapping choice.
    """
    masses: list[float] = []
    stages: list[str] = []
    for aliases, stage in zip(STAGE_ANCHOR_ALIASES, _STAGE_OF_BOUNDARY):
        for label in aliases:
            if label in anchors:
                masses.append(anchors[label])
                stages.append(stage)
                break
    if masses and np.any(np.diff(masses) < -1e-9):
        found = {
            label: anchors.get(label)
            for aliases in STAGE_ANCHOR_ALIASES
            for label in aliases
            if label in anchors
        }
        raise DataIntegrityError(
            f"isochsum characteristic points are not in initial-mass order: {found}"
        )
    return np.asarray(masses), stages


def _phase_computation_2000(
    anchors: dict[str, float],
) -> Mapping[str, Callable[[NativeTable], np.ndarray]]:
    masses, stages = _stage_boundaries(anchors)
    labels = np.array(["main_sequence", *stages], dtype=object)

    def compute(nt: NativeTable) -> np.ndarray:
        mini = np.asarray(nt["Mini"], dtype=float)
        idx = np.searchsorted(masses, mini, side="right")
        return labels[idx]

    return compute


def _phase_unavailable(
    reason: str,
) -> Mapping[str, Callable[[NativeTable], np.ndarray]]:
    def compute(nt: NativeTable) -> np.ndarray:
        raise SourceUnavailableError(
            "the derived phase field of padova/2000 requires the source's "
            f"isochsum.dat characteristic points; {reason}"
        )

    return compute


def _load_summary(source: str | os.PathLike | TextIO) -> dict | None:
    """The isochsum anchors next to ``source``, or None when absent."""
    if hasattr(source, "read"):
        path_name = getattr(source, "name", None)
    else:
        path_name = str(source)
    if path_name is None:
        return None
    directory = Path(path_name).parent
    for name in ("isochsum.dat", "isochsum.dat.gz"):
        candidate = directory / name
        if candidate.exists():
            return parse_padova2000_summary(candidate)
    return None


# -- padova/1994 computations ------------------------------------------------------


def invert_flum(flum: np.ndarray) -> np.ndarray:
    """Mini from the tabulated Salpeter integral FLUM = Mini^(1-a)/(1-a)."""
    return ((SALPETER_ALPHA - 1.0) * np.abs(flum)) ** (1.0 / (1.0 - SALPETER_ALPHA))


def _p94_initial_mass(nt: NativeTable) -> np.ndarray:
    return invert_flum(np.asarray(nt["FLUM"], dtype=float))


def _p94_current_mass(nt: NativeTable) -> np.ndarray:
    m = np.asarray(nt["M"], dtype=float)
    mwind = np.asarray(nt["Mwind"], dtype=float)
    return np.where(mwind > 0, mwind, m)


def _p94_log_luminosity(nt: NativeTable) -> np.ndarray:
    return (MBOL_SUN_1994 - np.asarray(nt["Mbol"], dtype=float)) / 2.5


def _p94_log_surface_gravity(nt: NativeTable) -> np.ndarray:
    log_teff = np.asarray(nt["log(Teff)"], dtype=float)
    log_l = _p94_log_luminosity(nt)
    mass = _p94_current_mass(nt)
    return np.log10(mass) + 4.0 * (log_teff - _LOG_TEFF_SUN) - log_l + _LOG_G_SUN


# Shape-rule constants of the 1994 phase classification (see the registry
# entry's transformation text for what each one separates). The values are
# empirical, not source-stated: the turnoff, mass-drop and Wolf-Rayet
# constants were calibrated once on the full published archive (every
# block resolves to a consistent stage chain, Wolf-Rayet rows appear only
# in the youngest blocks); the AGB-onset rises were calibrated per
# (Z, log age) cell on the source-labelled EHeb anchors of padova/2000; the
# RGB-tip constants sit in measured gaps of both archives (the registry text
# carries the numbers).
_MASS_DROP = 1e-3  # Msun; a current-mass discontinuity of the tables
_RGB_DROP_LOGF_DEX = 0.3  # the luminosity break of the RGB->HB mass jump
_TO_FALL_DEX = 0.1  # Teff fall off the main sequence that identifies the turnoff
_RGB_TIP_REDDEST_TOL_DEX = 0.02  # how far the tip may lie from the reddest point so far
_RGB_TIP_MAX_LOGTEFF = 3.74  # an RGB tip is a red-giant point; yellow turns are not tips
_RGB_TIP_DEPARTURE_DEX = 0.03  # the blueward departure that follows the tip ...
_RGB_TIP_DEPARTURE_ROWS = 12  # ... within this many rows
#: the AGB starts at the first row of the final run of giant rows rising this
#: far above the post-ignition trough. Central helium exhaustion leaves no
#: feature in the tabulated columns, so the rise is calibrated, not read:
#: each value is the best single rise of its (metallicity, age) cell against
#: the source-labelled EHeb anchor of padova/2000 (the registry text carries
#: the benchmark and the margins). The age bands are three regimes of core
#: helium burning — quiet ignition at a flat luminosity, the secondary clump
#: where it rises, and the horizontal branch after the helium flash — and the
#: rise is larger at larger metallicity in each.
_AGB_ONSET_Z_EDGE = 0.004
_AGB_ONSET_AGE_EDGES = (8.5, 9.15)
_AGB_ONSET_RISES = (
    # Z >= 0.004, then Z < 0.004; columns log age < 8.5, 8.5..9.15, >= 9.15
    (0.305, 0.505, 0.380),
    (0.215, 0.480, 0.310),
)
_WR_MINI = 10.0  # Msun; stripped cores below this are not Wolf-Rayet stars


def _agb_onset_rise(z: float, log_age: float) -> float:
    """The calibrated AGB-onset rise of an isochrone's (Z, log age) cell."""
    low, high = _AGB_ONSET_AGE_EDGES
    band = int(log_age >= low) + int(log_age >= high)
    return _AGB_ONSET_RISES[int(z < _AGB_ONSET_Z_EDGE)][band]


def _unresolved_stages(n: int) -> np.ndarray:
    warnings.warn(
        "padova/1994 shape rules did not resolve a consistent stage "
        "chain for one isochrone (turnoff, RGB tip, or post-AGB "
        "boundary fell on a degenerate point); its rows are "
        "classified 'unknown'",
        PhaseMappingWarning,
        stacklevel=3,
    )
    return np.full(n, "unknown", dtype=object)


def _unresolved_rgb_tip() -> None:
    warnings.warn(
        "padova/1994 shape rules found no end of the first ascent among the "
        "giant rows of one isochrone: no local luminosity maximum that is the "
        "brightest and the reddest point so far on the red-giant branch and is "
        f"followed within {_RGB_TIP_DEPARTURE_ROWS} rows by a point at least "
        f"{_RGB_TIP_DEPARTURE_DEX} dex bluer, so the RGB tip (and with it the "
        "RGB / core-helium-burning / AGB boundaries) is not identifiable; "
        "the giant rows are classified 'unknown'",
        PhaseMappingWarning,
        stacklevel=3,
    )


def _p94_phase(nt: NativeTable) -> np.ndarray:
    """Shape-rule phases for one 1994-layout table (see module docstring)."""
    log_teff = np.asarray(nt["log(Teff)"], dtype=float)
    log_l = _p94_log_luminosity(nt)
    mass = np.asarray(nt["M"], dtype=float)
    mini = _p94_initial_mass(nt)
    n = len(log_teff)

    _, pagb_drop, first_drop = _p94_mass_drops(mass, log_l, n)
    to = _p94_turnoff(log_teff, first_drop, n)
    if to is None:
        return _unresolved_stages(n)
    wr = _p94_wolf_rayet(log_teff, mini, to)
    giants = _p94_giant_rows(to, wr, pagb_drop, n)
    if giants.size < 2:
        return _unresolved_stages(n)
    tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, giants)
    cheb_end = None
    if tip is None:
        _unresolved_rgb_tip()
    else:
        rise = _agb_onset_rise(nt.metadata["initial_z"], nt.block_metadata[0]["log_age"])
        cheb_end = _p94_cheb_end(log_l, giants, tip, trough, rise)
    wd_start = _p94_wd_start(log_teff, pagb_drop)
    return _p94_stage_array(
        to=to,
        tip=tip,
        cheb_end=cheb_end,
        pagb_drop=pagb_drop,
        wd_start=wd_start,
        wr=wr,
        n=n,
    )


def _p94_mass_drops(
    mass: np.ndarray, log_l: np.ndarray, n: int
) -> tuple[int | None, int | None, int]:
    """Locate the current-mass discontinuities and classify each.

    An RGB-to-HB jump breaks the luminosity (the ZAHB sits well below
    the tip); the first luminosity-breaking discontinuity is that jump.
    Every later discontinuity is the AGB-to-post-AGB jump whatever its
    luminosity break (at the lowest metallicities the post-AGB star can
    start more than 0.3 dex below the AGB tip); a second breaking drop
    left unclassified would let the giant rows run into the white-dwarf
    tail.
    """
    drop_rows = np.flatnonzero(np.diff(mass) < -_MASS_DROP) + 1
    rgb_drop = None
    pagb_drop = None
    for i in drop_rows:
        pre = float(np.max(log_l[max(0, i - 3) : i]))
        post = float(np.min(log_l[i : i + 3])) if i < n else log_l[-1]
        if rgb_drop is None and pre - post > _RGB_DROP_LOGF_DEX:
            rgb_drop = int(i)
        elif pagb_drop is None:
            pagb_drop = int(i)
    first_drop = n if len(drop_rows) == 0 else int(drop_rows[0])
    return rgb_drop, pagb_drop, first_drop


def _p94_turnoff(log_teff: np.ndarray, first_drop: int, n: int) -> int | None:
    """Main-sequence turnoff: first temperature maximum with a real fall.

    The global maximum would misfire on the youngest isochrones, whose
    stripped Wolf-Rayet tail is hotter than any main-sequence star.
    When no fall completes the scan, the turnoff is identifiable only
    if a mass drop bounds it (the pre-drop maximum); otherwise the
    chain is unresolved and the block classifies 'unknown'.
    """
    to = None
    to_peak, to_i = float(log_teff[0]), 0
    for i in range(1, first_drop):
        if log_teff[i] > to_peak:
            to_peak, to_i = float(log_teff[i]), i
        elif to_peak - log_teff[i] >= _TO_FALL_DEX:
            to = to_i
            break
    if to is None and first_drop < n:
        to = int(np.argmax(log_teff[:first_drop]))
    return to


def _p94_wolf_rayet(log_teff: np.ndarray, mini: np.ndarray, to: int) -> np.ndarray:
    """Stripped hot massive stars: hotter than the turnoff and massive.

    Nothing else in these isochrones can be both (blue HB stars stay
    below _WR_MINI initial mass), so the unified vocabulary's stage for
    them is assigned outright and the giant-branch rules never read them.
    """
    return (log_teff > log_teff[to]) & (mini > _WR_MINI)


def _p94_giant_rows(to: int, wr: np.ndarray, pagb_drop: int | None, n: int) -> np.ndarray:
    """Living post-main-sequence rows the giant-branch rules classify."""
    limit = pagb_drop if pagb_drop is not None else n
    rows = np.arange(to + 1, limit)
    return rows[~wr[rows]]


def _p94_rgb_tip_and_trough(
    log_l: np.ndarray, log_teff: np.ndarray, rows: np.ndarray
) -> tuple[int | None, int | None]:
    """RGB tip and post-ignition trough among ``rows``, or (None, None).

    The tip is the end of the first ascent: the first local luminosity
    maximum among ``rows`` that is the brightest and the reddest point
    so far, lies on the red-giant branch (an RGB tip is a red-giant
    point; the yellow-supergiant turn of a very massive star is not
    one), and is followed within _RGB_TIP_DEPARTURE_ROWS rows by a
    point at least _RGB_TIP_DEPARTURE_DEX bluer — the departure for the
    horizontal branch or a blue loop, however small the luminosity drop
    at the tip (a low-metallicity intermediate-mass star leaves it at
    nearly constant luminosity, so depth is no signature). Consecutive
    rows of equal luminosity and near-equal temperature count as one
    point (the tables print Mbol to 0.001 mag and the top of an ascent
    can appear twice); the tip is the first of them. A subgiant-branch
    wiggle fails the departure test (the star keeps reddening), a
    Hertzsprung-gap plateau fails the reddest test (its end lies bluer
    than the reddest point so far), and an AGB thermal pulse is never
    reached because the first ascent ends before it. The trough is the
    minimum after the tip before the luminosity first rises above it
    again. None when no row qualifies: the data then hold no RGB tip
    (the most massive stars of the youngest isochrones cross to the
    blue without one).
    """
    seq = log_l[rows]
    for a in range(seq.size - 1):
        r = int(rows[a])
        b = a
        while (
            b + 1 < seq.size
            and seq[b + 1] == seq[b]
            and abs(log_teff[rows[b + 1]] - log_teff[r]) <= _RGB_TIP_REDDEST_TOL_DEX
        ):
            b += 1
        if a == 0 or b + 1 >= seq.size or not (seq[a - 1] < seq[a] and seq[b + 1] < seq[b]):
            continue
        so_far = rows[: a + 1]
        if log_teff[r] - log_teff[so_far].min() > _RGB_TIP_REDDEST_TOL_DEX:
            continue
        if log_l[r] < log_l[so_far].max() - 1e-9 or log_teff[r] > _RGB_TIP_MAX_LOGTEFF:
            continue
        after = rows[b + 1 : b + 1 + _RGB_TIP_DEPARTURE_ROWS]
        if after.size == 0 or log_teff[after].max() - log_teff[r] < _RGB_TIP_DEPARTURE_DEX:
            continue
        j = b + 1
        jmin = j
        while j < seq.size and seq[j] <= seq[a]:
            if seq[j] < seq[jmin]:
                jmin = j
            j += 1
        return r, int(rows[jmin])
    return None, None


def _p94_cheb_end(
    log_l: np.ndarray, rows: np.ndarray, tip: int, trough: int, rise: float
) -> int | None:
    """Where core He-burning ends: the final run rising above the trough.

    Central helium exhaustion leaves no feature in the tabulated
    columns, so the AGB onset is the calibrated statistic of the
    registry entry: the first row of the final run of ``rows`` after
    the tip that lies at least ``rise`` dex (``_agb_onset_rise``) above
    the post-ignition trough. The final run, not the first crossing — a
    blue loop lifts the core-burning luminosity over the level and
    back before the AGB rises. None when the last row itself falls
    short: the block carries no AGB.
    """
    after = rows[rows > tip]
    ok = log_l[after] >= log_l[trough] + rise
    if not ok[-1]:
        return None
    short = np.flatnonzero(~ok)
    return int(after[0]) if short.size == 0 else int(after[short[-1] + 1])


def _p94_wd_start(log_teff: np.ndarray, pagb_drop: int | None) -> int | None:
    """Post-AGB/WD boundary: hottest point of the tail."""
    if pagb_drop is None:
        return None
    return int(np.argmax(log_teff[pagb_drop:])) + pagb_drop


def _p94_stage_array(
    *,
    to: int,
    tip: int | None,
    cheb_end: int | None,
    pagb_drop: int | None,
    wd_start: int | None,
    wr: np.ndarray,
    n: int,
) -> np.ndarray:
    """Assemble the stage array from the located boundaries.

    tip None means the RGB tip was not identifiable: the giant rows carry
    'unknown' (the main sequence, the Wolf-Rayet rows and the post-AGB /
    white-dwarf tail are located independently and keep their labels).
    """
    stages = np.full(n, "main_sequence", dtype=object)
    stages[to + 1 :] = "red_giant_branch"
    if tip is None:
        stages[to + 1 :] = "unknown"
    else:
        stages[tip + 1 :] = "core_helium_burning"
        if cheb_end is not None:
            stages[cheb_end:] = "early_asymptotic_giant_branch"
    if pagb_drop is not None:
        stages[pagb_drop:] = "post_agb"
    if wd_start is not None and wd_start + 1 < n:
        stages[wd_start + 1 :] = "white_dwarf"
    stages[wr] = "wolf_rayet"
    return stages


_P94_COMPUTATIONS = {
    "initial_mass": _p94_initial_mass,
    "current_mass": _p94_current_mass,
    "log_luminosity": _p94_log_luminosity,
    "log_surface_gravity": _p94_log_surface_gravity,
    "phase": _p94_phase,
}


# -- reading -----------------------------------------------------------------------


def _attach_references(provenance: Provenance | None) -> Provenance:
    prov = provenance if provenance is not None else Provenance()
    if not prov.scientific_references:
        prov = Provenance(
            data_sources=prov.data_sources,
            assets=prov.assets,
            source_chains=prov.source_chains,
            scientific_references=PADOVA_REFERENCES,
            software_references=prov.software_references,
            transformations=prov.transformations,
        )
    return prov


def _helium_2000(z: float) -> float:
    try:
        return _Y_OF_Z_2000[round(z, 5)]
    except KeyError:
        raise DataIntegrityError(
            f"Z = {z} is not one of the six published padova/2000 "
            f"compositions {sorted(_Y_OF_Z_2000)}; the ReadMe pairing table "
            "no longer describes this file"
        ) from None


def _read_2000(source: str | os.PathLike | TextIO, provenance: Provenance | None) -> IsochroneSet:
    parsed = parse_padova2000(source)
    summary = _load_summary(source)
    identity = padova_identity("2000")
    specs = _FIELD_SPECS["2000"]

    z_values = sorted({b.z for b in parsed.blocks})
    dynamic = {
        "log_age": tuple(sorted({b.log_age for b in parsed.blocks})),
        "initial_z": tuple(z_values),
        "initial_helium": tuple(sorted(_helium_2000(z) for z in z_values)),
        "overshoot": tuple(sorted({float(b.overshoot) for b in parsed.blocks})),
        "initial_feh": tuple(sorted(_feh(z, Z_REFERENCE_2000) for z in z_values)),
    }
    params = resolve_parameters("padova", "isochrones_2000", dynamic)
    prov = _attach_references(provenance)

    isochrones = []
    for block, meta in zip(parsed.blocks, parsed.native.block_metadata):
        # the composition selection coordinate is the source's own Z (the
        # family's native axis); [Fe/H] stays a derived, recorded parameter
        selection = {
            "log_age": block.log_age,
            "initial_z": block.z,
            "overshoot": float(block.overshoot),
        }
        block_native = NativeTable(
            table=parsed.native.table[block.row_start : block.row_stop],
            header=(),
            metadata=dict(parsed.native.metadata),
            block_metadata=(dict(meta),),
        )
        key = (block.overshoot, block.z, block.log_age)
        if summary is not None and key in summary:
            phase = _phase_computation_2000(summary[key])
        elif summary is not None:
            phase = _phase_unavailable(f"no characteristic points exist for grid point {key}")
        else:
            phase = _phase_unavailable(
                "place isochsum.dat (or isochsum.dat.gz) next to isochron.dat"
            )

        isochrones.append(
            Isochrone(
                native=block_native,
                identity=identity,
                parameters=params,
                field_specs=specs,
                provenance=prov,
                selection=selection,
                unified_view=UnifiedView(block_native, specs, computations={"phase": phase}),
            )
        )
    return IsochroneSet(
        isochrones=tuple(isochrones),
        native=parsed.native,
        identity=identity,
        parameters=params,
        provenance=prov,
        indexer="log_age",
    )


def _read_1994(source: str | os.PathLike | TextIO, provenance: Provenance | None) -> IsochroneSet:
    parsed = parse_padova1994(source)
    z = parsed.facts["initial_z"]
    y = parsed.facts["initial_helium"]
    feh = feh_1994(z, y)
    identity = padova_identity("1994")
    specs = _FIELD_SPECS["1994"]

    dynamic = {
        "log_age": tuple(sorted(b.log_age for b in parsed.blocks)),
        "initial_z": (z,),
        "initial_helium": (y,),
        "initial_feh": (feh,),
    }
    params = resolve_parameters("padova", "isochrones_1994", dynamic)
    prov = _attach_references(provenance)

    isochrones = []
    for block, meta in zip(parsed.blocks, parsed.native.block_metadata):
        selection = {"log_age": block.log_age, "initial_z": z}
        block_native = NativeTable(
            table=parsed.native.table[block.row_start : block.row_stop],
            header=(),
            metadata=dict(parsed.native.metadata),
            block_metadata=(dict(meta),),
        )
        isochrones.append(
            Isochrone(
                native=block_native,
                identity=identity,
                parameters=params,
                field_specs=specs,
                provenance=prov,
                selection=selection,
                unified_view=UnifiedView(block_native, specs, computations=dict(_P94_COMPUTATIONS)),
            )
        )
    return IsochroneSet(
        isochrones=tuple(isochrones),
        native=parsed.native,
        identity=identity,
        parameters=params,
        provenance=prov,
        indexer="log_age",
    )


def read_padova(
    source: str | os.PathLike | TextIO,
    provenance: Provenance | None = None,
) -> IsochroneSet:
    """Read one padova archive file into an IsochroneSet."""
    layout = sniff_layout(read_data_lines(source)[:1])
    if layout == "2000":
        return _read_2000(source, provenance)
    if layout == "1994":
        return _read_1994(source, provenance)
    raise SourceUnavailableError(
        "the source is neither padova layout (isochron.dat of "
        "J/A+AS/141/371, or a table1..table6 file of J/A+AS/106/275)"
    )

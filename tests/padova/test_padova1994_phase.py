"""Shape-rule tests of the padova/1994 phase column.

The archive documents no stage vocabulary; the derived phase is pure
shape analysis of the isochrone's own columns. These tests pin the two
giant-branch boundaries the rules locate — the RGB tip as the end of
the first ascent (the first local luminosity maximum that is the
brightest and the reddest point so far on the red-giant branch and is
followed by a departure toward bluer temperature), the AGB onset as the
final run of rows rising 0.5 dex above the post-ignition trough — on
synthetic sequences and on the fixture blocks that exemplify the
regimes where a first-completed-dip / re-exceed-the-tip / depth-only
reading failed, and check the onset rule against padova/2000's
source-labelled EHeb anchors (the calibration the 0.5 dex rise is
founded on).
"""

from __future__ import annotations

from pathlib import Path

from astropy.table import Table
import numpy as np
import pytest

import stellariso
from stellariso.models.padova.backend import (
    _AGB_ONSET_RISES,
    _agb_onset_rise,
    _p94_cheb_end,
    _p94_giant_rows,
    _p94_mass_drops,
    _p94_phase,
    _p94_rgb_tip_and_trough,
    _p94_stage_array,
)
from stellariso.models.padova.reader import parse_padova2000_summary
from stellariso.native import NativeTable
from stellariso.warnings import PhaseMappingWarning

DATA = Path(__file__).parent.parent / "data" / "padova"


def _runs(phases) -> list[tuple[int, int, str]]:
    """Consecutive ``(start, stop, label)`` runs of a label array (stop exclusive)."""
    phases = np.asarray(phases)
    change = np.flatnonzero(phases[1:] != phases[:-1]) + 1
    starts = np.r_[0, change]
    stops = np.r_[change, phases.size]
    return [(int(s), int(e), phases[s]) for s, e in zip(starts, stops)]


def _synthetic_table(*, log_l: np.ndarray, log_teff: np.ndarray) -> NativeTable:
    """A 1994-layout NativeTable of giant rows only (main sequence prepended).

    The shape rules read five native columns; every one the locators do
    not test is held constant (no mass drops, no Wolf-Rayet rows, a
    Salpeter integral that rises with row so the turnoff scan runs).
    """
    n = log_l.size
    table = Table(
        {
            "log(Teff)": np.r_[np.array([3.9, 4.1, 4.2]), log_teff],
            "Mbol": np.r_[np.linspace(6.0, 5.5, 3), 4.77 - 2.5 * log_l],
            "M": np.ones(n + 3),
            "Mwind": np.zeros(n + 3),
            "FLUM": np.linspace(0.1, 1.0, n + 3),
        }
    )
    return NativeTable(table=table)


def _block(grid, log_age: float):
    for iso in grid:
        if iso.selection["log_age"] == log_age:
            return iso
    raise KeyError(log_age)


def _locator_input(iso):
    """The arrays the giant-branch locators read, from one fixture isochrone."""
    u = iso.unified
    log_l = np.asarray(u["log_luminosity"], dtype=float)
    log_teff = np.asarray(u["log_effective_temperature"], dtype=float)
    mini = np.asarray(u["initial_mass"], dtype=float)
    return log_l, log_teff, mini


@pytest.fixture(scope="module")
def solar():
    """The solar-composition table (Z = 0.02, Y = 0.28) of the 1994 fixture."""
    return stellariso.open_grid(DATA / "p1994" / "table5", model="padova/1994")


class TestGiantBranchLocators:
    """The two locators on synthetic sequences."""

    def test_tip_is_the_end_of_the_first_ascent(self):
        # a subgiant dip (0.27 dex, row 1) followed by the ascent to the
        # tip (row 5) and the helium-ignition drop (1.0 dex): the dip is
        # a local maximum that is the brightest and reddest point so far,
        # but the star keeps reddening after it (no departure toward
        # blue), so it is not the tip
        log_l = np.array([2.0, 3.0, 2.73, 3.3, 3.6, 3.7, 2.7, 2.9, 3.0])
        log_teff = np.array([3.74, 3.72, 3.71, 3.70, 3.66, 3.65, 3.70, 3.70, 3.70])
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, rows)
        assert (tip, trough) == (5, 6)

    def test_tip_survives_a_clump_brighter_than_the_first_ascent(self):
        # intermediate-mass isochrone: the core-burning clump of larger
        # initial mass outshines the first-ascent maximum; the tip stays
        # the end of the first ascent
        log_l = np.array([3.0, 3.21, 3.05, 2.6, 3.3, 3.49, 3.4])
        log_teff = np.r_[np.array([3.9, 3.5]), np.full(5, 3.6)]
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (1, 3)

    def test_descent_toward_red_is_not_a_tip(self):
        # the Hertzsprung-gap crossing of a massive star: a 0.29 dex
        # plateau descending toward redder temperature (rows 0-6), then
        # the real first ascent (rows 7-10) and the 0.27 dex ignition
        # drop toward bluer temperature (rows 11-12). The gap plateau is
        # the deeper descent and has no local maximum; the real tip is
        # the first ascent's reddest and brightest point.
        log_l = np.array(
            [4.26, 4.26, 4.26, 4.20, 4.10, 4.00, 3.97, 4.20, 4.44, 4.55, 4.48, 4.30, 4.28]
        )
        log_teff = np.array(
            [4.16, 4.08, 3.98, 3.85, 3.75, 3.65, 3.63, 3.58, 3.56, 3.555, 3.566, 3.58, 3.60]
        )
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, rows)
        assert (tip, trough) == (9, 12)
        assert log_teff[trough] >= log_teff[tip]

    def test_tip_needs_no_luminosity_drop(self):
        # low-metallicity intermediate-mass star: the tip (row 2) is the
        # reddest and brightest point of the ascent and the star leaves
        # it toward a blue loop at nearly constant luminosity (a 0.05 dex
        # dip); the departure, not the depth, identifies it
        log_l = np.array([2.80, 2.94, 3.02, 2.97, 3.03, 3.07, 3.09, 3.08, 3.05, 3.10, 3.16, 3.20])
        log_teff = np.array(
            [3.73, 3.714, 3.709, 3.719, 3.743, 3.773, 3.831, 3.893, 3.947, 3.995, 4.012, 3.986]
        )
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (2, 3)
        assert log_l[tip] - log_l[trough] < 0.1

    def test_departure_toward_blue_is_required(self):
        # a subgiant-branch wiggle: a local maximum (row 1) that is the
        # brightest and reddest point so far, but the star keeps reddening
        # (0.005 dex of blueward motion within the window); nothing
        # qualifies and the locator returns None instead of a guess
        log_l = np.array([2.0, 2.1, 2.08, 2.2, 2.3, 2.4, 2.5])
        log_teff = np.array([3.70, 3.68, 3.685, 3.67, 3.66, 3.65, 3.64])
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert tip is None
        assert trough is None

    def test_yellow_turn_is_not_a_tip(self):
        # a very massive star crosses to the yellow side and turns back
        # to blue at log Teff 3.81 (row 3): the turn is the brightest and
        # reddest point so far with a departure, but it is not a
        # red-giant point; the same turn at log Teff 3.70 is a tip
        log_l = np.array([5.80, 5.85, 5.90, 5.93, 5.90, 5.89, 5.88])
        log_teff = np.array([4.30, 4.10, 3.95, 3.81, 4.39, 4.48, 4.55])
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (None, None)
        log_teff[3] = 3.70
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (3, 6)

    def test_plateau_end_of_a_flat_crossing_is_not_a_tip(self):
        # the 35.8 Msun star of the Z = 0.02, log age 6.7 block: four rows
        # of equal luminosity while the temperature still drops 0.04-0.12
        # dex per row (not one point), then a local maximum (row 10) that
        # lies 0.03 dex bluer than the reddest point so far (row 9)
        log_l = np.array(
            [
                5.57,
                5.58,
                5.58,
                5.58,
                5.58,
                5.56,
                5.57,
                5.60,
                5.63,
                5.66,
                5.67,
                5.66,
                5.65,
                5.64,
                5.63,
                5.62,
                5.61,
            ]
        )
        log_teff = np.array(
            [
                4.28,
                4.24,
                4.19,
                4.12,
                4.00,
                3.91,
                3.82,
                3.76,
                3.74,
                3.71,
                3.74,
                3.84,
                3.91,
                4.00,
                4.04,
                4.10,
                4.16,
            ]
        )
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (None, None)

    def test_near_transition_tip_with_a_small_drop(self):
        # a 21.8 Msun star reaches the table's red-giant temperature
        # (row 4: the brightest and reddest point so far) and leaves it
        # with a 0.09 dex drop toward blue; found like any other tip
        log_l = np.array(
            [5.16, 5.14, 5.04, 5.21, 5.25, 5.18, 5.16, 5.16, 5.16, 5.17, 5.17, 5.20, 5.25]
        )
        log_teff = np.array(
            [4.35, 4.21, 3.96, 3.61, 3.59, 3.58, 3.60, 3.62, 3.65, 3.67, 3.70, 3.72, 3.74]
        )
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (4, 6)

    def test_flat_top_counts_as_one_point(self):
        # the top of an ascent tabulated twice (equal luminosity, the
        # temperature within the print precision): one point, the tip is
        # its first row
        log_l = np.array([3.0, 3.2, 3.31, 3.31, 1.8, 1.85, 1.9])
        log_teff = np.array([3.60, 3.59, 3.59, 3.589, 3.70, 3.70, 3.71])
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, np.arange(log_l.size))
        assert (tip, trough) == (2, 4)

    def test_agb_onset_takes_the_final_run_not_the_first_crossing(self):
        # a blue loop lifts the core-burning luminosity over the level
        # and back before the real AGB rise; the tip is the red row 1,
        # the ignition descent lands on the bluer trough row 2
        log_l = np.array([2.8, 3.0, 2.0, 2.3, 2.7, 2.4, 2.5, 2.6, 2.7, 2.8, 3.0])
        log_teff = np.r_[3.52, 3.5, np.full(9, 3.6)]
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, rows)
        assert (tip, trough) == (1, 2)
        # threshold 2.5: row 4 (2.7) crosses first, row 5 (2.4) falls
        # back, the final run starts at row 6
        assert _p94_cheb_end(log_l, rows, tip, trough, 0.5) == 6

    def test_no_agb_when_the_last_row_falls_short(self):
        log_l = np.array([2.8, 3.0, 2.0, 2.2, 2.3, 2.1])
        log_teff = np.r_[3.52, 3.5, np.full(4, 3.6)]
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, rows)
        assert _p94_cheb_end(log_l, rows, tip, trough, 0.5) is None

    def test_locators_read_only_the_rows_given(self):
        # a drop among rows the search does not hold (a Wolf-Rayet tail,
        # the remnant rows) never moves the boundaries
        log_l = np.array([2.0, 3.0, 2.0, 2.6, 3.5, 3.6, 6.0, 1.0])
        log_teff = np.r_[np.linspace(4.0, 3.5, 2), np.full(6, 3.6)]
        rows = np.arange(6)
        tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, rows)
        assert (tip, trough) == (1, 2)
        assert _p94_cheb_end(log_l, rows, tip, trough, 0.5) == 3

    def test_giant_rows_skip_the_wolf_rayet_and_remnant_rows(self):
        wr = np.array([False, False, False, True, False, True, True, False, False])
        rows = _p94_giant_rows(to=1, wr=wr, pagb_drop=8, n=9)
        assert rows.tolist() == [2, 4, 7]

    def test_second_luminosity_break_is_the_post_agb_jump(self):
        # two mass discontinuities, both breaking the luminosity by more
        # than 0.3 dex (the helium flash at row 4, the post-AGB jump at
        # row 8): the first is the RGB drop, the second the post-AGB
        # boundary
        mass = np.array([1.0, 1.0, 1.0, 1.0, 0.9, 0.9, 0.9, 0.9, 0.6, 0.6])
        log_l = np.array([2.0, 2.5, 3.0, 3.3, 1.5, 1.6, 1.7, 3.5, 3.1, 3.1])
        rgb_drop, pagb_drop, first_drop = _p94_mass_drops(mass, log_l, mass.size)
        assert (rgb_drop, pagb_drop, first_drop) == (4, 8, 4)


class TestUnresolvedRgbTip:
    """tip None keeps every independently located label and blanks only the giants."""

    def test_stage_array_with_tip_none(self):
        wr = np.zeros(14, dtype=bool)
        wr[5] = True
        stages = _p94_stage_array(
            to=2, tip=None, cheb_end=None, pagb_drop=10, wd_start=12, wr=wr, n=14
        )
        assert stages.tolist() == [
            "main_sequence",
            "main_sequence",
            "main_sequence",
            "unknown",
            "unknown",
            "wolf_rayet",
            "unknown",
            "unknown",
            "unknown",
            "unknown",
            "post_agb",
            "post_agb",
            "post_agb",
            "white_dwarf",
        ]

    def test_unknown_tip_warns(self):
        # a very massive star's crossing to the yellow side and back
        # (no red-giant point) drives the warning through the whole
        # phase computation: the main sequence keeps its label, the giant
        # rows go 'unknown'
        nt = _synthetic_table(
            log_l=np.array([5.80, 5.85, 5.90, 5.93, 5.90, 5.89, 5.88]),
            log_teff=np.array([4.10, 4.05, 3.98, 3.85, 4.39, 4.48, 4.55]),
        )
        with pytest.warns(PhaseMappingWarning, match="no end of the first ascent"):
            phases = _p94_phase(nt)
        assert _runs(phases) == [(0, 3, "main_sequence"), (3, 10, "unknown")]


class TestSolarTableRegimes:
    """The solar-table blocks where the former rules mislabelled the giants."""

    def test_subgiant_dip_is_not_the_rgb_tip(self, solar):
        # log age 9.0: the subgiant branch dips 0.27 dex after row 47;
        # the real tip is row 78 (log L 2.644) and the helium-flash drop
        # bottoms at row 88 (1.672); the drop itself and the clump are
        # core helium burning, the AGB starts at row 93
        phases = _block(solar, 9.0).unified["phase"]
        assert _runs(phases) == [
            (0, 45, "main_sequence"),
            (45, 79, "red_giant_branch"),
            (79, 93, "core_helium_burning"),
            (93, 124, "early_asymptotic_giant_branch"),
            (124, 135, "post_agb"),
            (135, 165, "white_dwarf"),
        ]

    def test_old_block_agb_starts_above_the_trough_not_at_the_tip(self, solar):
        # log age 10.0: the early AGB rises from far below the tip
        # luminosity and starts at row 78, the first row of the final
        # run at least 0.380 dex (the Z >= 0.004, log age >= 9.15 cell)
        # above the row-70 trough
        iso = _block(solar, 10.0)
        log_l = np.asarray(iso.unified["log_luminosity"], dtype=float)
        phases = np.asarray(iso.unified["phase"])
        rise = _agb_onset_rise(0.02, 10.0)
        assert rise == 0.380
        assert log_l[78] - log_l[70] >= rise
        assert log_l[77] - log_l[70] < rise
        assert set(phases[70:78]) == {"core_helium_burning"}
        assert set(phases[78:102]) == {"early_asymptotic_giant_branch"}
        assert set(phases[102:]) == {"post_agb", "white_dwarf"}

    def test_gap_crossing_plateau_is_not_the_rgb_tip(self, solar):
        # log age 7.0 (tip star 17.96 Msun): rows 83-112 are the
        # Hertzsprung-gap crossing (luminosity flat near 4.97 while the
        # star reddens from log Teff 4.35 to 3.62) — the former
        # largest-drop tip sat at row 82, before it, and labelled the
        # whole first ascent core helium burning. The real tip is row 117
        # (log L 5.116, log Teff 3.561) with a 0.136 dex ignition drop
        # toward bluer temperature (row 119, log Teff 3.585); no later
        # row rises 0.5 dex above that trough, so the block carries no
        # AGB.
        iso = _block(solar, 7.0)
        log_l, log_teff, _ = _locator_input(iso)
        assert log_teff[119] >= log_teff[117]
        assert 0.13 < log_l[117] - log_l[119] < 0.14
        phases = np.asarray(iso.unified["phase"])
        assert _runs(phases) == [
            (0, 71, "main_sequence"),
            (71, 118, "red_giant_branch"),
            (118, 134, "core_helium_burning"),
        ]

    def test_near_transition_tip_resolves(self, solar):
        # log age 6.9 (tip star 21.8 Msun): the star reaches the table's
        # red-giant temperature at row 82 (log L 5.252, log Teff 3.581)
        # and leaves it with a 0.096 dex drop toward bluer temperature
        # (row 86); a descent rule with a 0.1 dex floor left the block
        # unknown
        iso = _block(solar, 6.9)
        log_l, log_teff, _ = _locator_input(iso)
        assert log_teff[86] >= log_teff[82]
        assert 0.09 < log_l[82] - log_l[86] < 0.10
        assert _runs(iso.unified["phase"]) == [
            (0, 62, "main_sequence"),
            (62, 83, "red_giant_branch"),
            (83, 99, "core_helium_burning"),
        ]

    def test_plateau_end_block_is_unknown_with_its_wolf_rayet_tail(self, solar):
        # log age 6.7 (35.8 Msun): the star reaches its reddest point at
        # row 101 and turns back to blue at nearly constant luminosity;
        # the 0.112 dex descent a depth rule took for the tip starts at
        # row 103, 0.13 dex bluer than the reddest point so far. The
        # stripped tail (31 rows) is claimed by its own rule and keeps
        # its label; the remaining giant rows are 'unknown' with a warning
        with pytest.warns(PhaseMappingWarning, match="no end of the first ascent"):
            phases = _block(solar, 6.7).unified["phase"]
        assert _runs(phases) == [
            (0, 64, "main_sequence"),
            (64, 120, "unknown"),
            (120, 151, "wolf_rayet"),
        ]

    def test_yellow_turn_block_is_unknown_with_its_wolf_rayet_tail(self, solar):
        # log age 6.6 (51.9 Msun): the star turns back to blue at log Teff
        # 3.810, a yellow-supergiant point 0.2 dex bluer than the table's
        # red-giant branch; the turn is the brightest and reddest point so
        # far with a departure, but an RGB tip is a red-giant point
        with pytest.warns(PhaseMappingWarning, match="no end of the first ascent"):
            phases = _block(solar, 6.6).unified["phase"]
        assert _runs(phases) == [
            (0, 67, "main_sequence"),
            (67, 119, "unknown"),
            (119, 158, "wolf_rayet"),
        ]


class TestLowMetallicityBlocks:
    """The lowest-metallicity fixture blocks: the no-drop regime and the oldest block."""

    @pytest.fixture(scope="module")
    def table1(self):
        return stellariso.open_grid(DATA / "p1994" / "table1", model="padova/1994")

    def test_tip_without_a_luminosity_signature(self, table1):
        # Z = 0.0004, log age 8.2 (tip star 3.8 Msun): rows 66-69 rise to
        # the reddest and brightest point of the first ascent (row 69, log
        # L 3.016, log Teff 3.709), row 70 drops only 0.044 dex toward
        # blue and rows 71-82 are the blue loop out to log Teff 4.012. A
        # depth rule landed on an AGB wiggle or gave up; the end of the
        # first ascent is the tip.
        iso = _block(table1, 8.2)
        log_l, log_teff, _ = _locator_input(iso)
        assert log_teff[70] >= log_teff[69]
        assert 0.04 < log_l[69] - log_l[70] < 0.05
        # the AGB starts at row 95: 0.215 dex above the row-70 trough is
        # this cell's rise (Z < 0.004, log age < 8.5); 0.5 dex started it
        # six rows later
        assert _agb_onset_rise(0.0004, 8.2) == 0.215
        assert log_l[95] - log_l[70] >= 0.215 > log_l[94] - log_l[70]
        assert _runs(iso.unified["phase"]) == [
            (0, 44, "main_sequence"),
            (44, 70, "red_giant_branch"),
            (70, 95, "core_helium_burning"),
            (95, 120, "early_asymptotic_giant_branch"),
        ]

    def test_oldest_block_post_agb_jump_breaks_the_luminosity(self, table1):
        # Z = 0.0004, log age 10.3: the first ascent ends at row 53 (log L
        # 3.276) and the helium flash drops 1.77 dex to the blue horizontal
        # branch (row 54); the second ascent ends at the AGB tip (row 79,
        # log L 3.440) and the post-AGB jump at row 80 breaks the
        # luminosity by 0.304 dex — more than the RGB-drop threshold, so a
        # rule that classifies only the first breaking drop left it
        # unassigned, let the giant rows run into the white-dwarf tail,
        # and took the AGB tip for the RGB tip.
        iso = _block(table1, 10.3)
        u = iso.unified
        log_l, log_teff, _ = _locator_input(iso)
        mass = np.asarray(iso.native["M"], dtype=float)
        rgb_drop, pagb_drop, _ = _p94_mass_drops(mass, log_l, log_l.size)
        assert (rgb_drop, pagb_drop) == (54, 80)
        assert log_l[53] - log_l[54] > 1.7
        assert 0.30 < log_l[79] - log_l[80] < 0.31
        # the AGB starts at row 64, 0.310 dex above the row-54 trough (the
        # Z < 0.004, log age >= 9.15 cell): row 63 (0.308 dex above it) is
        # still on the blue horizontal branch at log Teff 3.834, bluer than
        # any source-labelled EHeb point of padova/2000; 0.5 dex started the
        # AGB one row later still
        assert _agb_onset_rise(0.0004, 10.3) == 0.310
        assert log_l[64] - log_l[54] >= 0.310 > log_l[63] - log_l[54]
        assert log_teff[63] > 3.80 > log_teff[64]
        assert _runs(u["phase"]) == [
            (0, 12, "main_sequence"),
            (12, 54, "red_giant_branch"),
            (54, 64, "core_helium_burning"),
            (64, 80, "early_asymptotic_giant_branch"),
            (80, 96, "post_agb"),
            (96, 112, "white_dwarf"),
        ]

    def test_yellow_turn_at_low_metallicity_is_unknown(self):
        # Z = 0.001, log age 7.1 (17 Msun): the star crosses to log Teff
        # 3.759 and turns back to blue — 0.09 dex bluer than the table's
        # red-giant tips (3.65-3.67) and just above the red-giant limit;
        # the shape qualifies, the temperature does not
        grid = stellariso.open_grid(DATA / "p1994" / "table2", model="padova/1994")
        with pytest.warns(PhaseMappingWarning, match="no end of the first ascent"):
            phases = _block(grid, 7.1).unified["phase"]
        assert _runs(phases) == [(0, 66, "main_sequence"), (66, 142, "unknown")]


class TestOnsetCalibratedOnPadova2000:
    """The onset rule against the 2000 release's source-labelled EHeb anchors.

    Central helium exhaustion leaves no shape signature, so the onset is
    a calibrated statistic: applied to the padova/2000 rows as if they
    were unlabelled, it must reproduce the AGB counted from that
    release's own EHeb anchor. The fixture carries five isochrones, four
    of them with every calibration anchor; the calibration population is
    the overshoot=1 grid, the fifth anchored block being the release's
    Schwarzschild-criterion comparison set.
    """

    @staticmethod
    def _eheb_points() -> dict:
        """(overshoot, Z, log age) -> the EHeb point's (log L, log Teff).

        isochsum.dat is fixed-width: the stage label at bytes 85-89, log L
        at 39-44 and log Teff at 45-50 of its row (the ReadMe's byte
        description). The anchor is the isochrone row nearest in these two
        printed quantities — not the row of the printed Mini, which has
        four decimals where the mass grid has more.
        """
        out = {}
        for line in (DATA / "p2000" / "isochsum.dat").read_text().splitlines():
            if line[85:89].strip() != "EHeb":
                continue
            key = (int(line[0]), float(line[2:9]), float(line[20:25]))
            out[key] = (float(line[39:44]), float(line[45:50]))
        return out

    @pytest.fixture(scope="module")
    def calibrated(self) -> dict:
        """Per fully anchored fixture isochrone: onset - EHeb row, AGB volume-proxy error."""
        anchors = parse_padova2000_summary(DATA / "p2000" / "isochsum.dat")
        points = self._eheb_points()
        grid = stellariso.open_grid(DATA / "p2000", model="padova/2000")
        out = {}
        for iso in grid:
            key = (
                int(iso.selection["overshoot"]),
                iso.selection["initial_z"],
                iso.selection["log_age"],
            )
            anchor = anchors.get(key, {})
            if not {"TO", "BHeb", "EHeb", "1TP"} <= set(anchor):
                continue
            u = iso.unified
            log_l = np.asarray(u["log_luminosity"], dtype=float)
            log_teff = np.asarray(u["log_effective_temperature"], dtype=float)
            rows = np.flatnonzero(np.asarray(u["phase"]) != "main_sequence")
            tip, trough = _p94_rgb_tip_and_trough(log_l, log_teff, rows)
            assert tip is not None
            rise = _agb_onset_rise(key[1], key[2])
            onset = _p94_cheb_end(log_l, rows, tip, trough, rise)
            l0, t0 = points[key]
            eheb = int(np.argmin((log_l - l0) ** 2 + (log_teff - t0) ** 2))
            # Salpeter numbers per row from the source's own FLUM integral
            weight = np.gradient(-np.asarray(iso.native["FLUM"], dtype=float))
            volume = weight * 10 ** (0.75 * log_l)
            out[key] = (onset - eheb, volume[onset:].sum() / volume[eheb:].sum() - 1.0)
        return out

    def test_every_fully_anchored_fixture_isochrone_is_checked(self, calibrated):
        assert len(calibrated) == 4

    def test_onset_lands_within_three_rows_of_the_eheb_anchor(self, calibrated):
        # the three overshoot=1 isochrones are the calibrated population;
        # the Schwarzschild comparison isochrone (overshoot 0) is not, and
        # is 5 rows late
        assert max(abs(o) for k, (o, _) in calibrated.items() if k[0] == 1) <= 3
        assert calibrated[(0, 0.019, 9.0)][0] == 5

    def test_agb_volume_proxy_within_ten_percent(self, calibrated):
        assert all(abs(error) < 0.10 for _, error in calibrated.values())


class TestOnsetRiseCells:
    """The calibrated rise is a function of the isochrone's (Z, log age) cell."""

    def test_the_six_cells_and_their_edges(self):
        assert [round(_agb_onset_rise(0.02, a), 3) for a in (8.0, 9.0, 10.0)] == [
            0.305,
            0.505,
            0.380,
        ]
        assert [round(_agb_onset_rise(0.001, a), 3) for a in (8.0, 9.0, 10.0)] == [
            0.215,
            0.480,
            0.310,
        ]
        # the edges belong to the upper band: the first secondary-clump age
        # is 8.5, the first horizontal-branch age 9.15; Z = 0.004 is the
        # metal-rich side
        assert _agb_onset_rise(0.004, 8.5) == _AGB_ONSET_RISES[0][1]
        assert _agb_onset_rise(0.004, 9.15) == _AGB_ONSET_RISES[0][2]
        assert _agb_onset_rise(0.001, 8.5) == _AGB_ONSET_RISES[1][1]
        assert _agb_onset_rise(0.001, 9.15) == _AGB_ONSET_RISES[1][2]

    def test_numpy_scalars_read_the_same_cells(self):
        # a numpy bool plus a numpy bool is their disjunction, not a count
        assert _agb_onset_rise(np.float64(0.02), np.float64(10.0)) == 0.380
        assert _agb_onset_rise(np.float64(0.001), np.float64(9.2)) == 0.310
        assert _agb_onset_rise(np.float64(0.02), np.float64(9.0)) == 0.505

    def test_the_phase_takes_the_rise_of_its_own_block(self):
        # the same giant rows under two cells of one metallicity: the row
        # 0.35 dex above the trough lies between the two rises, so the
        # younger block's AGB starts one row earlier (three main-sequence
        # rows are prepended by the synthetic table)
        log_l = np.array([2.8, 3.0, 2.0, 2.25, 2.35, 2.55, 2.8, 3.0])
        log_teff = np.r_[3.52, 3.5, np.full(6, 3.6)]
        for z, log_age, onset in ((0.02, 10.0, 8), (0.02, 7.0, 7)):
            nt = _synthetic_table(log_l=log_l, log_teff=log_teff)
            table = NativeTable(
                table=nt.table,
                metadata={"initial_z": z},
                block_metadata=({"log_age": log_age},),
            )
            phases = _p94_phase(table)
            assert _runs(phases) == [
                (0, 3, "main_sequence"),
                (3, 5, "red_giant_branch"),
                (5, onset, "core_helium_burning"),
                (onset, 11, "early_asymptotic_giant_branch"),
            ]

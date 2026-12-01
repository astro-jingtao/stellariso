"""Shape-rule tests of the padova/1994 phase column.

The archive documents no stage vocabulary; the derived phase is pure
shape analysis of the isochrone's own columns. These tests pin the two
giant-branch boundaries the rules locate — the RGB tip at the maximum
preceding the largest luminosity drop, the AGB onset as the final run
of rows rising 0.5 dex above the post-ignition trough — on synthetic
sequences and on the solar-table fixture blocks that exemplify the
regimes where a first-completed-dip / re-exceed-the-tip reading failed,
and check the onset rule against padova/2000's source-labelled EHeb
anchors (the calibration the 0.5 dex rise is founded on).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import stellariso
from stellariso.models.padova.backend import (
    _AGB_ONSET_RISE_DEX,
    _p94_cheb_end,
    _p94_giant_rows,
    _p94_rgb_tip_and_trough,
)
from stellariso.models.padova.reader import parse_padova2000_summary

DATA = Path(__file__).parent.parent / "data" / "padova"


def _runs(phases) -> list[tuple[int, int, str]]:
    """Consecutive ``(start, stop, label)`` runs of a label array (stop exclusive)."""
    phases = np.asarray(phases)
    change = np.flatnonzero(phases[1:] != phases[:-1]) + 1
    starts = np.r_[0, change]
    stops = np.r_[change, phases.size]
    return [(int(s), int(e), phases[s]) for s, e in zip(starts, stops)]


def _block(grid, log_age: float):
    for iso in grid:
        if iso.selection["log_age"] == log_age:
            return iso
    raise KeyError(log_age)


@pytest.fixture(scope="module")
def solar():
    """The solar-composition table (Z = 0.02, Y = 0.28) of the 1994 fixture."""
    return stellariso.open_grid(DATA / "p1994" / "table5", model="padova/1994")


class TestGiantBranchLocators:
    """The two locators on synthetic luminosity sequences."""

    def test_tip_is_the_maximum_before_the_largest_drop(self):
        # a subgiant dip (0.27 dex) followed by the helium-ignition drop
        # (1.0 dex): the tip is the RGB-tip maximum, not the peak that
        # completed the first dip
        log_l = np.array([2.0, 3.0, 2.73, 3.3, 3.6, 3.7, 2.7, 2.9, 3.0])
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, rows)
        assert (tip, trough) == (5, 6)

    def test_tip_survives_a_clump_brighter_than_the_first_ascent(self):
        # intermediate-mass isochrone: the core-burning clump of larger
        # initial mass outshines the first-ascent maximum; the tip stays
        # the maximum before the drop
        log_l = np.array([3.0, 3.21, 3.05, 2.6, 3.3, 3.49, 3.4])
        tip, trough = _p94_rgb_tip_and_trough(log_l, np.arange(log_l.size))
        assert (tip, trough) == (1, 3)

    def test_agb_onset_takes_the_final_run_not_the_first_crossing(self):
        # a blue loop lifts the core-burning luminosity over the level
        # and back before the real AGB rise
        log_l = np.array([3.0, 2.0, 2.3, 2.7, 2.4, 2.5, 2.6, 2.7, 2.8, 3.0])
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, rows)
        assert (tip, trough) == (0, 1)
        # threshold 2.5: row 3 (2.7) crosses first, row 4 (2.4) falls
        # back, the final run starts at row 5
        assert _p94_cheb_end(log_l, rows, tip, trough) == 5

    def test_no_agb_when_the_last_row_falls_short(self):
        log_l = np.array([3.0, 2.0, 2.2, 2.3, 2.1])
        rows = np.arange(log_l.size)
        tip, trough = _p94_rgb_tip_and_trough(log_l, rows)
        assert _p94_cheb_end(log_l, rows, tip, trough) is None

    def test_locators_read_only_the_rows_given(self):
        # a drop among rows the search does not hold (a Wolf-Rayet tail,
        # the remnant rows) never moves the boundaries
        log_l = np.array([2.0, 3.0, 2.0, 2.6, 3.5, 3.6, 6.0, 1.0])
        rows = np.arange(6)
        tip, trough = _p94_rgb_tip_and_trough(log_l, rows)
        assert (tip, trough) == (1, 2)
        assert _p94_cheb_end(log_l, rows, tip, trough) == 3

    def test_giant_rows_skip_the_wolf_rayet_and_remnant_rows(self):
        wr = np.array([False, False, False, True, False, True, True, False, False])
        rows = _p94_giant_rows(to=1, wr=wr, pagb_drop=8, n=9)
        assert rows.tolist() == [2, 4, 7]


class TestSolarTableRegimes:
    """The solar-table blocks where the former rules mislabelled the AGB."""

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
        # luminosity and starts at row 79, the first row of the final
        # run at least 0.5 dex above the row-70 trough
        iso = _block(solar, 10.0)
        log_l = np.asarray(iso.unified["log_luminosity"], dtype=float)
        phases = np.asarray(iso.unified["phase"])
        assert log_l[79] - log_l[70] >= _AGB_ONSET_RISE_DEX
        assert log_l[78] - log_l[70] < _AGB_ONSET_RISE_DEX
        assert set(phases[70:79]) == {"core_helium_burning"}
        assert set(phases[79:102]) == {"early_asymptotic_giant_branch"}
        assert set(phases[102:]) == {"post_agb", "white_dwarf"}

    def test_intermediate_mass_clump_is_core_helium_burning(self, solar):
        # log age 7.0: the core-burning sequence of initial masses above
        # the tip mass outshines the first-ascent maximum and was
        # labelled AGB wholesale by the re-exceed-the-tip reading
        phases = _block(solar, 7.0).unified["phase"]
        assert _runs(phases) == [
            (0, 71, "main_sequence"),
            (71, 83, "red_giant_branch"),
            (83, 133, "core_helium_burning"),
            (133, 134, "early_asymptotic_giant_branch"),
        ]

    def test_youngest_block_resolves_with_its_wolf_rayet_tail(self, solar):
        # log age 6.7: the stripped tail (31 rows) is claimed by its own
        # rule and never read as giant-branch rows; the remaining giants
        # resolve, and the block carries no AGB
        phases = _block(solar, 6.7).unified["phase"]
        assert _runs(phases) == [
            (0, 64, "main_sequence"),
            (64, 104, "red_giant_branch"),
            (104, 120, "core_helium_burning"),
            (120, 151, "wolf_rayet"),
        ]


class TestOnsetCalibratedOnPadova2000:
    """The onset rule against the 2000 release's source-labelled EHeb anchors.

    Central helium exhaustion leaves no shape signature, so the onset is
    a calibrated statistic: applied to the padova/2000 rows as if they
    were unlabelled, it must reproduce the AGB counted from that
    release's own EHeb anchor. The fixture carries five isochrones, four
    of them with every calibration anchor (the 7.80 block has no 1TP).
    """

    @pytest.fixture(scope="module")
    def calibrated(self) -> dict:
        """Per fully anchored fixture isochrone: onset - EHeb row, AGB volume-proxy error."""
        anchors = parse_padova2000_summary(DATA / "p2000" / "isochsum.dat")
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
            mini = np.asarray(u["initial_mass"], dtype=float)
            log_l = np.asarray(u["log_luminosity"], dtype=float)
            rows = np.flatnonzero(np.asarray(u["phase"]) != "main_sequence")
            tip, trough = _p94_rgb_tip_and_trough(log_l, rows)
            onset = _p94_cheb_end(log_l, rows, tip, trough)
            eheb = int(np.searchsorted(mini, anchor["EHeb"], side="right")) - 1
            # Salpeter numbers per row from the source's own FLUM integral
            weight = np.gradient(-np.asarray(iso.native["FLUM"], dtype=float))
            volume = weight * 10 ** (0.75 * log_l)
            out[key] = (onset - eheb, volume[onset:].sum() / volume[eheb:].sum() - 1.0)
        return out

    def test_every_fully_anchored_fixture_isochrone_is_checked(self, calibrated):
        assert len(calibrated) == 4

    def test_onset_lands_within_five_rows_of_the_eheb_anchor(self, calibrated):
        assert max(abs(offset) for offset, _ in calibrated.values()) <= 5

    def test_agb_volume_proxy_within_ten_percent(self, calibrated):
        assert all(abs(error) < 0.10 for _, error in calibrated.values())

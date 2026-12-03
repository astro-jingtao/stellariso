"""Unified-layer tests for the two padova products."""

from __future__ import annotations

from pathlib import Path
import shutil
import warnings

import numpy as np
import pytest

from stellariso.core import FieldOrigin
from stellariso.exceptions import SourceUnavailableError
from stellariso.models.padova.backend import (
    MBOL_SUN_1994,
    X_REFERENCE_1994,
    Z_REFERENCE_1994,
    Z_REFERENCE_2000,
    feh_1994,
    invert_flum,
    read_padova,
)
from stellariso.warnings import PhaseMappingWarning

DATA = Path(__file__).parent.parent / "data" / "padova"


@pytest.fixture(scope="module")
def set_2000():
    return read_padova(DATA / "p2000" / "isochron.dat")


@pytest.fixture(scope="module")
def set_1994():
    return read_padova(DATA / "p1994" / "table5")


def _iso(set_, **coords):
    for iso in set_:
        if all(iso.selection[k] == v for k, v in coords.items()):
            return iso
    raise KeyError(coords)


class TestPadova2000Unified:
    def test_native_direct_fields(self, set_2000):
        iso = _iso(set_2000, log_age=9.0, initial_z=0.019, overshoot=1.0)
        u, nt = iso.unified, iso.native
        assert np.array_equal(u["initial_mass"], nt["Mini"])
        assert np.array_equal(u["current_mass"], nt["Mact"])
        assert np.array_equal(u["log_luminosity"], nt["logL"])
        assert np.array_equal(u["log_effective_temperature"], nt["logTeff"])
        assert np.array_equal(u["log_surface_gravity"], nt["logg"])
        assert np.allclose(u["effective_temperature"], 10.0 ** nt["logTeff"])

    def test_field_origins(self, set_2000):
        iso = _iso(set_2000, log_age=9.0, initial_z=0.019, overshoot=1.0)
        assert iso.field_info("initial_mass").origin is FieldOrigin.NATIVE
        assert iso.field_info("phase").origin is FieldOrigin.DERIVED
        assert iso.field_info("native_phase").origin is FieldOrigin.MISSING
        assert iso.field_info("log_radius").origin is FieldOrigin.MISSING

    def test_phase_anchored_on_isochsum_points(self, set_2000):
        iso = _iso(set_2000, log_age=9.0, initial_z=0.019, overshoot=1.0)
        u = iso.unified
        # anchors of this isochrone: TO 1.7933, RGBb 2.0728, RGBt 2.0866,
        # EHeb 2.2986, 1TP 2.308 (BHeb 2.0913 collapses into the RGBt
        # boundary: the first present alias wins the chain slot)
        probes = {
            1.0: "main_sequence",
            1.9: "subgiant",
            2.08: "red_giant_branch",
            2.09: "core_helium_burning",
            2.30: "early_asymptotic_giant_branch",
            2.31: "thermally_pulsing_asymptotic_giant_branch",
        }
        mini = np.asarray(u["initial_mass"], dtype=float)
        for mass, stage in probes.items():
            i = int(np.searchsorted(mini, mass, side="right")) - 1
            assert u["phase"][i] == stage, (mass, i, u["phase"][i])

    def test_missing_anchor_extends_stage(self, set_2000):
        # the young isochrone (7.80) has no 1TP: its most massive rows
        # stay in early_asymptotic_giant_branch through the C-ignition end
        iso = _iso(set_2000, log_age=7.8, initial_z=0.019, overshoot=1.0)
        u = iso.unified
        assert u["phase"][-1] == "early_asymptotic_giant_branch"
        assert "thermally_pulsing_asymptotic_giant_branch" not in set(u["phase"])

    def test_phase_without_summary_companion_fails_loudly(self, set_2000, tmp_path):
        lone = tmp_path / "isochron.dat"
        shutil.copy(DATA / "p2000" / "isochron.dat", lone)
        lone_set = read_padova(lone)
        iso = lone_set[0]
        # every native field still works
        assert iso.unified["initial_mass"][0] == pytest.approx(0.15, abs=1e-4)
        with pytest.raises(SourceUnavailableError, match="isochsum"):
            iso.unified["phase"]

    def test_selection_keys(self, set_2000):
        iso = _iso(set_2000, log_age=10.0, initial_z=0.019, overshoot=1.0)
        # the source's own Z is the composition coordinate; [Fe/H] stays
        # a derived parameter, never a selection key
        assert iso.selection["initial_z"] == pytest.approx(0.019)
        assert iso.selection["overshoot"] == 1.0
        assert "initial_feh" not in iso.selection
        assert iso.native.metadata["z_values"] == (0.004, 0.019)

    def test_parameters(self, set_2000):
        feh = set_2000.parameter("initial_feh")
        assert feh.relation == "log10(initial_z / Z_ref)"
        assert feh.relation_parameters == {"Z_ref": Z_REFERENCE_2000}
        # neither the paper nor the ReadMe states an [Fe/H] relation for
        # this release: the conversion is stellariso's own, anchored on
        # the ReadMe's solar composition
        assert feh.source.value == "derived_by_stellariso"
        assert "states an [Fe/H] relation" in feh.description
        assert set_2000.parameter("overshoot").values == (0.0, 1.0)
        assert set_2000.parameter("initial_helium").values == (0.24, 0.273)
        assert set_2000.parameter("initial_rotation").role.value == "not_applicable"
        eta = set_2000.parameter("eta_reimers")
        assert eta.role.value == "fixed"
        assert eta.value == 0.4
        assert eta.source.value == "scientific_publication"

    def test_feh_values_follow_the_declared_conversion(self, set_2000):
        feh = set_2000.parameter("initial_feh").values
        assert feh == pytest.approx(
            tuple(sorted(np.log10(z / Z_REFERENCE_2000) for z in (0.004, 0.019)))
        )


class TestPadova1994Unified:
    def test_initial_mass_is_flum_inversion(self, set_1994):
        iso = _iso(set_1994, log_age=9.0)
        assert np.allclose(
            iso.unified["initial_mass"],
            invert_flum(iso.native["FLUM"]),
        )

    def test_initial_mass_monotone_hard_invariant(self, set_1994):
        # the consumer chain finite-differences along initial_mass; every
        # block of the archive must satisfy it after inversion
        for iso in set_1994:
            mini = np.asarray(iso.unified["initial_mass"], dtype=float)
            assert np.all(np.diff(mini) >= -1e-12)

    def test_current_mass_wind_branch(self, set_1994):
        iso = _iso(set_1994, log_age=7.0)
        wind = np.asarray(iso.native["Mwind"]) > 0
        assert wind.any()
        expected = np.where(wind, iso.native["Mwind"], iso.native["M"])
        assert np.array_equal(iso.unified["current_mass"], expected)
        # and no wind rows exist in the old block
        old = _iso(set_1994, log_age=10.0)
        assert not (np.asarray(old.native["Mwind"]) > 0).any()

    def test_log_luminosity_zero_point(self, set_1994):
        iso = _iso(set_1994, log_age=9.0)
        expected = (MBOL_SUN_1994 - iso.native["Mbol"]) / 2.5
        assert np.allclose(iso.unified["log_luminosity"], expected)

    def test_logg_closure_formula(self, set_1994):
        iso = _iso(set_1994, log_age=9.0)
        u = iso.unified
        expected = (
            np.log10(u["current_mass"])
            + 4.0 * (u["log_effective_temperature"] - np.log10(5777.0))
            - u["log_luminosity"]
            + 4.438
        )
        assert np.allclose(u["log_surface_gravity"], expected)

    def test_phase_shape_rules_old_block(self, set_1994):
        iso = _iso(set_1994, log_age=10.0)
        u = iso.unified
        mini = np.asarray(u["initial_mass"], dtype=float)
        i_ms = int(np.searchsorted(mini, 0.8, side="right")) - 1
        assert u["phase"][i_ms] == "main_sequence"
        i_rgb = int(np.searchsorted(mini, 1.05, side="right")) - 1
        assert u["phase"][i_rgb] == "red_giant_branch"
        # the isochrone ends as a cooling white dwarf
        assert u["phase"][0] == "main_sequence"
        assert u["phase"][-1] == "white_dwarf"
        assert "post_agb" in set(u["phase"])
        # the subgiant branch is deliberately not separated (no source
        # anchor; the MIST phase-2 precedent merges it into the RGB)
        assert "subgiant" not in set(u["phase"])

    def test_wolf_rayet_rows_in_youngest_block(self, set_1994):
        iso = _iso(set_1994, log_age=6.7)
        with pytest.warns(PhaseMappingWarning, match="no end of the first ascent"):
            stages = iso.unified["phase"]
        wr = np.asarray(stages) == "wolf_rayet"
        assert wr.any()
        # stripped cores: massive and hotter than the turnoff
        mini = np.asarray(iso.unified["initial_mass"])
        log_teff = np.asarray(iso.unified["log_effective_temperature"])
        assert (mini[wr] > 10.0).all()
        assert (log_teff[wr] > log_teff[~wr].max() - 0.1).all()
        # and no block but the two youngest carries them (the log age 6.6
        # block has no RGB tip either and warns about it)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PhaseMappingWarning)
            for other in set_1994:
                if other.selection["log_age"] not in (6.7, 6.6):
                    assert "wolf_rayet" not in set(other.unified["phase"])

    def test_phase_young_block_has_no_remnant_stages(self, set_1994):
        iso = _iso(set_1994, log_age=7.0)
        stages = set(iso.unified["phase"])
        assert "post_agb" not in stages
        assert "white_dwarf" not in stages
        assert {"main_sequence", "red_giant_branch"} <= stages

    def test_field_origins(self, set_1994):
        iso = _iso(set_1994, log_age=9.0)
        assert iso.field_info("log_effective_temperature").origin is FieldOrigin.NATIVE
        assert iso.field_info("initial_mass").origin is FieldOrigin.DERIVED
        assert iso.field_info("current_mass").origin is FieldOrigin.DERIVED
        assert iso.field_info("log_luminosity").origin is FieldOrigin.DERIVED
        assert iso.field_info("log_surface_gravity").origin is FieldOrigin.DERIVED

    def test_parameters(self, set_1994):
        feh = set_1994.parameter("initial_feh")
        # the paper's definition runs on the hydrogen fraction (eq. 9):
        # X = 1 - Y - Z of the table's own composition, X_sun = 0.70
        assert feh.relation_parameters == {"X_ref": X_REFERENCE_1994, "Z_ref": Z_REFERENCE_1994}
        assert feh.depends_on == ("initial_z", "initial_helium")
        assert feh.source.value == "derived_from_official_relation"
        assert "eq. 9" in feh.description
        assert set_1994.parameter("initial_z").values == (0.02,)
        assert set_1994.parameter("initial_helium").values == (0.28,)
        assert set_1994.parameter("overshoot").role.value == "implicit"
        # the solar table: X = 0.70 = X_sun, so [Fe/H] is exactly 0
        assert set_1994.parameter("initial_feh").values[0] == pytest.approx(0.0, abs=1e-12)
        # the paper states 0.35 rising to 1 without a functional form: the
        # entry stays implicit (no single value) and carries the statement
        eta = set_1994.parameter("eta_reimers")
        assert eta.role.value == "implicit"
        assert eta.status == "reported_in_paper_mass_dependent"
        assert "eta = 0.35 for low-mass stars" in eta.description
        assert "no functional form" in eta.description
        assert "Bertelli et al. 1994" in eta.description

    @pytest.mark.parametrize(
        ("z", "y", "expected"),
        [
            # the paper's six (Z, Y) compositions; expected from eq. 9
            (0.0004, 0.23, -1.7401),
            (0.001, 0.23, -1.3419),
            (0.004, 0.24, -0.7324),
            (0.008, 0.25, -0.4232),
            (0.02, 0.28, 0.0),
            (0.05, 0.352, 0.4663),
        ],
    )
    def test_feh_follows_the_paper_definition(self, z, y, expected):
        assert feh_1994(z, y) == pytest.approx(expected, abs=5e-5)

    def test_feh_agrees_with_the_paper_linear_fit_below_z_0_01(self):
        # eq. 11 of the paper ([Fe/H] = 1.024 log Z + 1.739) is a fit to
        # eq. 9; the two agree to 0.016 dex over Z <= 0.008 and part by
        # 0.06 at Z = 0.05, where the paper notes the relation flattens
        for z, y in ((0.0004, 0.23), (0.001, 0.23), (0.004, 0.24), (0.008, 0.25)):
            assert abs(feh_1994(z, y) - (1.024 * np.log10(z) + 1.739)) < 0.016
        assert abs(feh_1994(0.05, 0.352) - (1.024 * np.log10(0.05) + 1.739)) > 0.05

    def test_feh_differs_from_the_fixed_x_conversion(self):
        # log10(Z/0.02) holds X at the solar value; the paper's X falls as
        # Z rises, so the two part by 0.04 dex at the lowest Z
        assert feh_1994(0.0004, 0.23) - np.log10(0.0004 / 0.02) == pytest.approx(-0.0412, abs=5e-4)
        assert feh_1994(0.05, 0.352) - np.log10(0.05 / 0.02) == pytest.approx(0.0684, abs=5e-4)


class TestProvenanceAndIdentity:
    def test_identity_labels(self, set_2000, set_1994):
        assert set_2000.identity.label == "padova/2000"
        assert set_1994.identity.label == "padova/1994"
        assert set_2000.identity.product == "theoretical_isochrones"

    def test_citations_attached(self, set_2000):
        citations = {r.citation for r in set_2000.provenance.scientific_references}
        assert any("Girardi" in c for c in citations)
        assert any("Bertelli" in c for c in citations)

    def test_within_isochrone_interpolation(self, set_1994):
        iso = _iso(set_1994, log_age=9.0)
        value, record = iso.at(1.0, fields="log_surface_gravity", record=True)
        assert 3.0 < value < 5.0
        assert record.coordinate == "initial_mass"
        assert record.node_indices[0][1] == record.node_indices[0][0] + 1

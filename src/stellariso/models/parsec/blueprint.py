"""The declared full-acquisition blueprint for PARSEC form products.

The blueprint is the fixed, complete design of the form-computed database:
which cells will exist when the build is finished, at which parameter
values, with every field of every submission pinned. Its coverage rule is
maximal: **every form field that changes the computed isochrone table —
any physical column, the TP-AGB extent, or even one phase label or the
column set itself — is a designed axis, carried at every value the form
offers, wherever the field is effective for that track set.** Fields are
classified by evidence, not assumption:

- applied-and-effective axes: track set, [M/H], initial rotation (v2.0),
  the Reimers eta (every set whose tables integrate RGB mass loss — all
  but v2.0, whose header carries no Reimers echo and whose tracks bring
  their own prescription), the circumstellar dust mixture (both the
  O-rich and the C-rich source; TP-AGB-bearing sets), the LPV period
  prescription (sets whose tables carry period columns; option 1 even
  changes the column set itself), and the COLIBRI TP-cycle resolution
  (``n_inTPC``: designed {5, 10, 20} — it changes the archived table
  itself through pulse-cycle phase sampling, with only ~10% of table
  points coinciding between n=10 and n=20, even though every physical
  quantity traces the same tracks; COLIBRI-bearing sets only);
- inert axes: fields whose effect stellariso can reproduce offline from
  archived columns (the IMF scales only ``int_IMF``; foreground
  extinction is a star-by-star magnitude shift) and output-shape
  switches (``output_kind`` etc.) stay at the canonical baseline
  (:data:`DEFAULT_FIELDS` of the request layer).

Design is separate from fetch order: the full design covers every
effective axis combination, while the current fetch stage commits to a
declared subset (:data:`FETCH_ETA_VALUES` on the eta axis, canonical
dust and LPV) — completing the rest later needs no redesign. The
machine-readable summary lives here; docs/parsec/blueprint.md carries
the full rationale, the per-set applicability evidence, and the fixed
values of every non-varied field. What the database actually holds is
measured against this module (tools/database/db_status.py).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import math

from stellariso.models.parsec.cmd_form import DEFAULT_FIELDS, CmdFieldSet

__all__ = [
    "CANONICAL_DUST_C",
    "CANONICAL_DUST_M",
    "CANONICAL_ETA",
    "CANONICAL_LPV",
    "CANONICAL_N_INTPC",
    "DUST_C_VALUES",
    "DUST_M_VALUES",
    "ETA_VALUES",
    "FETCH_ETA_VALUES",
    "LINEAR_AGE_GRID",
    "LOG_AGE_GRID",
    "LPV_VALUES",
    "MH_STEP",
    "N_INTPC_VALUES",
    "OMEGA_VALUES",
    "SPARSE_ANCHOR_MH",
    "TRACK_SETS",
    "Cell",
    "TrackSet",
    "all_cells",
    "canonical_fields",
    "cells",
    "expected_linear_ages",
    "expected_log_ages",
    "expected_payload",
    "fetch_cells",
    "mh_grid",
    "mh_label",
    "payload_diff",
    "z_to_mh",
]

#: Composition grid step (dex) and the initial-rotation grid (omega/omega_crit;
#: 0.1 steps over the form's 0-0.99 range, plus the near-critical 0.99 which
#: is not itself a 0.1-grid point).
MH_STEP = 0.1
OMEGA_VALUES: tuple[float, ...] = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.99)

#: The RGB Reimers mass-loss efficiency eta: designed 0.0 to 0.5 by 0.1
#: (six values; the upstream-stated well-tested regime is eta < 0.5, and
#: 0.5 itself is included as the declared boundary). The current fetch
#: stage commits to three of them; the rest are fetched later without
#: redesign.
ETA_VALUES: tuple[float, ...] = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)
FETCH_ETA_VALUES: tuple[float, ...] = (0.0, 0.2, 0.4)

#: Circumstellar dust mixtures, verbatim from the form: the O-rich source
#: (M stars) and the C-rich source (C stars) are independent axes of one
#: isochrone (an AGB passes through both regimes), so the design crosses
#: them — 5 x 4 combinations.
DUST_M_VALUES: tuple[str, ...] = ("nodustM", "sil", "AlOx", "dpmod60alox40", "dpmod")
DUST_C_VALUES: tuple[str, ...] = ("nodustC", "gra", "AMC", "AMCSIC15")

#: LPV period prescriptions (Trabucchi et al. 2017/2019/2021; see
#: docs/parsec/cmd-form.md). All four are designed: 2/3/4 change the
#: period/pmode content, and 1 changes the column set itself.
LPV_VALUES: tuple[str, ...] = ("1", "2", "3", "4")

#: COLIBRI TP-cycle resolution: steps per thermal-pulse cycle. The
#: designed set halves and doubles the form default — the resolutions
#: whose variant tables are archived — and is a designed axis because it
#: changes the archived table itself (different pulse-cycle phase
#: sampling; only ~10% of table points coincide between n=10 and n=20),
#: even though every physical quantity traces the same tracks. Applies
#: to the COLIBRI-bearing sets only: v2.0 and the no-TP-AGB sets have no
#: COLIBRI section (their headers carry no "Thermal pulse cycles"
#: included line).
N_INTPC_VALUES: tuple[int, ...] = (5, 10, 20)

#: The canonical value of each new axis — the request layer's own baseline,
#: i.e. the value every run-4 archive already carries. Canonical cells keep
#: their run-4 labels (no axis suffix); non-canonical values append
#: ``_e``/``_n``/``_dM``/``_dC``/``_lpv`` segments.
CANONICAL_ETA = float(DEFAULT_FIELDS["eta_reimers"])
CANONICAL_N_INTPC = int(DEFAULT_FIELDS["n_inTPC"])
CANONICAL_DUST_M = DEFAULT_FIELDS["dust_sourceM"]
CANONICAL_DUST_C = DEFAULT_FIELDS["dust_sourceC"]
CANONICAL_LPV = DEFAULT_FIELDS["kind_LPV"]

#: The two age grids every cell carries. Log: the form's own current range
#: and the fine spacing, uniform across sets. Linear: the young-age
#: refinement below 10^6.6 yr = 3.981 Myr, handed off at 4.0 Myr (values
#: in years; 40 designed ages 1e5, 2e5, ..., 4.0e6 — age exactly 0 is
#: rejected by the server, which re-serves the input form with no output
#: link and no error text; the 4.0 Myr endpoint is retained exactly;
#: both verified live 2026-10-17).
LOG_AGE_GRID: tuple[str, str, str] = ("6.6", "10.13", "0.02")
LINEAR_AGE_GRID: tuple[str, str, str] = ("1.0e5", "4.0e6", "1.0e5")

#: Secondary-tier initial slice: anchor compositions (metal-poor, solar,
#: metal-rich) that every secondary set carries from the start; the window
#: edges join them so the valid range is pinned at both ends from day one.
SPARSE_ANCHOR_MH: tuple[float, ...] = (-1.0, 0.0, 0.3)

#: Solar reference and PARSEC enrichment law of the form itself, used to
#: convert the Z windows the form states for some COLIBRI options into
#: [M/H] window edges (docs/parsec/cmd-form.md, "Metallicity convention").
_ZX_SUN = 0.0207
_ENRICHMENT = (0.2485, 1.78)


def canonical_fields() -> dict[str, str]:
    """The fixed, non-varied values every blueprint submission carries.

    This is the request layer's own verified baseline payload verbatim:
    the blueprint fixes rather than redefines it, so a blueprint payload
    and an archived run-4 payload merge over the same defaults.
    """
    return dict(DEFAULT_FIELDS)


def z_to_mh(z: float) -> float:
    """[M/H] of a metal mass fraction Z under the form's own conventions."""
    y0, dy = _ENRICHMENT
    y = y0 + dy * z
    x = 1.0 - y - z
    return math.log10(z / x) - math.log10(_ZX_SUN)


def _on_grid(value: float) -> bool:
    return abs(value / MH_STEP - round(value / MH_STEP)) < 1e-9


def mh_grid(low: float, high: float) -> tuple[float, ...]:
    """The composition grid of a window: 0.1 dex steps plus exact edges.

    Steps land on multiples of 0.1 dex; a window edge that is not such a
    multiple is appended at its exact (stated or Z-converted) value, so
    both boundaries of every valid window are always part of the grid.
    """
    kmin = math.ceil(low / MH_STEP - 1e-9)
    kmax = math.floor(high / MH_STEP + 1e-9)
    values = [round(k * MH_STEP, 10) for k in range(kmin, kmax + 1)]
    for edge in (low, high):
        if not any(abs(v - edge) < 1e-9 for v in values):
            values.append(round(edge, 4))
    return tuple(sorted(values))


def _format(value: float) -> str:
    """A magnitude as its shortest exact decimal (1.0, 0.34, -1.4921)."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    if text in ("", "0"):
        return "0.0"
    if "." not in text:
        text += ".0"
    return text


def mh_label(mh: float) -> str:
    """Directory label of a composition, run-4 compatible.

    Grid values render exactly as the existing product directories do
    (``mh_p0.0``, ``mh_m2.2``); boundary supplements keep their stated
    or converted precision (``mh_m2.19``, ``mh_m1.4921``).
    """
    return f"mh_{'m' if mh < 0 else 'p'}{_format(abs(mh))}"


def _mh_text(mh: float) -> str:
    """The [M/H] value as the form receives it (single-value job)."""
    return ("-" if mh < 0 else "") + _format(abs(mh))


@dataclass(frozen=True)
class TrackSet:
    """One (track_parsec, track_colibri) pair the form accepts.

    ``mh_low``/``mh_high`` are the effective [M/H] window: the form's own
    stated [M/H] range for the PARSEC set, narrowed by a COLIBRI option's
    Z range only when its enrichment-law conversion falls strictly inside
    that stated range (``mh_window`` records which).

    The three ``*_applies`` flags state, per axis, whether the field can
    change this set's computed table (evidence in docs/parsec/blueprint.md):
    v2.0 integrates no Reimers RGB mass loss (no header echo, form note),
    and the sets without a COLIBRI TP-AGB section emit a reduced 17-column
    layout with no period columns at all, where dust and LPV have nothing
    to act on (their header echo lines are boilerplate the server prints
    for every set).

    ``release`` is the release identity the database and model specs use:
    what the set's output header states after "PARSEC release" (the
    COLIBRI chains state their whole chain, v2.0 states ``v2.0``, the
    v1.1/v1.0 sets state it as "PARSEC isochrones, release v1.0"), read
    by the reader and recorded in every manifest — distinct from
    ``verify_header``, the substring a fetched table's header must echo,
    and from ``key``, the collection directory that addresses the set
    whatever the length of its release string.
    """

    key: str
    tier: str
    release: str
    track_parsec: str
    track_colibri: str
    photsys_version: str
    photsys_file: str
    mh_low: float
    mh_high: float
    mh_window: str
    verify_header: str | None
    label_prefix: str = ""
    rotates: bool = False
    eta_applies: bool = True
    nintpc_applies: bool = False
    dust_applies: bool = True
    lpv_applies: bool = True

    @property
    def mh_values(self) -> tuple[float, ...]:
        """The designed [M/H] extent of the set's full grid."""
        return mh_grid(self.mh_low, self.mh_high)

    @property
    def sparse_mh_values(self) -> tuple[float, ...]:
        """The secondary-tier initial slice of the same designed grid."""
        anchors = [v for v in SPARSE_ANCHOR_MH if self.mh_low - 1e-9 <= v <= self.mh_high + 1e-9]
        return tuple(sorted({*anchors, self.mh_low, self.mh_high}))

    @property
    def omega_values(self) -> tuple[float, ...]:
        """Designed rotation fractions (a single 0.0 when the set does not rotate)."""
        return OMEGA_VALUES if self.rotates else (0.0,)

    @property
    def eta_values(self) -> tuple[float, ...]:
        """Designed eta axis (collapsed to canonical where inert)."""
        return ETA_VALUES if self.eta_applies else (CANONICAL_ETA,)

    @property
    def fetch_eta_values(self) -> tuple[float, ...]:
        """The eta values the current fetch stage commits to."""
        return FETCH_ETA_VALUES if self.eta_applies else (CANONICAL_ETA,)

    @property
    def n_intpc_values(self) -> tuple[int, ...]:
        """Designed TP-cycle resolution (COLIBRI sets only)."""
        return N_INTPC_VALUES if self.nintpc_applies else (CANONICAL_N_INTPC,)

    @property
    def dust_m_values(self) -> tuple[str, ...]:
        """Designed circumstellar-dust M prescriptions (canonical when inert)."""
        return DUST_M_VALUES if self.dust_applies else (CANONICAL_DUST_M,)

    @property
    def dust_c_values(self) -> tuple[str, ...]:
        """Designed circumstellar-dust C prescriptions (canonical when inert)."""
        return DUST_C_VALUES if self.dust_applies else (CANONICAL_DUST_C,)

    @property
    def lpv_values(self) -> tuple[str, ...]:
        """Designed LPV prescriptions (canonical when inert)."""
        return LPV_VALUES if self.lpv_applies else (CANONICAL_LPV,)


_TRACK_FIELDS = {
    "v1.2S": "parsec_CAF09_v1.2S",
    "v2.0": "parsec_CAF09_v2.0",
    "v1.1": "parsec_CAF09_v1.1",
    "v1.0": "parsec_CAF09_v1.0",
}
_YBC = {
    "photsys_version": "YBCnewVega",
    "photsys_file": "YBC_tab_mag_odfnew/tab_mag_ubvrijhk.dat",
}
_OBC = {
    "photsys_version": "odfnew",
    "photsys_file": "tab_mag_odfnew/tab_mag_lsst.dat",
}

#: S35/S07 accept 0.0005 <= Z <= 0.03 (stated in Z only); converted through
#: the enrichment law these are the window edges used below.
_S35_LOW = round(z_to_mh(0.0005), 4)
_S35_HIGH = round(z_to_mh(0.03), 4)

#: The eight designed sets. Windows: stated-in-[M/H] ranges are the form's
#: own acceptance numbers (verified end to end by the run-4 fetch); the
#: NOV13 option's Z range (0.0001-0.06) converts to [-2.1917, +0.6953],
#: which does NOT narrow the stated v1.2S window — an upstream
#: inconsistency resolved in favor of the stated window that the server
#: demonstrably serves.
TRACK_SETS: dict[str, TrackSet] = {
    s.key: s
    for s in (
        TrackSet(
            key="v1.2S_COLIBRI_web",
            tier="primary",
            release="v1.2S +  COLIBRI S_37 + S_35 + PR16",
            track_parsec=_TRACK_FIELDS["v1.2S"],
            track_colibri="parsec_CAF09_v1.2S_S_LMC_08_web",
            photsys_version=_YBC["photsys_version"],
            photsys_file=_YBC["photsys_file"],
            mh_low=-2.2,
            mh_high=0.5,
            mh_window="stated for v1.2S: -2.2 to +0.5",
            verify_header="PARSEC release v1.2S +  COLIBRI S_37 + S_35 + PR16",
            nintpc_applies=True,
        ),
        TrackSet(
            key="v2.0",
            tier="primary",
            release="v2.0",
            track_parsec=_TRACK_FIELDS["v2.0"],
            track_colibri="no",
            photsys_version=_YBC["photsys_version"],
            photsys_file=_YBC["photsys_file"],
            mh_low=-2.19,
            mh_high=0.34,
            mh_window="stated for v2.0: -2.19 to +0.34",
            verify_header="PARSEC release v2.0",
            rotates=True,
            eta_applies=False,
        ),
        TrackSet(
            key="v1.2S_COLIBRI_S35",
            tier="secondary",
            release="v1.2S +  COLIBRI S_35",
            track_parsec=_TRACK_FIELDS["v1.2S"],
            track_colibri="parsec_CAF09_v1.2S_S35",
            photsys_version=_OBC["photsys_version"],
            photsys_file=_OBC["photsys_file"],
            mh_low=_S35_LOW,
            mh_high=_S35_HIGH,
            mh_window=(
                "COLIBRI S35 Z range 0.0005-0.03 converted via the "
                "enrichment law (narrower than the stated v1.2S window)"
            ),
            verify_header="PARSEC release v1.2S +  COLIBRI S_35",
            nintpc_applies=True,
        ),
        TrackSet(
            key="v1.2S_COLIBRI_S07",
            tier="secondary",
            release="v1.2S +  COLIBRI S_07",
            track_parsec=_TRACK_FIELDS["v1.2S"],
            track_colibri="parsec_CAF09_v1.2S_S07",
            photsys_version=_OBC["photsys_version"],
            photsys_file=_OBC["photsys_file"],
            mh_low=_S35_LOW,
            mh_high=_S35_HIGH,
            mh_window=(
                "COLIBRI S07 Z range 0.0005-0.03 converted via the "
                "enrichment law (narrower than the stated v1.2S window)"
            ),
            verify_header="PARSEC release v1.2S +  COLIBRI S_07",
            nintpc_applies=True,
        ),
        TrackSet(
            key="v1.2S_COLIBRI_PR16",
            tier="secondary",
            release="v1.2S + COLIBRI release PR16, as in Marigo et al. 2017",
            track_parsec=_TRACK_FIELDS["v1.2S"],
            track_colibri="parsec_CAF09_v1.2S_NOV13",
            photsys_version=_OBC["photsys_version"],
            photsys_file=_OBC["photsys_file"],
            mh_low=-2.2,
            mh_high=0.5,
            mh_window=(
                "stated for v1.2S: -2.2 to +0.5 (NOV13's Z range 0.0001-0.06 does not narrow it)"
            ),
            verify_header="PARSEC release v1.2S + COLIBRI release PR16",
            nintpc_applies=True,
        ),
        TrackSet(
            key="v1.2S_no_colibri",
            tier="secondary",
            release="v1.2S",
            track_parsec=_TRACK_FIELDS["v1.2S"],
            track_colibri="no",
            photsys_version=_OBC["photsys_version"],
            photsys_file=_OBC["photsys_file"],
            mh_low=-2.2,
            mh_high=0.5,
            mh_window="stated for v1.2S: -2.2 to +0.5 (no COLIBRI: no Z limit)",
            verify_header="PARSEC release v1.2S",
            dust_applies=False,
            lpv_applies=False,
        ),
        TrackSet(
            key="v1.1",
            tier="secondary",
            release="v1.1",
            track_parsec=_TRACK_FIELDS["v1.1"],
            track_colibri="no",
            photsys_version=_OBC["photsys_version"],
            photsys_file=_OBC["photsys_file"],
            mh_low=-2.2,
            mh_high=0.5,
            mh_window="stated for v1.1: -2.2 to +0.5",
            verify_header="PARSEC isochrones, release v1.1",
            label_prefix="v1.1_",
            dust_applies=False,
            lpv_applies=False,
        ),
        TrackSet(
            key="v1.0",
            tier="secondary",
            release="v1.0",
            track_parsec=_TRACK_FIELDS["v1.0"],
            track_colibri="no",
            photsys_version=_OBC["photsys_version"],
            photsys_file=_OBC["photsys_file"],
            mh_low=-1.5,
            mh_high=0.6,
            mh_window="stated for v1.0: -1.5 to +0.6",
            verify_header="PARSEC isochrones, release v1.0",
            label_prefix="v1.0_",
            dust_applies=False,
            lpv_applies=False,
        ),
    )
}


#: Age/metallicity range fields compare numerically (the CGI echoes
#: equivalent number spellings); every other field compares as sent.
_AGE_FIELDS = frozenset(
    (
        "isoc_isagelog",
        "isoc_agelow",
        "isoc_ageupp",
        "isoc_dage",
        "isoc_lagelow",
        "isoc_lageupp",
        "isoc_dlage",
        "isoc_ismetlog",
        "isoc_metlow",
        "isoc_metupp",
        "isoc_dmet",
    )
)


def expected_payload(cell: Cell, which: str) -> dict[str, str]:
    """The complete payload a cell's submission must carry.

    The cell's own overrides merged and validated over the canonical
    baseline — the exact dictionary an archived ``request_fields``
    record must reproduce for the submission to be the designed one.
    """
    fields = cell.log_fields() if which == "log" else cell.linear_fields()
    return CmdFieldSet.from_overrides(**fields).as_dict()


def _same_value(name: str, actual: str, expected: str) -> bool:
    if name in _AGE_FIELDS:
        try:
            return abs(float(actual) - float(expected)) < 1e-9
        except ValueError:
            return False
    return actual == expected


def payload_diff(actual: dict[str, str], expected: dict[str, str]) -> list[str]:
    """Field-level differences of a payload against the designed one."""
    diff: list[str] = []
    diff.extend(f"missing field {name}" for name in sorted(set(expected) - set(actual)))
    diff.extend(
        f"unexpected field {name}" for name in sorted(set(actual) - set(expected) - {"output_gzip"})
    )
    diff.extend(
        f"{name}: archived {actual[name]!r} != designed {expected[name]!r}"
        for name in sorted(set(actual) & set(expected))
        if not _same_value(name, actual[name], expected[name])
    )
    return diff


def expected_log_ages() -> int:
    """Isochrone count the log grid designs (6.6 to <=10.13 by 0.02)."""
    low, upp, step = (float(v) for v in LOG_AGE_GRID)
    return math.floor((upp - low) / step + 1e-9) + 1


def expected_linear_ages() -> int:
    """Isochrone count the linear grid designs (1e5 to 4.0e6 yr by 1e5)."""
    low, upp, step = (float(v) for v in LINEAR_AGE_GRID)
    return math.floor((upp - low) / step + 1e-9) + 1


@dataclass(frozen=True)
class Cell:
    """One blueprint cell: a directory the finished database will hold.

    A cell is one point of the designed space — (track set, [M/H],
    omega_i, Reimers eta, dust mixture, LPV prescription) — carrying BOTH
    age grids as separate archived submissions in the same directory: the
    log-age table as ``output.dat`` (the name the existing products
    already use) and the linear-age refinement as ``output_linear.dat``,
    each with its own acquisition record. Axes that are inert for the set
    sit at their canonical value and render no label suffix, so every
    run-4 product directory is already a canonical cell.
    """

    set: TrackSet
    mh: float
    omega: float
    eta: float = CANONICAL_ETA
    n_intpc: int = CANONICAL_N_INTPC
    dust_m: str = CANONICAL_DUST_M
    dust_c: str = CANONICAL_DUST_C
    lpv: str = CANONICAL_LPV

    def __post_init__(self) -> None:
        # An inert axis always sits at its canonical value, so every Cell
        # — enumerated or hand-built — is a point of its set's design.
        if not self.set.eta_applies and self.eta != CANONICAL_ETA:
            object.__setattr__(self, "eta", CANONICAL_ETA)
        if not self.set.nintpc_applies and self.n_intpc != CANONICAL_N_INTPC:
            object.__setattr__(self, "n_intpc", CANONICAL_N_INTPC)
        if not self.set.dust_applies:
            if self.dust_m != CANONICAL_DUST_M:
                object.__setattr__(self, "dust_m", CANONICAL_DUST_M)
            if self.dust_c != CANONICAL_DUST_C:
                object.__setattr__(self, "dust_c", CANONICAL_DUST_C)
        if not self.set.lpv_applies and self.lpv != CANONICAL_LPV:
            object.__setattr__(self, "lpv", CANONICAL_LPV)

    @property
    def label(self) -> str:
        """The cell's directory-safe label (axes off canonical get a suffix)."""
        base = mh_label(self.mh)
        suffix = "" if self.omega == 0.0 else f"_w{self.omega:.2f}"
        if self.eta != CANONICAL_ETA:
            suffix += f"_e{_format(self.eta)}"
        if self.n_intpc != CANONICAL_N_INTPC:
            suffix += f"_n{self.n_intpc}"
        if self.dust_m != CANONICAL_DUST_M:
            suffix += f"_dM{self.dust_m}"
        if self.dust_c != CANONICAL_DUST_C:
            suffix += f"_dC{self.dust_c}"
        if self.lpv != CANONICAL_LPV:
            suffix += f"_lpv{self.lpv}"
        return f"{self.set.label_prefix}{base}{suffix}"

    @property
    def relative_dir(self) -> str:
        """The cell's path under the database root."""
        return f"{self.set.key}/{self.label}"

    def _track_fields(self) -> dict[str, str]:
        return {
            "track_parsec": self.set.track_parsec,
            "track_colibri": self.set.track_colibri,
            "track_omegai": f"{self.omega:.2f}",
            "eta_reimers": _format(self.eta),
            "n_inTPC": str(self.n_intpc),
            "dust_sourceM": self.dust_m,
            "dust_sourceC": self.dust_c,
            "kind_LPV": self.lpv,
            "photsys_version": self.set.photsys_version,
            "photsys_file": self.set.photsys_file,
            "isoc_ismetlog": "1",
            "isoc_metlow": _mh_text(self.mh),
            "isoc_metupp": _mh_text(self.mh),
            "isoc_dmet": "0",
        }

    def log_fields(self) -> dict[str, str]:
        """Payload overrides of the log-age submission (output.dat)."""
        return {
            **self._track_fields(),
            "isoc_isagelog": "1",
            "isoc_lagelow": LOG_AGE_GRID[0],
            "isoc_lageupp": LOG_AGE_GRID[1],
            "isoc_dlage": LOG_AGE_GRID[2],
        }

    def linear_fields(self) -> dict[str, str]:
        """Payload overrides of the linear-age submission (output_linear.dat)."""
        return {
            **self._track_fields(),
            "isoc_isagelog": "0",
            "isoc_agelow": LINEAR_AGE_GRID[0],
            "isoc_ageupp": LINEAR_AGE_GRID[1],
            "isoc_dage": LINEAR_AGE_GRID[2],
        }


def cells(track_set: TrackSet | str, *, sparse: bool = False) -> tuple[Cell, ...]:
    """The designed cells of one set at full axis extent.

    Parameters
    ----------
    track_set : TrackSet or str
        The track set designed, by key or as a :class:`TrackSet`.
    sparse : bool, optional
        Select the secondary tier's initial [M/H] slice instead (every
        other axis still at full extent); only a secondary set has such
        a slice.
    """
    ts = TRACK_SETS[track_set] if isinstance(track_set, str) else track_set
    if sparse and ts.tier != "secondary":
        raise ValueError(
            f"set {ts.key!r} is {ts.tier!r}; sparse slices exist only for secondary sets"
        )
    mh_values = ts.sparse_mh_values if sparse else ts.mh_values
    return tuple(
        Cell(set=ts, mh=mh, omega=w, eta=e, n_intpc=n, dust_m=dm, dust_c=dc, lpv=lpv)
        for mh in mh_values
        for w in ts.omega_values
        for e in ts.eta_values
        for n in ts.n_intpc_values
        for dm in ts.dust_m_values
        for dc in ts.dust_c_values
        for lpv in ts.lpv_values
    )


def all_cells() -> Iterator[Cell]:
    """Every designed cell of the full blueprint, all sets, full extent."""
    for ts in TRACK_SETS.values():
        yield from cells(ts)


def fetch_cells(track_set: TrackSet | str, *, sparse: bool | None = None) -> tuple[Cell, ...]:
    """The cells the current fetch stage commits to acquiring.

    A declared subset of the design, never a different design: the eta
    axis is fetched at :data:`FETCH_ETA_VALUES` (canonical where inert)
    and dust/LPV at their canonical values, over the tier's [M/H] extent
    — full for primary sets, the sparse slice for secondary ones. Every
    fetch-stage cell is a designed cell, so completing the remaining
    axis values later changes nothing about the layout.

    Parameters
    ----------
    track_set : TrackSet or str
        The track set fetched, by key or as a :class:`TrackSet`.
    sparse : bool or None, optional
        Fetch only the secondary tier's initial [M/H] slice; ``None``
        (the default) takes the slice for a secondary set and the full
        extent for a primary one, and ``False`` fetches a secondary
        set's full designed extent — its completion stage.
    """
    ts = TRACK_SETS[track_set] if isinstance(track_set, str) else track_set
    if sparse is None:
        sparse = ts.tier == "secondary"
    if sparse and ts.tier != "secondary":
        raise ValueError(
            f"set {ts.key!r} is {ts.tier!r}; sparse slices exist only for secondary sets"
        )
    mh_values = ts.sparse_mh_values if sparse else ts.mh_values
    return tuple(
        Cell(set=ts, mh=mh, omega=w, eta=e)
        for mh in mh_values
        for w in ts.omega_values
        for e in ts.fetch_eta_values
    )

"""Designs, parts, verdicts, and the family adapter contract.

The database management machinery (scan, build, transfer, inventory) is
family-agnostic: it works in terms of *designs* — what a source declares
the finished database holds — and *parts* — the acquisition units a
product is made of. Each isochrone source implements one
:class:`FamilyAdapter` and thereby gains every capability; nothing else
in the library specializes on a family.

Two-state model. A product is ``complete`` exactly when every designed
part is ``ok``; any missing or nonconforming part makes it
``incomplete``. Which part is missing, and why a part is off-design,
live in per-part verdicts with reasons — never in product-level status
names. A product holding any nonconforming part is never auto-completed
by the builder or the merger (a checksum proves integrity, not design
membership), and re-fetching such data stays a human decision reported
separately from automatically planned missing-part jobs.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import requests

from stellariso.database.signature_cache import SignatureCache
from stellariso.exceptions import UnsupportedModelError
from stellariso.progress import say_err
from stellariso.registry import references

__all__ = [
    "DirectoryMatch",
    "FamilyAdapter",
    "PartDesign",
    "PartVerdict",
    "ProductDesign",
    "SelectionCriteria",
    "adapter_families",
    "adapter_for",
    "register_adapter",
    "unregister_adapter",
]


@dataclass(frozen=True)
class PartDesign:
    """One acquisition unit of a product, and its on-disk filename."""

    name: str  # "archive" | "log" | "linear" | ...
    filename: str  # the file inside the product directory


@dataclass(frozen=True)
class ProductDesign:
    """One product the finished database will hold.

    ``collection`` is the directory second level — the release for
    package families (MIST ``1.2``), the set key for form families
    (PARSEC ``v1.2S_COLIBRI_web``). ``release`` is the manifest
    identity release (for PARSEC, the release string the model specs
    use, distinct from the set key). ``facts`` carries whatever the
    family's adapter needs to classify and fetch (MIST: catalog url and
    size; PARSEC: the blueprint cell); the core never interprets it.
    """

    family: str
    collection: str
    release: str
    label: str
    kind: str
    parts: tuple[PartDesign, ...]
    facts: Mapping[str, Any]

    @property
    def key(self) -> str:
        """The collection/label pair that names the product."""
        return f"{self.collection}/{self.label}"

    @property
    def relative_dir(self) -> str:
        """The product's path under the database root."""
        return f"{self.family}/{self.collection}/{self.label}"

    def part_named(self, name: str) -> PartDesign:
        """The part declared under ``name`` (KeyError when absent)."""
        for part in self.parts:
            if part.name == name:
                return part
        raise KeyError(f"design {self.relative_dir} has no part {name!r}")


@dataclass(frozen=True)
class PartVerdict:
    """The two-state classification of one part.

    ``kind`` is ``ok``, ``missing``, or ``nonconforming``; ``reasons``
    block (they make the part nonconforming or explain a miss),
    ``warnings`` do not (an intact part with a caveat the design
    tolerates — the upstream-replaced-file posture).
    """

    kind: str
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @classmethod
    def ok(cls, *warnings: str) -> PartVerdict:
        """A verdict for a present, conforming part (warnings optional)."""
        return cls("ok", warnings=warnings)

    @classmethod
    def missing(cls, *reasons: str) -> PartVerdict:
        """A verdict for an absent part."""
        return cls("missing", reasons=reasons)

    @classmethod
    def nonconforming(cls, *reasons: str) -> PartVerdict:
        """A verdict for a present part that fails its conformance checks."""
        return cls("nonconforming", reasons=reasons)


@dataclass(frozen=True)
class DirectoryMatch:
    """What a product directory on disk maps to in the design.

    ``design`` set — the directory is this designed product's home.
    ``design`` None — the directory maps nowhere in the design
    (superseded); ``superseded_reason`` says why, family-specific.
    """

    design: ProductDesign | None = None
    superseded_reason: str | None = None

    @property
    def matched(self) -> bool:
        """Whether the directory resolved to one of the family's products."""
        return self.design is not None


@dataclass(frozen=True)
class SelectionCriteria:
    """Declarative product selection for export and merge.

    The generic fields match on design identity; ``states`` filters on
    the scan state (applied by the transfer layer, which holds the scan)
    with ``("complete",)`` the default — finished products — and
    ``("complete", "incomplete")`` the seeding posture for a second
    build machine. ``axes`` carries family-specific filters (for PARSEC:
    ``mh``, ``omega``, ``eta``, ``n_inTPC``, ``dust_m``, ``dust_c``,
    ``lpv``, ``tier``) which the family adapter interprets against its
    own facts. No filter set means no restriction — the whole database.
    """

    families: tuple[str, ...] | None = None
    collections: tuple[str, ...] | None = None
    labels: tuple[str, ...] | None = None
    products: tuple[str, ...] | None = None  # explicit family/collection/label
    states: tuple[str, ...] = ("complete",)
    target_only: bool = False
    axes: Mapping[str, Any] = field(default_factory=dict)

    def describe(self) -> str:
        """A short human summary of the match (or the mismatch reasons)."""
        if self.products:
            return f"products {list(self.products)}"
        parts = []
        if self.families:
            parts.append(f"families {list(self.families)}")
        if self.collections:
            parts.append(f"collections {list(self.collections)}")
        if self.labels:
            parts.append(f"labels {list(self.labels)}")
        if self.states != ("complete",):
            parts.append(f"states {list(self.states)}")
        if self.target_only:
            parts.append("target only")
        if self.axes:
            parts.append(f"axes {dict(self.axes)}")
        return "; ".join(parts) or "everything"


class FamilyAdapter:
    """The contract one isochrone source fulfills to gain the whole
    database management stack.

    Subclasses implement the abstract verbs (raising
    ``NotImplementedError`` here): enumerate the design, map a directory
    into it, judge one part, fetch one part, and declare themselves for
    the report. The defaults carry the family-agnostic behavior —
    ``committed`` equals ``designs`` unless the source fetches in stages.
    """

    family: str = ""
    #: package products are archives the builder extracts on fetch
    extracts: bool = False
    #: suffixes (of the plain, non-.gz name) that count as data files
    data_suffixes: tuple[str, ...] = (".iso", ".track", ".eep", ".dat")

    def designs(self) -> Iterable[ProductDesign]:
        """Every product the source declares for a finished database."""
        raise NotImplementedError

    def is_data_file(self, path: Path) -> bool:
        """Whether one file of a product directory counts as data.

        Used by the read side to tell a product holding data from an
        archives-only one (on-demand extraction). Families whose native
        files carry other names (extension-less tables) override this.
        """
        name = path.name.lower()
        name = name.removesuffix(".gz")
        return Path(name).suffix in self.data_suffixes or name.endswith(".iso.gz")

    def committed(self) -> Iterable[ProductDesign]:
        """The products the current fetch stage commits to acquiring."""
        return self.designs()

    def product_of_directory(self, root: Path, directory: Path) -> DirectoryMatch:
        """Map one on-disk product directory into the design."""
        raise NotImplementedError

    def classify_part(
        self,
        design: ProductDesign,
        part: PartDesign,
        directory: Path,
        manifest: dict,
        cache: SignatureCache | None = None,
    ) -> PartVerdict:
        """Judge one designed part of one on-disk product directory.

        Verification is unconditional: every recorded integrity quantity
        is checked on every classification.

        Parameters
        ----------
        design : ProductDesign
            The product's design the judged part belongs to.
        part : PartDesign
            The designed part judged.
        directory : pathlib.Path
            The product's directory on disk.
        manifest : dict
            The product's manifest, carrying the recorded integrity
            quantities.
        cache : SignatureCache or None, optional
            The database's quick-signature cache, serving the
            file-derived answers — hashes, content facts — without
            re-reading unchanged files; ``None`` (the default) computes
            everything directly (the force-full-check mode).
        """
        raise NotImplementedError

    def fetch_part(
        self,
        design: ProductDesign,
        part: PartDesign,
        directory: Path,
        *,
        session: requests.Session | None = None,
        client: Any = None,
        log: Callable[[str], None] | None = say_err,
    ) -> dict:
        """Acquire one part into its directory; return its parts entry
        (file / sha256 / size_bytes / retrieved_at / record / url).

        Parameters
        ----------
        design : ProductDesign
            The product's design the acquired part belongs to.
        part : PartDesign
            The designed part acquired.
        directory : pathlib.Path
            The product's directory, where the part's file lands.
        session : requests.Session or None, optional
            The HTTP session used as given; without one the family makes
            its own.
        client : Any, optional
            The family's reusable fetch handle (:meth:`fetch_client`) — a
            form family's form client, made from ``session`` when not
            given; unused by a package family.
        log : callable or None, optional
            Called with one line per report; ``None`` turns the reporting
            off.
        """
        raise NotImplementedError

    def default_session(self, database: Path) -> requests.Session | None:
        """The family's own session (CA bundle honored), or None for a
        plain one. Only used when the caller passes no session."""
        return

    def fetch_client(self, session: requests.Session | None = None) -> Any:
        """The reusable fetch handle passed as ``client=`` to every
        :meth:`fetch_part` of one build run (a form client, or None)."""
        return

    def manifest_fields(self, design: ProductDesign) -> dict:
        """The family's top-level MANIFEST fields (source_class, note,
        format, physics); parts, identity, and schema are the loop's."""
        family = design.family
        return {"references": [r.citation for r in references(family)]}

    def report_header(self, designs: list[ProductDesign]) -> list[str]:
        """The source's declaration lines for the status report."""
        return []

    def family_section(self, design: ProductDesign) -> dict | None:
        """The v2 manifest's family-specific section, if the family has one."""
        return None

    def fetch_cost(self, design: ProductDesign, part: PartDesign) -> dict:
        """What fetching one missing part costs: a download with a known
        size, or a form submission."""
        return {"kind": "submit"}

    def matches_criteria(self, design: ProductDesign, criteria: SelectionCriteria) -> bool:
        """The generic selector fields; families override to interpret
        their ``axes`` filters."""
        if criteria.families and design.family not in criteria.families:
            return False
        return not (
            (criteria.collections and design.collection not in criteria.collections)
            or (criteria.labels and design.label not in criteria.labels)
            or (criteria.products and design.relative_dir not in criteria.products)
        )


# -- the adapter registry -------------------------------------------------------


_ADAPTERS: dict[str, FamilyAdapter] = {}


def register_adapter(adapter: FamilyAdapter) -> None:
    """Register (or replace) one family's adapter."""
    if not adapter.family:
        raise ValueError("adapter must declare its family name")
    _ADAPTERS[adapter.family] = adapter


def unregister_adapter(family: str) -> None:
    """Remove one family's adapter (tests and third-party teardown)."""
    _ADAPTERS.pop(family, None)


def _ensure_builtin() -> None:
    if _ADAPTERS:
        return
    # Imported lazily: the adapter modules import design types from here,
    # so the dependency direction models -> database stays one-way.
    from stellariso.models.mist.design import MistAdapter  # noqa: PLC0415
    from stellariso.models.padova.design import PadovaAdapter  # noqa: PLC0415
    from stellariso.models.parsec.design import ParsecAdapter  # noqa: PLC0415

    register_adapter(MistAdapter())
    register_adapter(PadovaAdapter())
    register_adapter(ParsecAdapter())


def adapter_for(family: str) -> FamilyAdapter:
    """The family's registered adapter (UnsupportedModelError when none)."""
    _ensure_builtin()
    try:
        return _ADAPTERS[family]
    except KeyError:
        raise UnsupportedModelError(
            f"no family adapter registered for {family!r}; registered families: {sorted(_ADAPTERS)}"
        ) from None


def adapter_families() -> tuple[str, ...]:
    """Every family with a registered adapter."""
    _ensure_builtin()
    return tuple(_ADAPTERS)

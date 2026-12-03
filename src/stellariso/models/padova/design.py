"""The Padova family adapter: the VizieR archives seen through the
generic database machinery.

Every product is one static CDS/VizieR catalog directory, acquired as
its in-scope files (the release catalog lists each file's default URL,
size, and the sha256 verified at download time — upstream publishes no
checksums). Each file is tried on the native trees of the VizieR hosts
in the catalog's fixed order — the ADAC mirror (default), then the
canonical cdsarc host, China-VO, IUCAA, INASAN — and the URL that
served it is what the MANIFEST records; a host that failed earlier in
the process is tried last. Nothing assumes the hosts serve identical
bytes: a file that hashes differently from the catalog's verified value
warns (the MANIFEST's own sha256 is the integrity anchor).

Each ``.gz`` part is kept verbatim as the integrity anchor and
decompressed beside it at fetch time (``extracts`` stays False: there is
no archive container, and the total directory is a few MB — an
archives-only mode would save nothing). The decompressed twins carry the
canonical file names the 1994 reader requires.
"""

from __future__ import annotations

from collections.abc import Iterator
import gzip
from pathlib import Path
import re
import shutil
from typing import Any, Callable
import warnings

import requests

from stellariso.database.design import (
    DirectoryMatch,
    FamilyAdapter,
    PartDesign,
    PartVerdict,
    ProductDesign,
)
from stellariso.database.manifest import utc_now_iso
from stellariso.database.signature_cache import SignatureCache
from stellariso.exceptions import SourceUnavailableError
from stellariso.integrity import download_file, sha256_file
from stellariso.models import catalog as load_catalog
from stellariso.registry import references
from stellariso.warnings import (
    CatalogChecksumMismatchWarning,
    CatalogSizeMismatchWarning,
    SourceFallbackWarning,
)

__all__ = ["PadovaAdapter"]

_VIZIER_CATALOG: dict[str, str] = {
    "1994": "J/A+AS/106/275",
    "2000": "J/A+AS/141/371",
}

_TABLE_NAME = re.compile(r"table[1-6]$")

#: per-attempt cost of a dead host: the connect timeout bounds a hanging
#: proxy tunnel, the read timeout a proxy that accepts the request and never
#: answers for a dead plain-HTTP upstream; the files are a few MB, so a
#: host that sends nothing for a minute is stalled, not slow
_CONNECT_TIMEOUT = 30
_READ_TIMEOUT = 60


def _default_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = "stellariso (isochrone database builder)"
    return session


class PadovaAdapter(FamilyAdapter):
    """Legacy Padova: static VizieR archive products, fetched per file."""

    family = "padova"

    def __init__(self) -> None:
        """Start with no host remembered as failed."""
        #: native-tree bases that failed earlier in this process, with the
        #: reason; they keep their turn, but after the ones that have not
        self._failed_bases: dict[str, str] = {}

    # -- sources ----------------------------------------------------------

    def _bases(self) -> tuple[str, ...]:
        """The native-tree bases in try order: the catalog's default first,
        then its fallbacks; a base that failed earlier in this process last."""
        cat = self._catalog()
        order = [cat["mirror_base"], *cat["fallback_bases"]]
        fresh = [b for b in order if b not in self._failed_bases]
        stale = [b for b in order if b in self._failed_bases]
        return (*fresh, *stale)

    def _candidate_urls(self, url: str) -> list[tuple[str, str]]:
        """(base, url) pairs for one catalog file, in try order."""
        mirror = self._catalog()["mirror_base"]
        if not url.startswith(mirror):
            raise ValueError(f"catalog url {url!r} does not lie under the default base {mirror!r}")
        path = url[len(mirror) :]
        return [(base, f"{base}{path}") for base in self._bases()]

    # -- enumeration ------------------------------------------------------

    def _catalog(self) -> dict:
        return load_catalog("padova")

    def designs(self) -> Iterator[ProductDesign]:
        """Every archive file of both releases as one one-part product design."""
        for release_entry in self._catalog()["releases"]:
            for product in release_entry["products"]:
                files = {f["part"]: f for f in product["files"]}
                yield ProductDesign(
                    family="padova",
                    collection=release_entry["release"],
                    release=release_entry["release"],
                    label=product["label"],
                    kind=product["kind"],
                    parts=tuple(
                        PartDesign(name=f["part"], filename=f["filename"]) for f in product["files"]
                    ),
                    facts={
                        "files": files,
                        "format": product.get("format"),
                        "physics": product.get("physics"),
                        "total_bytes": sum(f.get("size_bytes") or 0 for f in product["files"]),
                    },
                )

    # -- directory mapping --------------------------------------------------

    def product_of_directory(self, root: Path, directory: Path) -> DirectoryMatch:
        """Match a directory against the per-release table layouts."""
        release = directory.parent.name
        label = directory.name
        for design in self.designs():
            if design.collection == release and design.label == label:
                return DirectoryMatch(design)
        if any(d.collection == release for d in self.designs()):
            return DirectoryMatch(
                None, f"label {label!r} is not a catalog product of release {release!r}"
            )
        return DirectoryMatch(None, f"release {release!r} is not in the catalog")

    # -- classification -----------------------------------------------------

    def classify_part(
        self,
        design: ProductDesign,
        part: PartDesign,
        directory: Path,
        manifest: dict,
        cache: SignatureCache | None = None,
    ) -> PartVerdict:
        """Per-release conformance: header echoes, row counts, characteristic points."""
        path = directory / part.filename
        if not path.exists():
            return PartVerdict.missing()
        facts = design.facts["files"][part.name]
        entry = (manifest.get("parts") or {}).get(part.name) or {}
        recorded = entry.get("sha256")
        if recorded is None:
            return self._conformity(path, facts, no_manifest_sha=True)
        actual = cache.sha256(path) if cache is not None else sha256_file(path)
        if actual != recorded:
            return PartVerdict.nonconforming(
                f"{part.filename}: sha256 mismatch — recorded {recorded}, file hashes {actual}"
            )
        return self._conformity(path, facts, actual=actual)

    def _conformity(
        self,
        path: Path,
        facts: dict,
        *,
        no_manifest_sha: bool = False,
        actual: str | None = None,
    ) -> PartVerdict:
        """Intact-part caveats: the catalog's verified values are
        tripwires for an upstream-replaced file (a warning, never a
        failure — the MANIFEST's own recorded sha is the anchor)."""
        notes = []
        if no_manifest_sha:
            notes.append(f"{path.name}: no sha256 recorded in its MANIFEST; integrity not verified")
        expected_sha = facts.get("sha256")
        if expected_sha is not None and actual is not None and actual != expected_sha:
            notes.append(
                f"{path.name}: hashes to {actual} but the release "
                f"catalog recorded {expected_sha} (verified at "
                "acquisition design time); the upstream file may "
                "have been replaced"
            )
        expected_size = facts.get("size_bytes")
        if expected_size is not None and path.stat().st_size != expected_size:
            notes.append(
                f"{path.name}: {path.stat().st_size:,} bytes on disk but "
                f"the release catalog recorded {expected_size:,} bytes"
            )
        return PartVerdict.ok(*notes)

    # -- fetching -----------------------------------------------------------

    def fetch_part(
        self,
        design: ProductDesign,
        part: PartDesign,
        directory: Path,
        *,
        session: requests.Session | None = None,
        client: Any = None,
        log: Callable[[str], None] = print,
    ) -> dict:
        """Download one archive file and record its checksum, size and the
        URL that served it.

        The hosts are tried in ``_bases`` order until one delivers the
        file; a host that fails is remembered for the rest of the process
        and tried last from then on. A file served by a host other than
        the default warns (``SourceFallbackWarning``) — the build does not
        assume the hosts serve identical bytes, so the catalog's verified
        sha256 stays a tripwire and the file's own sha256 the anchor.
        """
        if session is None:
            session = _default_session()
        facts = design.facts["files"][part.name]
        candidates = self._candidate_urls(facts["url"])
        failures: list[str] = []
        url = sha = size = None
        for base, candidate in candidates:
            try:
                sha, size = download_file(
                    candidate,
                    directory / part.filename,
                    session,
                    timeout=(_CONNECT_TIMEOUT, _READ_TIMEOUT),
                )
            except requests.RequestException as exc:
                self._failed_bases[base] = f"{type(exc).__name__}: {exc}"
                failures.append(f"{base}: {type(exc).__name__}")
                log(
                    f"{design.relative_dir}: {part.filename}: {base} failed ({type(exc).__name__}); trying the next source"
                )
                continue
            url = candidate
            break
        if url is None:
            raise SourceUnavailableError(
                f"{design.relative_dir}: {part.filename} could not be fetched from any "
                f"source: " + "; ".join(failures)
            )
        if url != candidates[0][1]:
            warnings.warn(
                f"{design.relative_dir}: {part.filename} was fetched from {url} after the "
                f"sources ahead of it in the catalog order failed ({'; '.join(failures)}); "
                "the URL actually used is recorded in the MANIFEST",
                SourceFallbackWarning,
                stacklevel=2,
            )
        expected_sha = facts.get("sha256")
        if expected_sha is not None and sha != expected_sha:
            warnings.warn(
                f"{design.relative_dir}: {part.filename} hashes to {sha} "
                f"but the release catalog recorded {expected_sha} "
                "(verified at acquisition design time); the upstream file "
                "may have been replaced",
                CatalogChecksumMismatchWarning,
                stacklevel=2,
            )
        expected_size = facts.get("size_bytes")
        if expected_size is not None and size != expected_size:
            warnings.warn(
                f"{design.relative_dir}: downloaded {size:,} bytes but the "
                f"release catalog recorded {expected_size:,} bytes; the "
                "upstream file may have been replaced",
                CatalogSizeMismatchWarning,
                stacklevel=2,
            )
        entry = {
            "file": part.filename,
            "sha256": sha,
            "size_bytes": size,
            "retrieved_at": utc_now_iso(),
            "url": url,
        }
        if expected_sha is not None:
            entry["catalog_sha256"] = expected_sha
        if part.filename.endswith(".gz"):
            plain = directory / part.filename[:-3]
            with gzip.open(directory / part.filename, "rb") as src, open(plain, "wb") as dst:
                shutil.copyfileobj(src, dst)
            entry["decompressed"] = plain.name
            entry["decompressed_sha256"] = sha256_file(plain)
        return entry

    # -- manifest and report ---------------------------------------------------

    def manifest_fields(self, design: ProductDesign) -> dict:
        """Citation list and the source note."""
        vizier = _VIZIER_CATALOG[design.release]
        return {
            "source_class": "scientific_archive",
            "note": (
                f"CDS/VizieR static catalog archive {vizier}, acquired "
                "file-by-file from the native trees of the VizieR hosts in a "
                "fixed order (the ADAC mirror by default, then the canonical "
                "cdsarc host, China-VO, IUCAA, INASAN); the URL recorded with "
                "each file is the one that served it; upstream publishes no "
                "checksums — sha256 computed at download; each .gz part is "
                "kept verbatim beside its decompressed twin"
            ),
            "format": design.facts.get("format"),
            "physics": design.facts.get("physics"),
            "references": [r.citation for r in references("padova")],
        }

    def family_section(self, design: ProductDesign) -> dict:
        """Per-release format notes and the source bases in try order."""
        cat = self._catalog()
        return {
            "vizier_catalog": _VIZIER_CATALOG[design.release],
            "channel": "vizier_native_tree",
            "default_base": cat["mirror_base"],
            "fallback_bases": list(cat["fallback_bases"]),
            "canonical_base": cat["canonical_base"],
        }

    def fetch_cost(self, design: ProductDesign, part: PartDesign) -> dict:
        """The declared download size of the part."""
        return {
            "kind": "download",
            "size_bytes": design.facts["files"][part.name].get("size_bytes"),
        }

    def is_data_file(self, path: Path) -> bool:
        """Which files of a product directory carry data (no archives here)."""
        name = path.name
        name = name.removesuffix(".gz")
        return bool(_TABLE_NAME.match(name)) or name in (
            "isochron.dat",
            "isochsum.dat",
        )

    def report_header(self, designs: list[ProductDesign]) -> list[str]:
        """Report header naming the mirror channel and both releases."""
        cat = self._catalog()
        mirror = cat["mirror_base"]
        bases = " -> ".join([mirror, *cat["fallback_bases"]])
        lines = [
            "Source: static CDS/VizieR catalog archives "
            "(J/A+AS/106/275 Bertelli et al. 1994; J/A+AS/141/371 "
            "Girardi et al. 2000); the original host pleiadi.pd.astro.it "
            "is effectively dead.",
            f"Sources, tried in order per file: {bases}. The URL that "
            "served each file is recorded in its MANIFEST; a file from a "
            "source other than the first warns. No upstream checksums; "
            "sha256 computed at download (the release catalog's values "
            "were verified identical from the ADAC tree on 2026-11-10 and "
            "2026-11-12 and from the China-VO tree on 2026-12-03).",
        ]
        total = 0
        for release_entry in cat["releases"]:
            for product in release_entry["products"]:
                n = len(product["files"])
                size = sum(f.get("size_bytes") or 0 for f in product["files"])
                total += size
                lines.append(
                    f"- release {release_entry['release']} "
                    f"{product['label']}: {n} files, {size:,} bytes "
                    "(ReadMe + the isochrone tables; tracks, surface "
                    "compositions, SSP colors, and postscript renderings "
                    "out of scope)"
                )
        lines.append(f"Total published size of the designed files: {total:,} bytes")
        return lines

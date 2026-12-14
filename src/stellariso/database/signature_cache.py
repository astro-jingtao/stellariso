"""The database's derived-facts cache, keyed by file quick signatures.

Part classification re-derives, on every scan and build, each present
part's integrity evidence: its sha256, and — where conformance is
content-based — the facts a full read of the file yields (the PARSEC
isochrone block counts come from a decompressed line scan of the table
itself). That work is pure: the same bytes always yield the same
answers. The cache maps each file's quick signature — the
``"{path}_{size}_{mtime_ns}"`` key of ``file_quick_signature``, built
from the path RELATIVE to the database root — to those answers, so a
file that has not changed since its last classification is classified
with one ``stat`` instead of a full read. The quick signature covers
the file's identity: any write changes ``mtime_ns`` (and, for a
content change, ``size``), so a served answer belongs to exactly the
bytes on disk now.

Storage is ``file_quick_signature``'s own :class:`SignatureStore` (the
``file_quick_signature`` package, a declared runtime dependency): it
owns the JSON persistence, the key grammar, and the
absolute-to-relative path keying. Each key's payload is this module's
own fact dictionary — ``{"sha256": ..., "blocks": ...}`` — whose
member names are the classification layer's fact names.

The cache is an accelerator, never an authority: the MANIFEST's recorded
sha256 stays what integrity is judged against and the family designs
stay what conformance is judged against. Deleting
``signature_cache.json`` is always safe — the next scan re-derives
everything and rebuilds it, and a bypassed scan (``cache=False`` on the
scan and build entry points, which classify with no cache at all)
never consults it: every check is a full read, the force-full-check
mode.

Keys are relative to the database root, so moving (or renaming, or
symlinking) the database within one machine keeps the cache valid,
and the POSIX separators make them OS-independent: a cache written
under one OS reads back under another. A key says nothing about the
bytes: a copy that keeps the modification times (``cp -a``, ``tar``,
``mv`` onto another filesystem) reproduces every key exactly, and a
cache copied along with it would vouch for files nobody has read on
the new machine. After such a move, delete ``signature_cache.json``
once, so the next scan reads every file and rebuilds the cache. A
rename within one filesystem copies nothing and needs no such step,
and an rsync transfer verifies each file's checksum as it goes.

Two modes serve the different callers: writable (the default) —
load, serve recorded answers, record computed ones, save when dirty;
the mode of scans and builds. ``writable=False`` — load, serve,
record in memory only, never write the file; the mode of dry-run
planning ("touch nothing") and of the transfer scans.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
import os
from pathlib import Path
from typing import Any

from file_quick_signature.remapper import AbsoluteToRelativeRemapper
from file_quick_signature.store import SignatureStore

from stellariso.integrity import sha256_file

__all__ = ["SIGNATURE_CACHE_NAME", "SignatureCache", "active_cache"]

SIGNATURE_CACHE_NAME = "signature_cache.json"


class _PosixRelativeRemapper:
    r"""The absolute-to-relative remapper answering POSIX separators.

    Cache keys are platform-independent relative paths (``"a/b/c"`` on
    every OS): a store file written under one OS must read back under
    another. ``AbsoluteToRelativeRemapper`` answers in its base's flavor
    — backslashes under the Windows flavor — so this wrapper normalizes
    the remapped form. The trade-off (a POSIX filename holding a literal
    ``\\`` folds to ``/``) is the price of the separator contract.
    """

    def __init__(self, base: str) -> None:
        self._inner = AbsoluteToRelativeRemapper(base)

    def remap(self, path: str) -> str:
        return self._inner.remap(path).replace("\\", "/")


class SignatureCache:
    """Derived per-file answers keyed by quick signature.

    The store file is ``<root>/signature_cache.json``, held by a
    ``file_quick_signature`` :class:`SignatureStore` whose keys are built
    from paths relative to ``root`` with POSIX separators (the root is
    canonicalized the same way ``file_quick_signature`` canonicalizes
    files, so every alias of the database produces the same keys).
    Each key's payload is the fact dictionary of the classification
    layer. A corrupt store file raises (a damaged accelerator is
    surfaced, never silently dropped).

    Parameters
    ----------
    root : str or pathlib.Path
        The database root: the store file lives there, and the keys are
        the paths relative to it.
    writable : bool, optional
        Load, serve recorded answers, record computed ones and save when
        dirty (the default); ``False`` serves and records in memory but
        never saves.
    """

    def __init__(self, root: str | Path, *, writable: bool = True) -> None:
        """One database's quick-signature cache (a derived accelerator)."""
        self._root = Path(root)
        self._remapper = _PosixRelativeRemapper(os.path.realpath(str(self._root)))
        self._store = SignatureStore(
            json_path=str(self._root / SIGNATURE_CACHE_NAME),
            file_remappers=self._remapper,
        ).load()
        self._writable = writable
        self._dirty = False

    def _record(self, key: str, name: str, value: Any) -> None:
        # Recorded in memory in every mode (a read-only scan still serves
        # its own computed answers afterwards); persisted only when
        # writable, at save_if_dirty.
        entry = self._store.data.get(key)
        if entry is None:
            entry = {}
            self._store.data[key] = entry
        entry[name] = value
        if self._writable:
            self._dirty = True

    def sha256(
        self,
        path: str | Path,
        *,
        on_bytes: Callable[[int], None] | None = None,
    ) -> str:
        """The file's sha256 — the recorded answer when the quick
        signature hits; a miss reads and hashes the file and records
        the answer."""
        key = self._store.signature(str(path))
        entry = self._store.data.get(key)
        if entry is not None and "sha256" in entry:
            return entry["sha256"]
        digest = sha256_file(path, on_bytes=on_bytes) if on_bytes is not None else sha256_file(path)
        self._record(key, "sha256", digest)
        return digest

    def fact(self, path: str | Path, name: str, compute: Callable[[], Any]) -> Any:
        """One derived content fact — served from the recorded answer
        when the quick signature hits, computed and recorded on a miss.

        A recorded ``None`` is an answer like any other (a fact that
        could not be derived is a fact); only an absent name is a miss.

        Parameters
        ----------
        path : str or pathlib.Path
            The file whose fact is served or computed.
        name : str
            The fact's name in the file's recorded entry.
        compute : callable
            Yields the fact when none is recorded.
        """
        key = self._store.signature(str(path))
        entry = self._store.data.get(key)
        if entry is not None and name in entry:
            return entry[name]
        value = compute()
        self._record(key, name, value)
        return value

    def peek(self, path: str | Path) -> str | None:
        """The recorded sha256 when the quick signature hits, or ``None``
        without reading the file.

        Parameters
        ----------
        path : str or pathlib.Path
            The file to look up in the cache.
        """
        key = self._store.signature(str(path))
        entry = self._store.data.get(key)
        if entry is not None and "sha256" in entry:
            return entry["sha256"]
        return None

    def forget(self, path: str | Path) -> int:
        """Remove every cached entry whose relative path matches ``path``.

        Parameters
        ----------
        path : str or pathlib.Path
            File path under the database root to invalidate.
        """
        rel = self._remapper.remap(os.path.realpath(str(path)))
        prefix = f"{rel}_"
        victims = [k for k in self._store.data if k.startswith(prefix)]
        for k in victims:
            del self._store.data[k]
        if victims and self._writable:
            self._dirty = True
        return len(victims)

    def forget_prefixes(self, prefixes: Iterable[str]) -> int:
        """Remove every cached entry under any of the relative directory
        prefixes (POSIX form, e.g. ``"mist/v1.2/feh_p0.00"``).

        Parameters
        ----------
        prefixes : iterable of str
            Relative directory prefixes under the database root.
        """
        normalized = tuple(p.strip("/").replace("\\", "/") + "/" for p in prefixes if p)
        if not normalized:
            return 0
        victims = [k for k in self._store.data if k.startswith(normalized)]
        for k in victims:
            del self._store.data[k]
        if victims and self._writable:
            self._dirty = True
        return len(victims)

    def remember(self, path: str | Path, digest: str) -> None:
        """Record a sha256 already computed elsewhere (the streaming
        hash of a fetch), so the file's first classification needs no
        read."""
        self._record(self._store.signature(str(path)), "sha256", digest)

    def save_if_dirty(self) -> None:
        """Persist recorded answers (atomically); a clean cache writes
        nothing, so a read-only scan never creates the file."""
        if self._writable and self._dirty:
            self._store.save()
            self._dirty = False


def active_cache(
    root: str | Path, cache: bool | SignatureCache, *, writable: bool = True
) -> tuple[SignatureCache | None, SignatureCache | None]:
    """The one way a caller obtains the cache it hashes with:
    ``(active, own)`` — the cache to hash with, and the one it is the
    caller's to save (``save_if_dirty``) when done.

    Parameters
    ----------
    root : str or pathlib.Path
        The database root whose own cache is loaded or created.
    cache : bool or SignatureCache
        ``True`` is the root's own cache, loaded or created with the
        given writability, and the caller's to save; ``False`` or ``None``
        is no cache: every file is read, the force-full-check mode; a
        :class:`SignatureCache` instance is used as given and is never
        the caller's to save — its writability is its owner's ruling.
    writable : bool, optional
        Whether a cache created here may save; a caller that must touch
        nothing (a dry run) asks for ``False``.
    """
    if cache is True:
        own = SignatureCache(root, writable=writable)
        return own, own
    if cache is False or cache is None:
        return None, None
    return cache, None

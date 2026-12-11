"""Integrity helpers: checksums for fetched and on-disk assets."""

from __future__ import annotations

from collections.abc import Callable
import hashlib
from pathlib import Path

import requests

from stellariso.exceptions import DataIntegrityError
from stellariso.progress import Progress

__all__ = ["TRANSFER_TIMEOUT", "download_file", "sha256_bytes", "sha256_file", "verify_checksum"]

_CHUNK = 1 << 20
#: seconds a transfer may wait for the next bytes of a file
TRANSFER_TIMEOUT = 1800


def _content_length(resp: object) -> int | None:
    headers = getattr(resp, "headers", None)
    if not headers:
        return None
    raw = headers.get("content-length") or headers.get("Content-Length")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def sha256_bytes(payload: bytes) -> str:
    """The sha256 hex digest of an in-memory payload."""
    return hashlib.sha256(payload).hexdigest()


def download_file(
    url: str,
    target: Path,
    session: requests.Session,
    timeout: float | tuple[float, float] = TRANSFER_TIMEOUT,
    *,
    log: Callable[[str], None] | None = None,
) -> tuple[str, int]:
    """Stream one remote file to its target; return (sha256, size_bytes).

    The digest is computed over the bytes as they arrive, so callers
    record integrity without a second read. The file lands at its final
    name only after the transfer completes (``.part`` during).

    Parameters
    ----------
    url : str
        The remote file's URL.
    target : pathlib.Path
        The local path the file lands at.
    session : requests.Session
        The requests session the download goes through.
    timeout : float or tuple of float, optional
        requests' connect/read timeout; a pair separates the two (a
        caller that tries several hosts wants the connect side short).
    log : callable or None, optional
        When given, start, periodic byte progress, and completion lines
        are reported to it; ``None`` (the default) reports nothing.
    """
    digest = hashlib.sha256()
    tmp = target.with_suffix(target.suffix + ".part")
    with session.get(url, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        total_bytes = _content_length(resp)
        progress: Progress | None = None
        if log is not None:
            size_note = f" ({total_bytes:,} bytes)" if total_bytes is not None else ""
            log(f"downloading {target.name}{size_note} from {url}")
            progress = Progress(log, "downloaded", total_bytes=total_bytes)
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=_CHUNK):
                fh.write(chunk)
                digest.update(chunk)
                if progress is not None:
                    progress.advance(len(chunk))
    tmp.replace(target)
    size = target.stat().st_size
    if log is not None and progress is not None:
        log(f"downloaded {target.name} ({size:,} bytes) in {progress.seconds} s")
    return digest.hexdigest(), size


def sha256_file(
    path: str | Path,
    chunk_size: int = 1 << 20,
    *,
    on_bytes: Callable[[int], None] | None = None,
) -> str:
    """The sha256 hex digest of a file's current content."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(chunk_size):
            h.update(chunk)
            if on_bytes is not None:
                on_bytes(len(chunk))
    return h.hexdigest()


def verify_checksum(path: str | Path, expected: str | None) -> str:
    """Verify a file against an expected sha256 and return the file's
    actual checksum.

    A mismatch raises :class:`DataIntegrityError`.

    Parameters
    ----------
    path : str or pathlib.Path
        The file hashed.
    expected : str or None
        The recorded hex sha256; when none is given, the actual checksum
        is returned unchanged and callers decide whether to warn —
        upstreams that publish no checksums are recorded, never silently
        trusted.
    """
    actual = sha256_file(path)
    if expected is not None and actual.lower() != expected.lower():
        raise DataIntegrityError(f"{path}: sha256 {actual} does not match expected {expected}")
    return actual

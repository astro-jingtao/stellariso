"""Tests for shared time-based progress reporting, hashing callbacks,
download progress, and archive extraction progress."""

from __future__ import annotations

from io import BytesIO, StringIO
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

from stellariso.database.core import _safe_extract
from stellariso.integrity import download_file, sha256_bytes, sha256_file
from stellariso.progress import (
    Progress,
    child_stdout,
    discard,
    is_off,
    reporter,
    say,
    say_err,
)


class _FakeStreamResponse:
    def __init__(self, chunks: list[bytes], headers: dict[str, str] | None = None) -> None:
        self._chunks = chunks
        if headers is not None:
            self.headers = headers

    def raise_for_status(self) -> None:
        pass

    def iter_content(self, chunk_size: int):
        yield from self._chunks

    def __enter__(self) -> _FakeStreamResponse:
        return self

    def __exit__(self, *exc) -> None:
        return False


class _FakeSession:
    def __init__(self, response: _FakeStreamResponse) -> None:
        self._response = response

    def get(self, url: str, stream: bool = True, timeout=None) -> _FakeStreamResponse:
        return self._response


class TestProgress:
    def test_item_loop_reports_by_time(self):
        now = [0.0]
        lines: list[str] = []
        progress = Progress(
            lines.append, "verified", "objects", total=10, total_bytes=100, clock=lambda: now[0]
        )
        progress.step(10)
        assert lines == []
        now[0] = 29.9
        progress.step(10)
        assert lines == []
        now[0] = 30.0
        progress.step(10)
        assert lines == ["verified 3 of 10 objects (30 of 100 bytes) in 30 s"]

    def test_mid_item_advance_emits_for_slow_file_and_finish_item_keeps_bytes_exact(self):
        now = [0.0]
        lines: list[str] = []
        progress = Progress(
            lines.append,
            "hashed",
            "files",
            total=2,
            total_bytes=1000,
            every=30.0,
            clock=lambda: now[0],
        )
        before = progress.size
        progress.advance(300)
        assert lines == []
        now[0] = 30.0
        progress.advance(300)
        assert lines == ["hashed 0 of 2 files (600 of 1,000 bytes) in 30 s"]
        now[0] = 40.0
        progress.advance(100)
        progress.finish_item(700, before)
        assert progress.count == 1
        assert progress.size == 700
        # cache-hit item: zero advance calls, finish_item adds the full size
        before = progress.size
        now[0] = 60.0
        progress.finish_item(300, before)
        assert progress.count == 2
        assert progress.size == 1000
        assert lines[-1] == "hashed 2 of 2 files (1,000 of 1,000 bytes) in 60 s"

    def test_zero_interval_reports_once_per_item_not_per_chunk(self):
        lines: list[str] = []
        progress = Progress(
            lines.append,
            "hashed",
            "files",
            total=2,
            total_bytes=200,
            every=0.0,
        )
        for _ in range(2):
            before = progress.size
            progress.advance(40)
            progress.advance(60)
            progress.finish_item(100, before)
        assert len(lines) == 2
        assert lines[0].startswith("hashed 1 of 2 files (100 of 200 bytes)")
        assert lines[1].startswith("hashed 2 of 2 files (200 of 200 bytes)")

    def test_bytes_only_stream_with_and_without_total(self):
        now = [0.0]
        known: list[str] = []
        p1 = Progress(
            known.append, "downloaded", total_bytes=1000, every=30.0, clock=lambda: now[0]
        )
        p1.advance(400)
        assert known == []
        now[0] = 30.0
        p1.advance(200)
        assert known == ["downloaded 600 of 1,000 bytes in 30 s"]

        now[0] = 0.0
        unknown: list[str] = []
        p2 = Progress(unknown.append, "downloaded", every=30.0, clock=lambda: now[0])
        now[0] = 30.0
        p2.advance(512)
        assert unknown == ["downloaded 512 bytes in 30 s"]


class TestOffSwitch:
    def test_none_selects_the_discard_and_nothing_else_is_off(self):
        lines: list[str] = []
        log = lines.append
        assert reporter(None) is discard
        assert reporter(log) is log
        assert is_off(None)
        assert is_off(discard)
        assert not is_off(log)
        assert not is_off(say)
        assert not is_off(say_err)

    def test_the_discard_counts_and_prints_nothing(self, monkeypatch, capsys):
        """With the reporting off a loop still counts — the phase lines read
        the tracker's totals — and prints nothing, at any interval."""
        monkeypatch.setattr("stellariso.progress.PROGRESS_EVERY", 0.0)
        progress = Progress(discard, "hashed", "files", total=2, total_bytes=200)
        progress.step(100)
        progress.step(100)
        assert (progress.count, progress.size) == (2, 200)
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", "")


class TestChildStdout:
    """A child process's own progress follows the reporting: nowhere when
    it is off, standard error beside ``say_err``, the inherited standard
    output for any other log."""

    def test_off_means_nowhere_and_any_other_log_inherits(self):
        assert child_stdout(None) == subprocess.DEVNULL
        assert child_stdout(discard) == subprocess.DEVNULL
        assert child_stdout(say) is None
        assert child_stdout(lambda _: None) is None

    def test_say_err_sends_the_child_to_standard_error(self, monkeypatch):
        stream = StringIO()
        stream.fileno = lambda: 5  # type: ignore[method-assign]
        monkeypatch.setattr(sys, "stderr", stream)
        assert child_stdout(say_err) == 5

    def test_a_standard_error_without_a_descriptor_gives_the_process_own(self, monkeypatch):
        monkeypatch.setattr(sys, "stderr", StringIO())  # fileno is not supported
        assert child_stdout(say_err) == 2


class TestSha256Callback:
    def test_on_bytes_reports_every_chunk(self, tmp_path: Path):
        data = b"abcdefghij" * 25
        path = tmp_path / "data.bin"
        path.write_bytes(data)
        chunks: list[int] = []
        digest = sha256_file(path, chunk_size=64, on_bytes=chunks.append)
        assert digest == sha256_bytes(data)
        assert sum(chunks) == len(data)
        assert len(chunks) == 4


class TestDownloadProgress:
    def test_logs_start_beats_and_end_with_content_length(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("stellariso.progress.PROGRESS_EVERY", 0.0)
        resp = _FakeStreamResponse([b"aaa", b"bbbb"], headers={"Content-Length": "7"})
        lines: list[str] = []
        sha, size = download_file(
            "https://example.org/file.txz",
            tmp_path / "file.txz",
            _FakeSession(resp),
            log=lines.append,
        )
        assert sha == sha256_bytes(b"aaabbbb")
        assert size == 7
        assert lines[0] == "downloading file.txz (7 bytes) from https://example.org/file.txz"
        assert lines[1].startswith("downloaded 3 of 7 bytes")
        assert lines[2].startswith("downloaded 7 of 7 bytes")
        assert lines[3].startswith("downloaded file.txz (7 bytes) in ")

    def test_handles_response_without_headers_attribute(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("stellariso.progress.PROGRESS_EVERY", 0.0)
        resp = _FakeStreamResponse([b"hello"], headers=None)
        lines: list[str] = []
        download_file(
            "https://example.org/file.dat",
            tmp_path / "file.dat",
            _FakeSession(resp),
            log=lines.append,
        )
        assert lines[0] == "downloading file.dat from https://example.org/file.dat"
        assert lines[1].startswith("downloaded 5 bytes in ")
        assert lines[2].startswith("downloaded file.dat (5 bytes) in ")


class TestExtractProgress:
    def test_tar_extract_logs_phases_and_entries(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("stellariso.progress.PROGRESS_EVERY", 0.0)
        archive = tmp_path / "bundle.txz"
        with tarfile.open(archive, "w:xz") as tf:
            for name, body in (("a.iso", b"12345"), ("b.iso", b"67890")):
                info = tarfile.TarInfo(name=name)
                info.size = len(body)
                tf.addfile(info, BytesIO(body))
        lines: list[str] = []
        out = tmp_path / "out"
        out.mkdir()
        _safe_extract(archive, out, log=lines.append)
        assert lines[0] == "extracting bundle.txz (2 entries, 10 bytes)"
        assert lines[1].startswith("extracted 1 of 2 entries (5 of 10 bytes)")
        assert lines[2].startswith("extracted 2 of 2 entries (10 of 10 bytes)")
        assert lines[3].startswith("extracted bundle.txz (2 entries) in ")

    def test_zip_extract_logs_phases_and_entries(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("stellariso.progress.PROGRESS_EVERY", 0.0)
        archive = tmp_path / "bundle.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("a.dat", b"123")
            zf.writestr("b.dat", b"4567")
        lines: list[str] = []
        out = tmp_path / "out"
        out.mkdir()
        _safe_extract(archive, out, log=lines.append)
        assert lines[0] == "extracting bundle.zip (2 entries, 7 bytes)"
        assert lines[1].startswith("extracted 1 of 2 entries (3 of 7 bytes)")
        assert lines[2].startswith("extracted 2 of 2 entries (7 of 7 bytes)")
        assert lines[3].startswith("extracted bundle.zip (2 entries) in ")

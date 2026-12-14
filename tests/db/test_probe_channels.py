"""Offline tests for tools/database/probe_channels.py."""

from __future__ import annotations

import requests
from tools.database.probe_channels import main, probe_url


class _FakeResponse:
    def __init__(self, status_code: int, body: bytes) -> None:
        self.status_code = status_code
        self._body = body

    def iter_content(self, chunk_size: int = 1024):
        yield self._body


class _FakeSession:
    def __init__(self, handler) -> None:
        self._handler = handler

    def get(self, url: str, **kwargs):
        return self._handler(url)


class TestProbeUrl:
    def test_ok_not_found_body_error_and_fail(self):
        ok_sess = _FakeSession(lambda u: _FakeResponse(200, b"hello world\n"))
        assert probe_url("lbl", "https://example.invalid", session=ok_sess).startswith("OK ")

        nf_sess = _FakeSession(lambda u: _FakeResponse(404, b"missing"))
        assert probe_url("lbl", "https://example.invalid", session=nf_sess).startswith("NOT-FOUND ")

        be_sess = _FakeSession(lambda u: _FakeResponse(200, b"Table or Catalog not found\n"))
        assert probe_url("lbl", "https://example.invalid", session=be_sess).startswith(
            "BODY-ERROR "
        )

        def _boom(u: str):
            raise requests.Timeout("timed out")

        fail_sess = _FakeSession(_boom)
        line = probe_url("lbl", "https://example.invalid", session=fail_sess)
        assert line.startswith("FAIL ")
        assert "timeout" in line

    def test_cli_family_filter(self, monkeypatch, capsys):
        monkeypatch.setattr(
            "tools.database.probe_channels.probe_url",
            lambda label, url, **kw: f"OK {label}",
        )
        assert main(["--family", "padova"]) == 0
        out = capsys.readouterr().out
        assert "OK padova-cds" in out
        assert "OK padova-adac" in out
        assert "mist-cfa" not in out

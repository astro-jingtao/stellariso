"""Probe the upstream channels from this machine (operational tooling).

Answers one question: which upstream channels can THIS machine reach,
with the same HTTP client the builder uses (``requests``, honoring the
environment's proxy settings)? Run it on any candidate download machine
before choosing where to fetch from.

Usage::

    python tools/database/probe_channels.py            # every URL below
    python tools/database/probe_channels.py --family padova

Interpretation: ``OK`` = the URL answered with an expected payload;
``NOT-FOUND`` = reachable but the path is absent on that host;
``BODY-ERROR`` = HTTP 200 with an error page; ``FAIL`` = no answer
(transport error / timeout).
"""

from __future__ import annotations

import argparse

import requests

TIMEOUT_S = 20

# (family, label, url, note)
CHANNELS: list[tuple[str, str, str, str]] = [
    (
        "control",
        "control-egress",
        "https://api.github.com",
        "any 2xx/3xx answer proves the machine has egress at all",
    ),
    (
        "mist",
        "mist-cfa",
        "https://waps.cfa.harvard.edu/MIST/",
        "MIST official host at CfA",
    ),
    (
        "padova",
        "padova-cds",
        "https://cdsarc.cds.unistra.fr/ftp/J/A+AS/141/371/ReadMe",
        "Padova Girardi+2000 on canonical CDS VizieR tree",
    ),
    (
        "padova",
        "padova-adac",
        "http://vizier.nao.ac.jp/ftp/cats/J/A+AS/141/371/ReadMe",
        "Padova Girardi+2000 on NAOJ ADAC VizieR peer mirror",
    ),
    (
        "parsec",
        "parsec-cmd",
        "https://stev.oapd.inaf.it/cgi-bin/cmd_3.9",
        "PARSEC CMD 3.9 web form at INAF Padova",
    ),
]


def probe_url(
    label: str,
    url: str,
    *,
    session: requests.Session | None = None,
    timeout: int = TIMEOUT_S,
) -> str:
    """Probe one URL and return a one-line status summary.

    Parameters
    ----------
    label : str
        Short identifier printed in the status line.
    url : str
        Target URL to request.
    session : requests.Session or None, optional
        HTTP session to use; a plain ``requests.get`` is used when omitted.
    timeout : int, optional
        Request timeout in seconds.
    """
    getter = session.get if session is not None else requests.get
    try:
        response = getter(url, timeout=timeout, stream=True)
    except requests.RequestException as exc:
        reason = type(exc).__name__
        if "timeout" in str(exc).lower() or "Timeout" in reason:
            reason = f"timeout ({timeout}s)"
        return f"FAIL     {label:<20} {reason}"
    size = 0
    chunks: list[bytes] = []
    for chunk in response.iter_content(chunk_size=1 << 16):
        size += len(chunk)
        chunks.append(chunk)
        if size > 4096:
            break
    body = b"".join(chunks).decode("utf-8", errors="replace")
    first = body.splitlines()[0][:60] if body else ""
    if response.status_code == 404:
        return f"NOT-FOUND {label:<20} reachable, path absent"
    if response.status_code >= 400:
        return f"FAIL     {label:<20} HTTP {response.status_code}"
    if "not found" in body[:2000].lower():
        telling = next(
            (line.strip()[:70] for line in body.splitlines() if "not found" in line.lower()),
            first,
        )
        return f"BODY-ERROR {label:<20} HTTP 200 but the body says: {telling!r}"
    return f"OK       {label:<20} HTTP {response.status_code}, ~{size} B: {first!r}"


def main(argv: list[str] | None = None) -> int:
    """CLI entry: probe selected channels and print results.

    Parameters
    ----------
    argv : (list of str) or None, optional
        Command-line arguments; ``sys.argv[1:]`` when omitted.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--family",
        choices=["control", "mist", "padova", "parsec"],
        default=None,
        help="probe only one family's channels",
    )
    args = parser.parse_args(argv)
    channels = [c for c in CHANNELS if args.family is None or c[0] == args.family]
    print(f"probing {len(channels)} channel(s), timeout {TIMEOUT_S}s each")
    print()
    for _, label, url, note in channels:
        print(f"# {note}")
        print(probe_url(label, url))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

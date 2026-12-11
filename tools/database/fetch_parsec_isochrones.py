"""Fetch PARSEC isochrones from the Padova CMD web form.

Submits the CMD 3.9 form (https://stev.oapd.inaf.it/cgi-bin/cmd) with the
complete field-set protocol (stellariso.models.parsec.cmd_form) and saves
the server-computed isochrone table together with a sidecar .record.json
stating the exact request payload, the CMD version, the job timestamps,
the output checksum, and the server's own header echo (the PARSEC + COLIBRI
release chain and the physics switches) — everything needed to reproduce
and cite the table.

Flags map one-to-one onto the form's own field names (the wire vocabulary);
values default to the verified browser baseline (PARSEC v1.2S +
COLIBRI S_LMC_08_web, UBVRIJHK YBC Vega magnitudes, isochrone tables):

    python tools/database/fetch_parsec_isochrones.py \
        --isoc_isagelog 1 --isoc_lagelow 9.0 --isoc_lageupp 10.0 --isoc_dlage 0.5 \
        --isoc_ismetlog 1 --isoc_metlow -1 --isoc_metupp 0 --isoc_dmet 1 \
        [--out my_isos.dat]

The job's narration goes to stderr; stdout carries what the run
produced — the row count and checksum, and the files written — each line
written out at once, so the two streams keep their order when they are
redirected into one. ``--quiet`` turns the narration off.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from stellariso.models.parsec.cmd_form import (
    DEFAULT_FIELDS,
    CmdFieldSet,
    CmdFormClient,
)
from stellariso.progress import say, say_err

#: fields a CLI flag may override (everything the form defines, plus the
#: optional gzip checkbox)
_FLAGGED = (*DEFAULT_FIELDS, "output_gzip")

#: what ``--help`` says for each flag: the baseline value it falls back to
_FLAG_HELP = {**DEFAULT_FIELDS, "output_gzip": "absent (pass 1 to gzip the output table)"}


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: submit the requested isochrone job and save its table."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for name in _FLAGGED:
        parser.add_argument(f"--{name}", default=None, help=_FLAG_HELP[name])
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output table path (default: cmd_<output_name>.dat); the record "
        "is written next to it as <out>.record.json",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="do not narrate the job; errors and what the run produced are still printed",
    )
    args = parser.parse_args(argv)

    overrides = {name: getattr(args, name) for name in _FLAGGED}
    overrides = {name: value for name, value in overrides.items() if value is not None}
    fields = CmdFieldSet.from_overrides(**overrides)

    client = CmdFormClient()
    if not args.quiet:
        say_err("submitting CMD form job...")
    job = client.submit(fields)
    if not args.quiet:
        say_err(f"job submitted {job.submitted_at}, completed {job.completed_at}")
        say_err(f"output: {job.output_url} (server keeps it {job.retention_note})")
    out = client.fetch_output(job)
    say(f"{out.n_data_rows} data rows, sha256 {out.sha256}")

    target = args.out or Path(out.filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(out.content)
    record_path = target.with_name(target.name + ".record.json")
    with open(record_path, "w", encoding="utf-8", newline="\n") as _f:
        _f.write(json.dumps(out.record(), indent=2) + "\n")
    say(f"wrote {target} and {record_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# CLAUDE.md — stellariso

Agent guide for this repository. Human-facing documentation lives in the
README and the `docs/` tree; consult them before editing:

@README.md

## Project facts

- Science library: unified, provenance-first access to tabulated theoretical
  isochrones (MIST first, PARSEC second, legacy Padova archives third).
  See `docs/architecture.md` for the
  two-layer (native/unified) data model.
- All git-tracked content (code, comments, docs, commit messages) is written
  in English.
- Tests: `pytest` from the repo root; network-dependent tests are marked
  `network` and excluded from the default run via `-m "not network"` in CI
  (run them explicitly when needed).
- Test fixtures under `tests/data/` are trimmed excerpts of real upstream
  files (or documented format-equivalent synthetic tables); each carries a
  `README.md` describing its derivation. Never hand-edit fixture data.

## Conventions

- Dependencies are chosen on merit, never minimized for their own
  sake: when a proven library serves the design — including a
  git-hosted one — depend on it instead of reimplementing it in-house.
  The current runtime set: numpy, astropy, scipy, requests, certifi,
  file_quick_signature (git-hosted).
- No silent fallbacks: errors surface (fail clearly), and any data
  transformation must be recorded in provenance objects.
- Upstream channels vs. mirrors: different publication sources (for
  example, an author's website vs. VizieR) use explicit channel
  selection and never silently fall back between sources; different
  mirror sites of the same publication source (for example, VizieR
  mirror hosts) use an ordered peer list — try hosts in order, demote
  failed hosts in-process, record the actual serving URL, and emit no
  fallback warning.
- No downstream-specific content in tracked files: stellariso does not
  target any specific downstream service. Even when development is
  driven by or synced with downstream tasks, downstream-specific
  content (capability mapping tables, workorder coordination,
  consumer-specific parity notes) must never appear in git-tracked
  files; keep it local in `CLAUDE.local.md` or `.claude/private/`.
  Design decisions (names, coordinates, defaults, API shape) follow the
  library's own consistency rules: for example, each family's
  composition selection coordinate is its native publication coordinate
  (MIST [Fe/H]; PARSEC and Padova Z), while derived conversions such as
  Padova [Fe/H] = log10(Z/Z_ref) are recorded parameters, never
  selection axes.
- Docstrings use numpydoc sections with typed parameter entries: `name : type`, and `name : type, optional` when the parameter has a default (its value is left to the signature). The type is the parameter's annotation in words — builtins and `callable` in lower case, a class by its name (`pathlib.Path`, `SignatureCache`), alternatives joined with `or`, a container spelled out (`list of str`, `mapping of str to Any`) and delimited so that `or` stays an alternative (`(list of str) or None`, `iterable of (str or pathlib.Path)`). A `Parameters` section names every parameter of the function; a class's section documents its constructor's parameters; `*args`/`**kwargs` entries carry no type. `tests/test_docstring_params.py` verifies every `Parameters` section against its annotations.
- Public API surface is re-exported from `stellariso/__init__.py`; keep the
  `__all__` list in sync.
- The package ships a Claude Agent Skill documenting its usage
  (`src/stellariso/skills/`, installed as package data and exposed by
  `stellariso.skill_directory()`; never deployed by the installation
  itself). When the public API changes, update the skill in the same
  change so the shipped documentation stays true.

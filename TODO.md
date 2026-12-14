# TODO

Design and feature work deliberately deferred.

## Package layout under the 7-module cap

- Top-level `src/stellariso/` currently holds 14 modules and
  `src/stellariso/database/` holds 9 modules (including `transfer.py` and
  `backup.py`). Extract cohesive subpackages (such as `database/transfer/`)
  so every package stays at or below 7 modules, update internal absolute
  imports, docs, and tests, and decide whether to trim the root
  `__init__.py` re-exports at the same time.

## Standalone `verify_database` and bounded `workers=`

- Add an explicit full-integrity pass (`verify_database`) that never
  fetches, re-verifies every recorded part against size and sha256, and
  backfills missing manifest evidence in place, plus bounded concurrency
  (`workers=`) for local hashing and static archive downloads (keeping
  polite throttling on PARSEC CMD form submissions).

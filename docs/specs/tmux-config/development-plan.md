# tmux configuration wizard — development plan

## Milestones

- **M1 — Measurement pass (done 2026-12-10).** Throwaway `-L` servers against tmux 3.6:
  config-file load order, `source-file` validation harness, colour syntax, settable QoL
  options, real defaults. Recorded in specifications.md "Things the binary taught us".
- **M2 — Package (done).** `configure/tmux/{__init__,model,detect,render,preview,validate,
  wizard}.py`, registered in `CONFIGURATORS`. `model.py` built from the measured option set;
  `render.py` round-trips (`parse(to_text(cfg)) == cfg`); `validate.py` uses the
  source-file harness with a unique socket per call.
- **M3 — Tests (done).** `tests/test_configure_tmux.py`: model invariants (palette syntax,
  starship value pinning, role/option sets), render round-trip and source-block splicing
  (idempotence, content after block preserved), detect precedence (XDG over home), live
  source-file checks against real tmux (skipped when tmux absent), wizard flow with scripted
  prompts (save, cancel, --output isolation, foreign-theme guard, backup, check-failure stop).
- **M4 — Sign-off (2026-12-20).** Sawyer confirmed interactive testing and approved submission.

## Testing strategy

- Unit tests never require tmux; the live checks skip when it is absent and clean up their
  sockets (verified: no leftovers after a full run).
- The round-trip test is the contract for FR-9: whatever the wizard writes, it can read back.
- The foreign-theme tests pin FR-10: no silent overwrite, timestamped backup, diff shown.

## What was run and what was not

**Run:** full `uv run pytest` suite (2585 passed) including the live source-file tests
against real tmux 3.6; `ruff check` clean.

**Interactive verification (2026-12-19).** Reproduced the first palette prompt
failure in a PTY. Padded choices are copies, so the shared picker now passes
the default value to Questionary. In a temporary home with both config files
present, cancellation left both files intact and saving twice kept a single
source block in the XDG config. The home config stayed unchanged.

**Not run:** `devstuff remove` cleanup of the block (remove is out of scope for this wizard — the block
comment says how to undo by hand).

## Risks

- A user whose `~/.tmux.conf` is a symlink or carries CRLF line endings: splicing is
  line-based and preserves everything outside markers, but CRLF is untested.
- tmux < 3.x option renames (e.g. `clock-mode-colour` spelling has varied across versions)
  would surface as validate failures at save time — advisory, never silently wrong.
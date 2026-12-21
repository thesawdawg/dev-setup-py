# Core and add-ons — development plan

Milestones in order; each leaves the tool working. Requirements (FR/NFR) live in
[`specifications.md`](specifications.md); choices and rejected alternatives in
[`stack-decisions.md`](stack-decisions.md).

## P1 — Feature flags and gated help (the clutter fix)

Small, user-visible, fully reversible. Nothing moves.

1. `settings.py`: extend to a `features:` mapping with schema validation and additive
   migration (FR-4); keep `terminal_input` handling byte-identical.
2. New `src/dev_setup/features.py` (or extend `settings.py`): the add-on registry —
   key, label, description, command module — and `enabled(key)` / `set_enabled(key, bool)`.
   Single source of truth for both `cli._register_commands` and `print_help()`.
3. `commands/features_cmd.py`: `devstuff features [list|on|off]` (FR-1).
4. Gate `agent`, `mcp`, `tui`, `skills`, `links` registration (FR-2) and add the named
   disabled-command error (FR-3, D-3).
5. `help_cmd.print_help()` renders core rows always, add-on rows only when enabled; a footer
   line points at `devstuff features`.
6. Tests: gating (help presence/absence), disabled-command error text, settings migration
   (old file + new key), and a regression test that `terminal_input` behaviour is unchanged.

**Done when:** `devstuff --help` on a fresh config shows ~14 commands; `devstuff features agent
on && devstuff agent` works with zero behaviour change; full pytest green; README updated.

**Status: implemented 2026-12-21** on `feat/core-addons` — `features.py` registry,
`settings.py` `features:` schema + migration, `features_cmd`, `cli.FeatureGroup` lookup
gating, gated `help_cmd` rows/examples, `doctor._CHECK_ADDONS`, `tests/test_features.py`
(13 tests), `tests/conftest.py` migrated-settings fixture, README "Core and add-ons".
Unit suite: 2620 passed. Note: FR-5's lazy-import discipline is deferred to P2 (command
modules still import eagerly at startup, as before the split).

**Risk:** low. The only shared surface is `cli._register_commands` and `help_cmd`.

## P2 — Structural separation (optional, only if P1 proves the boundary)

**Deferred 2026-12-21 (Q-1):** revisit after the split has lived in real use.

1. Move add-on modules under `src/dev_setup/addons/<name>/` with re-export shims for one
   release (D-2); update tests' import sites.
2. `doctor` add-on checks keyed on enabled state (FR-6): e.g. agent preflight, mcp token
   health — skipped, not failed, when disabled.
3. Decide Q-4 from evidence: if the namespace makes the boundary legible, keep it; if it is
   just churn, stop here.

**Done when:** `ls src/dev_setup` reads as core-only; disabled add-ons cost nothing at import
time (measured, not assumed).

## P3 — Plugin seam (future, need-driven)

Entry-point registration so an add-on *could* live in its own distribution, and configurators
could be contributed externally. No timeline: trigger is a real need (an add-on outgrows the
repo, or a third party contributes one). NFR-1 keeps P1/P2 dependency-free until then.

## P4 — Docs and surface polish

1. README: core/add-on split, `features` in the command table, fresh-install walkthrough.
2. `docs/ROADMAP.md`: mark the theme row; file the add-on split as done/pending per phase.
3. Re-check the "Follow-ups owed" table in `AGENTS.md` against the new structure.

## Testing strategy

- Unit: everything above (P1 step 6). Add-on suites run unchanged — NFR-2 means gating must
  not alter their results.
- Integration: the Docker canary gains a matrix leg running `devstuff features` with all
  add-ons off, then on, asserting help output differs exactly as specified.
- Manual (Sawyer): fresh-VM check that default help is the short list, and that his migrated
  settings keep agent/mcp/tui working (Q-3).

## Risks

| Risk | Mitigation |
|---|---|
| Gating hides a command something else imports (e.g. `tui` uses agent session code) | FR-5 discipline: gates apply at *command registration*, not at module level; audit imports in P1 step 4 |
| Settings schema grows ad hoc again | FR-3/NFR-3: one validated schema, one migration test |
| Two sources of truth for the command list (Click group vs `help_cmd` rows) | The features registry (P1 step 2) is the only list; help renders from it |
| Scope creep in the fix itself | P1 is bounded to settings + one command + gating; P2–P4 gated on evidence |

# Core and add-ons — specifications

`devstuff` has grown to ~34k lines of source across 20+ top-level commands. The core purpose —
*install, remove and track developer tools* — is buried under assistant, server, UI and browsing
features. This spec splits the surface into a small **core** and opt-in **add-ons**.

Status: **proposed** (no implementation yet). Numbers below are measured at tree `5f153ff`.

## Why

- `devstuff --help` shows 20 commands; a new user cannot tell which matter.
- `src/dev_setup/configure/` is 18.3k lines (53% of the package), `agent/` 3.7k, `mcp/` 1.5k,
  `commands/` 3.5k, `tui*` ~0.9k.
- Tests mirror the sprawl: ~12.7k lines across agent/mcp/tui/configure/skills/links/functions.
- Nothing is broken — this is a *presentation and boundary* problem, not a defect. The fix must
  not regress any current behaviour.

## Core surface (proposed)

Everything needed to install, remove, track and configure tools. Always available:

| Command | Why core |
|---|---|
| `list`, `install`, `remove`/`uninstall`, `update`, `outdated` | the tool lifecycle |
| `add`, `delete`, `catalog`, `docs` | user catalog management |
| `profile` (snapshot/diff/apply) | machine-state answer (ROADMAP theme) |
| `doctor` | health and repair of the install itself |
| `configure` / `config` | tool wizards; the CONFIGURATORS registry stays core |
| `run`, `functions` | shell functions from the bundled/user catalogs |
| `version`, `features` (new) | metadata |

## Add-on surface (proposed)

Each is a self-contained command group, disabled unless enabled:

| Add-on | Code | What it is |
|---|---|---|
| `agent` | `agent/` 3.7k + `agent_cmd` | local-model chat assistant |
| `mcp` | `mcp/` 1.5k + `mcp_cmd` | MCP (stdio + HTTP) / OpenAPI tool server |
| `tui` | `tui*.py` ~0.9k + `tui_cmd` | workspace / chat / browser UI |
| `skills` | `skills_cmd` 234 | append GitHub skills to agent configs |
| `links` | `links_cmd` + `links_catalog` | browse/search FMHY-style links |

`links` is the weakest candidate (it is mostly catalog browsing); flagged as an open question
(Q-2) rather than decided.

## Requirements

- **FR-1** `devstuff features` lists every add-on with key, enabled state, and one-line
  description. `devstuff features <key> on|off` toggles; state persists in
  `~/.config/devstuff/settings.yaml` under a `features:` mapping.
- **FR-2** A disabled add-on's command is absent from `--help` and the `print_help()` table.
- **FR-3** Invoking a disabled add-on's command exits with a usage error naming the enable
  command (`devstuff features agent on`), not "No such command".
- **FR-4** Defaults for a fresh install (no `settings.yaml`): add-ons **off**. Existing
  `settings.yaml` files gain `features:` with the shipped defaults; the migration is additive
  and never drops `terminal_input`.
- **FR-5** Enabling/disabling never installs or imports add-on code eagerly: `devstuff list`
  must not pay for `agent`/`mcp` imports (the existing lazy-import discipline extends to the
  command layer).
- **FR-6** `doctor` reports enabled add-ons' health (e.g. `agent` preflight) only when enabled;
  a broken add-on never fails core `doctor`.
- **FR-7** Every add-on keeps its full test suite; gating is covered by tests for FR-2/FR-3 and
  for settings migration (FR-4).
- **NFR-1** No new runtime dependencies. Add-ons stay in the same wheel for P1; a packaging
  split is a later, optional phase (see development-plan P3).
- **NFR-2** No behaviour change for an enabled add-on: same flags, same prompts, same output.
- **NFR-3** `settings.yaml` stays human-editable YAML with a documented schema.

## Non-goals

- **NG-1** Removing or rewriting any feature. This is a boundary change, not a purge.
- **NG-2** Moving `configure/` out of core. The 18k lines are the tool's biggest *feature*, not
  clutter; per-configurator plugin packaging is a possible future seam, not this spec's job.
- **NG-3** A general third-party plugin system (entry points, external distributions) —
  recorded as the P3 evolution path, decided later against real need.
- **NG-4** Changing the YAML tool catalog schema.

## Open questions

- **Q-1** Is the add-on list right (agent, mcp, tui, skills, links)? Anything that should be
  core-but-hidden, or an add-on that should stay core?
  — **Answered 2026-12-21 (Sawyer):** the list stands; scope is P1 + P4 now, P2 deferred
  until the boundary proves out in real use.
- **Q-2** `links` — add-on, or core (it is cheap and catalog-shaped)?
  — **Answered 2026-12-21 (Sawyer):** add-on. Consistency beats the borderline case.
- **Q-3** Should Sawyer's own existing setup default the five add-ons **on** (migration keeps
  current behaviour for him) while fresh installs get them off? Recommended: yes.
  — **Answered 2026-12-21 (Sawyer):** yes. Implemented as: first write to a `settings.yaml`
  that lacks `features:` persists all-on when the file existed, all-off when it did not.
- **Q-4** Do we want P2 (structural move of add-on modules under `dev_setup/addons/`) at all,
  or is P1 gating enough to call the clutter solved?
  — **Answered 2026-12-21 (Sawyer):** P1 gating first; P2 only if the boundary proves out.
  Related ruling: gating hides *commands*, not modules — `tui --chat` works with the `agent`
  command off (add-on modules stay importable libraries).

## Implementation notes (added 2026-12-21)

- **FR-5, as implemented:** gating happens at command *lookup* (`cli.FeatureGroup`), so
  toggles take effect in-process and disabled commands stay resolvable with a named error.
  Command modules are still imported eagerly at startup (the pre-split behaviour); on-demand
  imports arrive with P2's structural move, not before.
- **Test suite:** `tests/conftest.py` gains an autouse `migrated_settings` fixture (all
  add-ons on) because the suite predates the split; `test_features.py` covers both states.

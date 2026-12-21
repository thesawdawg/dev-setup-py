# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`devstuff` is a Python CLI (Click + Rich + questionary) that installs, removes, and tracks
developer tools on Linux. There is no per-tool Python code — every tool (built-in or
user-added) is a data record in a YAML catalog, executed by one generic engine
(`GenericTool` in `src/dev_setup/generic.py`). Adding a tool is a YAML edit, not a code change;
adding a new *install mechanism* (a "type") is a code change touched in ~5 places (see below).

## Commands

```bash
uv run devstuff <cmd>       # run from source (repo root)
./devstuff <cmd>            # bash wrapper — bootstraps .venv on first run, then execs Python
uv run pytest                # unit tests only (integration tests skipped by default, ~0.3s)
uv run pytest -m integration # real installs — requires sudo + network, run inside Docker (see below)
uv run pytest tests/test_catalog.py::test_user_catalog_overrides_bundled_tool_in_place  # single test
```

`pip` is not available in this dev environment — `uv pip install -e .` / `uv run` are the way in.
Interactive commands (`install`, `add`, `remove`, `delete`, `configure`) open questionary/click
prompts and hang in non-TTY shells; don't try to drive them from a piped/non-interactive shell.
To exercise one end-to-end anyway, fork a pty (`pty.fork()`) and write keystrokes to the fd —
that is how the starship wizard's full flow was verified.

### Integration tests (real installs, Docker-isolated)

Integration tests actually install each builtin tool and assert `is_installed()` afterward. Run
via the Makefile in `dev/`, which builds the wheel and a throwaway CI image so nothing touches
the host:

```bash
cd dev
make run-tests                  # all builtin tools
make run-tests TOOL=uv          # just one tool's install test
make run-tests PYTEST_ARGS="-x --tb=long"
```

`tests/integration/test_tools.py` auto-parametrizes over every `builtin` registry entry except
those listed in its `_SKIP` dict (currently `docker`, `ollama` — can't run inside a container).
The `.github/workflows/test-installs.yml` weekly canary runs the same suite per-tool as a matrix
in fresh containers and files/updates a GitHub issue on failure.

### Releases

Versioning is Commitizen-driven (`[tool.commitizen]` in `pyproject.toml`, conventional commits,
`version_provider = "pep621"`). `.github/workflows/bump.yml` bumps the version and changelog on
merge to master; `publish.yml` ships to PyPI. Don't hand-edit the version in `pyproject.toml`.

## Architecture

```
src/dev_setup/
├── __main__.py     # python -m dev_setup entry point
├── cli.py          # Click group + FeatureGroup (add-on gating at lookup), command registration
├── features.py     # Add-on registry (agent/mcp/tui/skills/links); state via settings.features
├── base.py         # Tool ABC (is_installed/install/remove), WhichTool, bashrc patch helpers
├── catalog.py       # YAML load/validate/merge/import/export — the schema is enforced here
├── registry.py      # Loads the effective catalog into a live in-memory Tool registry
├── generic.py       # GenericTool — the ONE engine that implements every install type
├── tools.yaml       # Bundled built-in catalog (core/tools/languages categories)
├── links.yaml       # Bundled link catalog (+ links_catalog.py / links_registry.py / links.schema.json)
├── ui.py            # Rich console + questionary wrappers (spinners, prompts, styled output)
├── theme.py         # Shared terminal styles; no forced backgrounds
├── runner.py        # Managed child supervision, terminal passthrough and action logs
├── verbose.py      # Process-wide -v/-vv level + the stderr logger built on it
├── managers.py      # Who manages a tool's installs (uv/nvm) — the notes `list` and the `install` picker show
├── updates.py      # Update probing + the five-state classifier, shared by `update` and `outdated`
├── profile.py      # Profile file format (strict load, deterministic dump) + the seven-state diff classifier — pure
├── snapshot.py     # Asks the machine: builds a Profile / the facts `profile.compare` needs
├── apply_plan.py   # `profile apply`'s planner: diff rows -> ordered steps + skips. Pure, no I/O
├── apply_exec.py   # `profile apply`'s step runner and serial executor (failure policy, Ctrl-C)
├── bundles.py      # `@name` profiles shipped in the package (bundles/*.yaml), looked up by name
├── configure/       # Per-tool setup wizards (see "Configurators" below)
└── commands/        # One Click command per file: list, install, remove, update, outdated, profile, add, delete, docs, catalog
```

**Catalog precedence** (`catalog.load_effective_catalog`): bundled `tools.yaml` loads first →
user YAML at `~/.config/devstuff/tools.yaml` overrides matching keys in place and appends
new ones. `registry.py` turns that merged dict into `GenericTool` instances; a tool is
`builtin` only if it came from bundled and has no user override.

**Execution model**: `GenericTool` is a dataclass; `install()`/`remove()`/`is_installed()`/
`update()` each look up `self.install_type` (`npm`, `pip`, `uvx`, `apt`, `git`, `script`,
`bash`) in a strategy-dispatch dict (`_INSTALLERS`/`_REMOVERS`/`_CHECKERS`/`_UPDATERS` in
`generic.py`) rather than an if/elif chain, and shell out via `subprocess`. `install()` raises
`RuntimeError`/`CalledProcessError` on failure — there's no result enum, command handlers just
catch and report. `bash`-type scripts are written to a temp file and run with `bash <file>` for
full parsing fidelity (not `bash -c "<string>"`). `devstuff update` reuses the same dispatch
pattern for upgrading an already-installed tool (latest or a pinned version); for `script`/
`bash` types "update" is a full reinstall, since there's no narrower mechanism, so the command
layer confirms before re-running it.

**uv is the backbone for Python-packaged tools** (spec in `docs/specs/uv-backbone/`). The
`uvx`/`pip` types accept three optional fields beyond `pip_name` — `uv_with`,
`uv_executables_from`, `uv_python` — assembled into argv by `_uv_install_flags` in `generic.py`
and rejected by `validate_catalog()` on every other type. Three things about them are
load-bearing:
- **`uv tool install` only exposes console scripts of the *requested* package.** The `ansible`
  distribution is a collections bundle declaring none of its own, so `pip_name: ansible` alone
  installs one unusable `ansible-community` binary and reports success. `uv_executables_from:
  [ansible-core]` is what produces the eleven real ones. Don't "simplify" it to
  `pip_name: ansible-core` — that silently drops the bundled collections.
- **`_update_uvx` never uses `uv tool upgrade`** — both paths are `uv tool install --force`
  (`<pkg>==<ver>` pinned, `<pkg>@latest` otherwise). `uv tool upgrade` can't take a requirement
  *and* is a no-op on an already-pinned tool, so the obvious pairing makes a pin a one-way door.
  `--force` writes a fresh receipt, so the `uv_*` flags are re-passed on every update; that is
  deliberate, since it also means a newly added `uv_with` applies on update, not just reinstall.
  Anything printed telling a user how to escape a pin must be measured — two plausible remedies
  ("re-run without `--version`", "run `devstuff install`") are both false, the second because
  `install_cmd` returns early on `is_installed()`.
- **The `python` entry provisions CPython through uv** (`uv python install --default`). Its
  `check_cmd` is the delicate part: every host has a `python3`, so the check requires the default
  shim to *resolve inside* `uv python dir`, uses `test -x` so a dangling shim from a removed
  interpreter reads as absent, and guards `test -n "$d"` because an empty `uv python dir` would
  collapse the `case` pattern to `/*` and match everything. Removal uninstalls only the version
  the default shim points at — `uv python uninstall --all` would also destroy managed interpreters
  that existing `uv tool` environments were built against.
- **`_remove_uvx` honours an explicit `remove_script`**, mirroring `_remove_apt`. Two entries can
  share one `pip_name` (`ansible-vault` shares `ansible`'s), and there `uv tool uninstall` would
  tear out the shared environment. Extras need no field: `pip_name` reaches `subprocess` as one
  argv element, never a shell, so `pip_name: "ansible-lint[lock]"` already works.

**Verbosity** (`verbose.py`, spec in `docs/specs/verbose-mode/`): one process-wide level —
`0` / `-v` / `-vv` — set by a Click callback and read by the subprocess helpers, never threaded
through call signatures. Three things about it are load-bearing:
- **Every line goes to stderr.** `devstuff run` for a `register: eval` function puts shell code
  on stdout for `eval "$(...)"`; a verbose line there is *code that gets executed*. The logger
  has no stdout path at all rather than a check at each call site.
- **`cli._add_verbose_option` applies `-v` to every command and subcommand**, walking the group
  tree, so `devstuff -v install x`, `devstuff install -v x` and `devstuff functions -v enable k`
  all work. Don't go back to decorating commands individually — the first draft did, and `list`
  was immediately missing it.
- **Use the two subprocess adapters in `generic.py`**: `_run` (state-changing — delegates
  supervision to `runner.py`, streams when verbose, raises `RuntimeError`) and `_probe`
  (bounded capture; callers interpret errors, logs at `-vv` only because probes fire once
  per tool on every `list`). Anything new that shells out belongs in
  one of them; a direct `subprocess.run` is a hole in the flag's coverage, which is exactly what
  the old boolean `-v` was — it never reached npm/uvx/git installs at all. `verbose.step` is the
  spinner-or-line swap, since a spinner repaints its line and can't share a terminal with
  streaming output. At `-vv` script bodies run under `bash -x`, *except* eval-mode function
  scripts — `set -x` there would persist in the caller's interactive shell.

**Update probing and `outdated`** (`updates.py`, spec in `docs/specs/outdated/`): `update`'s picker
and `devstuff outdated` share one collector and one classifier. Things that are load-bearing:
- **`available is False` must mean "the probe positively found nothing newer"** — never "the probe
  failed". Every failure path in an `_UPDATE_CHECKERS` function returns an *empty* status (plus a
  `note` saying why), which classifies as `unknown`. The uv checker once ignored its exit code:
  `uv tool list --outdated` exits 2 offline with empty stdout, which read as every tool being current.
  The unit tests had only faked a *successful* probe; it took running the real binary with the network
  blocked to find it. A new checker needs a test for its failure path, not just its happy one.
- **`unsupported` is decided from the install *type*** (`generic.supports_update_check`), not from an
  empty `UpdateStatus` — a `bash` tool and a failed `npm` probe return the same empty status and need
  different remedies. Neither may ever render as `current`; there is a test that breaks the renderer to
  prove the test can fail.
- **Shared probes use `_once`, not `functools.lru_cache`.** `lru_cache` memoises *results*; concurrent
  first callers on the 8-worker pool all miss and each run the subprocess (measured: 6 `uv tool list`
  calls where 2 suffice). `_once` holds a lock while computing. The memo is process-wide, so nothing may
  read it after an install/update and expect to see the change.
- **`note` is set only by a checker that actually knows why** — the command layer never invents one — and
  is free text, so the renderer escapes it (Rich reads `[docs]` as markup).
- **Exit status is "did the lookup run", not the answer** (the same rule as `run_cmd`), and `--json`
  writes only the array to stdout, even at `-vv`.

**Manager notes** (`managers.py`, spec in `docs/specs/managed-by/`): `list` and the `install` picker
annotate a tool with the catalog manager that owns its installs — derived from the install type
(`uvx`/`pip` → uv, `npm` → nvm) or explicit via `managed_by` (python, pi). Things that are load-bearing:
- **Two signals, both measured on the machine.** The *type signal* reuses `outdated`'s probes —
  `uv tool list` membership for uvx/pip, `npm ls -g` inside a sourced nvm for npm — so `list` and
  `outdated` never disagree. The *path signal* is for explicit `managed_by` on other types: resolve
  the tool's `version_cmd`/`check_cmd` binary and test `Path.is_relative_to` against the manager's
  own reported roots (`uv tool dir`, `uv python dir`, `$NVM_DIR`). Never `str.startswith` —
  `uv/python-other` shares a textual prefix with `uv/python` and is not inside it.
- **`outside` has no install remedy on purpose.** `install_cmd` returns early on `is_installed()`,
  so "run devstuff install" advice on an installed-outside-uv row would be false. `system-copy` can
  carry the remedy because the tool reads *not* installed — there, install actually runs.
- **`unknown` is not `managed`.** A probe that cannot answer (failed `uv tool list`, unparseable
  npm JSON, missing manager) renders "couldn't confirm", and a `managed_by` typo or absent key
  yields no note at all rather than a wrong one.

**Profiles** (`profile.py`, `snapshot.py`, `commands/profile_cmd.py`; spec in `docs/specs/profile/`):
`devstuff profile snapshot` / `diff` describe and compare a machine; `apply` (below) changes one. Things that are
load-bearing:
- **`profile.py` is pure and `snapshot.py` asks the machine.** `compare()` takes *facts* (`MachineTool`), not tool
  objects, so the whole decision table is testable without a registry — and is, exhaustively, one case per
  combination of its six inputs.
- **Loading refuses what YAML silently corrupts**: `version: 1.10` → float `1.1`, `0.40` → `0.4`, `1:30` → int 90
  (sexagesimal), a date → a date object, a duplicate key → the first dropped, a tool key `on`/`yes` → `True`. The
  original text is gone by the time Python sees it, so the loader rejects instead of coercing. `Entry` enforces the
  same rule at construction, so a version `snapshot` builds can always be read back. Emission is safe only because
  `yaml.safe_dump` quotes numeric-looking strings; don't hand-roll it.
- **Versions come from `GenericTool.installed_version()`** — per-type, local-only readers for the types that can be
  pinned (`npm`, `pip`/`uvx`, single-package `apt`). Never from `get_version()`, which is free text (`'bat 0.26.1
  (979ba22)'`), and never from `check_for_update()`, which also hits the network. A regex over `get_version()` was
  measured at 12 of 13 correct on today's catalog and rejected anyway: its failure is a *wrong pin written silently*.
- **`supports_pin()` is an explicit set tied to the updaters by a test** (`tests/test_pin_support.py`): a pin must
  actually reach a command, and a refusal must be a refusal *of the pin*, not some other failure that happens to
  raise. Add an updater and that test forces you to say whether it can pin.
- **Three states mean "could not compare" and are never `ok`**: `unverifiable`, `unpinnable`, `unknown-key`.
  `unpinnable` is decided *before* the version is looked at, so a `bash` tool whose text version equals the pin
  can't read as a match. Same rule as `outdated`'s `unknown`/`unsupported`; it is the point of both commands.
- **A profile names keys, never definitions or scripts** — otherwise applying one would be arbitrary code execution
  past the catalog's validation. A custom tool is reported as `unknown-key` and moved with `catalog export`/`import`.
- **Exit status: `2` is a bad profile, `1` is "differs"** (`--exit-code` only). Don't merge them: a CI gate has to
  tell a drifted machine from a typo. Output to stdout is the data and nothing else, at every `-v`.
- **Tests must be able to reach the guard they claim to test.** CliRunner's stdout is not a TTY, so a "no banner
  under `--json`" test passes whatever the code does unless `isatty()` is forced true (and a counter-test shows the
  banner *does* appear for a person). Likewise defensive `except` around a reader that never raises needs a fake
  reader that does.

**`profile apply` and bundles** (`apply_plan.py`, `apply_exec.py`, `bundles.py`; spec in `docs/specs/profile-apply/`):
- **The plan comes from `profile.compare`'s rows, never a second comparison.** Two definitions of "missing" would let
  `diff` say a machine matches while `apply` changes it. `build_plan` is pure — the one outside fact it needs, a tool's
  missing `requires` closure, is passed in as a function — so ordering and skip rules are tested without installing.
- **The verdict is a re-measurement, not the installers' return values.** After the run `apply` calls `compare` again and
  exits from that. `pip_name: ansible` "succeeds" and installs one unusable binary; an installer that returns proves
  nothing. Don't replace the final `compare` with "every step returned".
- **A pinned install is ONE `tool.update(version=pin)` call**, never `install()` then `update()`: measured to work on a
  tool that isn't installed, it never installs a "latest" nobody asked for, and the installers need no version
  parameter. `perform` refuses a pinned step with no version rather than run it as "latest".
- **`generic.forget_probes()` runs after every step, on every exit path.** `_once` memoises probes for the process, so
  `installed_version()` read `''` before an install, `''` *again after it succeeded*, and was right only once the memo
  was cleared — a correct pin would have read unverifiable. A new `_once` probe is registered automatically.
- **A failure doesn't stop the run; its dependents are skipped, never attempted.** Exit `0` means every profile entry
  matches after re-measuring; `1` anything else (declined and interrupted included); `2` a bad profile, or a run that
  needs confirming with no terminal and no `--yes`. `1` and `2` are not interchangeable for the same reason as `diff`'s.
- **`--json` output is one document and nothing else**, which needs more than a redirect: streamed installer output
  bypasses `sys.stdout`, so `_json_safe()` also sets verbosity to quiet and restores it. A `--json` test needs a chatty
  fake installer, or it passes whatever the code does.
- **`apply` never removes** (no `--prune`: a trimmed profile would delete the rest of the machine), runs serially
  (apt's lock, shared prefixes, a sudo prompt a worker can't answer) and doesn't prime sudo; the plan marks steps that
  may ask for a password. `apt` pins older than the candidate fail on version-locked dependencies even with
  `--allow-downgrades`, so they are attempted and reported, never forced. A uv tool installed into a bin directory not on
  `PATH` reads `missing` (`is_installed()` is `which`); the summary says so rather than `apply` second-guessing a check
  `diff` also uses.
- **`install_cmd` is deliberately untouched**: the shared part was one `try`/`except`, against a file with no tests to
  refactor against (SD-10). If the two ever need to share more, add `install`'s own tests first.
- **Bundles are plain profiles** in `src/dev_setup/bundles/*.yaml` (a new bundle is one file; hatch ships it, measured).
  `@name` is looked up by *listing the directory*, never by building a path from the argument, so `@../x` has nothing
  to traverse. They pin nothing (a shipped version is stale on release day), and two tests guard them in both
  directions: every key exists in the bundled catalog, and every file in the directory is a reachable bundle.
- **`tests/integration/test_profile_apply.py` is the only test where `apply` meets real installers** (`make run-apply-tests`
  in `dev/`, empty container, sudo + network). It skips on a machine that already has the tools: ordering and
  idempotence assertions mean nothing there.

**Plan preview, progress view and the guided `add` wizard** (`ui.py`, `commands/_plan.py`, the three lifecycle
commands; spec in `docs/specs/plan-and-progress/`). `install`/`remove`/`update` show the resolved plan, ask once, run
under a live checklist, and end a multi-package run in a summary. Things that are load-bearing:
- **Text from outside is never Rich markup.** An installer's error line is arbitrary: `[/usr/bin/x]` is a closing tag
  and raises `MarkupError` (a crash on the failure path of a multi-package run), and a lowercase `[lock]` is silently
  deleted — from a *plan*, whose whole point is to show the exact command. Tables take `Text` cells (`summary`,
  `batch_plan_panel`) and failure messages go through `rich.markup.escape`. About ten older call sites still
  interpolate `{exc}` into `ui.error`/`ui.dim`; escape at the call site when you touch one. A markup test needs a
  message that really contains a closing-tag-shaped string, or it passes whatever the code does.
- **Every install type needs a `_PLANNERS` entry** (`test_every_install_type_has_a_planner`): without one the plan is
  a generic note and the bar shows no phases.
- **Picker titles are plain strings.** A questionary token-list title is emitted verbatim and never gets
  `highlighted`, so the cursor vanishes. `_pad_choices` stretches the title to the row width and leaves the *value*
  alone, so `default=` (matched on value) still lands; `select(searchable=True)` turns `j`/`k` off.
- **Removal defaults to No, install and update to Yes.** `-y` skips devstuff's own plan confirmation; it never
  enables installer input or opts into optional post-install setup.
- **Driving these under a pty needs a terminal that answers `ESC[6n`** (cursor position) — `prompt_toolkit` waits for
  it, and a harness that doesn't looks like a hung product.

**Install reliability and terminal UX** ([spec](docs/specs/install-reliability-terminal-ux/specifications.md),
[decisions](docs/specs/install-reliability-terminal-ux/stack-decisions.md),
[validation plan](docs/specs/install-reliability-terminal-ux/development-plan.md)):
core implemented; lead integration, real sudo/Docker/systemd VM, transparent-terminal QA and TUI comparison pending.
- **Rendering is not supervision.** Live, verbose, plain and non-TTY/JSON share the managed lifecycle, including
  bounded post-exit drain even when a detached child holds the pipe. `_run` adapts output (including partial lines)
  and a drain/activity callback; UI code owns phase boundaries and refreshes elapsed/idle without waiting for
  output. No broad typed event enum. `DEVSTUFF_PLAIN=1` disables animation independently of `NO_COLOR`.
  Best-effort private action logs go under `${XDG_STATE_HOME:-$HOME/.local/state}/devstuff/runs/`; their output may
  still contain secrets. Machine stdout remains data-only; eval stdout remains shell code.
- **Managed children cannot prompt on the terminal.** Stdin is disconnected and the isolated child has no
  controlling tty (`/dev/null` alone does not block `/dev/tty`). Devstuff-owned managed sudo commands use `sudo -n`
  on the actual invocation; script bodies are not rewritten. No detached prevalidation or keepalive: `sudo -v`
  doesn't prove that a command is allowed and can reject an actual command permitted by scoped `NOPASSWD` sudoers.
  `devstuff config terminal-input on` opts in per user. An explicit `DEVSTUFF_TERMINAL_INPUT`
  overrides that setting (only `1` enables input). Passthrough requires real stdin and stderr
  terminals outside machine mode, disables animation and limits output capture.
- **Verify explicit `check_cmd` postconditions, not version strings.** A failing or unavailable postcondition is not
  success; this does not change general boolean installed discovery. Docker's CLI + Compose check is not proof
  of daemon health or current-session access. The 180s apt refresh timeout is fatal to the action because the
  privileged transaction may still be active. Only successful refreshes are cached, with post-mutation invalidation.
- **`devstuff tui` is an experimental workspace, still gated.** The browser renderer
  (`tui.browse`, exercised standalone via [`dev/tui_preview.py`](dev/tui_preview.py) under a
  PTY) backs `tui --browse` and `/browse`; plain `tui` is the model-free menu workspace and
  `tui --chat` the loopback-only scoped chat (see the agent section). No Textual comparison,
  promotion to an installer-facing role, or dependency change has happened.

**Two ways a tool gets defined**: built-in (an entry added directly to `src/dev_setup/tools.yaml`,
`builtin=True`) or custom (created via the `devstuff add` wizard, `devstuff catalog import`,
or hand-edited YAML, landing in the user catalog). Both use the identical schema — the only
difference is which file the key lives in and `category`.

## Core and add-ons (`devstuff features`)

The core is the tool lifecycle; `agent`, `mcp`, `tui`, `skills` and `links` are add-ons gated
behind `devstuff features <key> on|off` (spec: [`docs/specs/addons/`](docs/specs/addons/),
incl. rejected alternatives). What matters when working in this repo:

- **Gating happens at lookup, not registration.** `cli.FeatureGroup` overrides
  `list_commands`/`get_command` and consults `features.enabled()` per lookup, so a toggle
  takes effect on the next lookup in the same process. A disabled add-on's command is hidden
  from `--help` but still resolvable, failing with a message naming the enable command.
  Don't "fix" this by unregistering commands at import time.
- **Gating hides commands, not modules.** Add-on modules stay importable libraries; enabling
  `tui` is enough for `tui --chat` to use agent code (spec Q-4).
- **Settings migration:** an existing `settings.yaml` migrates add-ons ON on first write;
  a fresh install gets them OFF. `settings.py` owns the schema (`features:` mapping of
  booleans); `features.py` owns the registry. Don't grow a third source of truth.
- **Tests:** `tests/conftest.py` has an autouse `migrated_settings` fixture (all add-ons on)
  because the suite predates the split. Tests for fresh-install or toggle behaviour
  (`test_features.py`, `test_terminal_input.py`) re-point `settings.SETTINGS_PATH` and win.
  Subprocess tests (the mcp suite) seed a migrated `settings.yaml` under their fake `HOME`
  themselves — the in-process fixture doesn't reach a subprocess.
- **`doctor`** skips add-on catalog checks while their add-on is off (spec FR-6);
  `doctor._CHECK_ADDONS` is the map.

## Adding a new built-in tool

Add an entry to `src/dev_setup/tools.yaml` using an existing `type` (`npm`, `pip`, `uvx`, `apt`,
`git`, `script`, `bash`) — see README.md "Custom packages → YAML schema" for the full field list
and per-type examples. Then:
- Add the key to `.github/workflows/test-installs.yml`'s matrix (or to `_SKIP` in
  `tests/integration/test_tools.py` with a reason, if it can't run in CI).
  `test_ci_matrix_covers_every_builtin_tool` enforces this, in both directions — a stale matrix
  entry names a pytest node id that matches nothing, so the job exits 4 and the workflow files a
  GitHub issue every week. That went unnoticed for `eza`/`whichllm` from July until the test
  existed, which is why it is a test and not a line in this file.
- Add it to the relevant table in README.md ("Built-in packages"). Not enforced by a test —
  the tables are prose-formatted and grouped loosely, so check by hand.
- If it needs an executable that belongs to a *dependency* rather than the package itself, add
  it to `_EXTRA_EXECUTABLES` in `tests/integration/test_tools.py`; `is_installed()` alone would
  pass on a half-installed tool (see the `uvx` notes above).
- No Python code changes needed — `GenericTool` already knows how to run every existing type.

## Adding a new tool *type* (e.g. a `composer`/PHP-package type)

`php` itself (the PHP runtime) is already a built-in `bash`-type tool — what's *not* supported is
installing PHP packages via Composer as their own first-class type (analogous to how `npm` and
`uvx`/`pip` are first-class today). Adding a type like `composer` touches every layer:

1. **`catalog.py`** — add any new field names (e.g. `composer_name`) to `SUPPORTED_FIELDS`, and
   if the type implies an auto-`requires` (like `npm` → `["nvm"]`, `pip`/`uvx` → `["uv"]`), add
   that inference in both `validate_catalog()` and `GenericTool.__init__`/`to_dict()` (`generic.py`)
   — these two must stay in sync or `to_dict()`'s "don't persist auto-inferred requires" logic
   will drift from validation.
2. **`generic.py` `GenericTool`** — add the new field(s) to `__init__`, `from_dict`, `to_dict`;
   add a branch in `is_installed()`, `install()`, `remove()`, and (if version detection needs
   type-specific logic) `_type_cmd()`. Also add a `_PLANNERS` entry returning the action's
   preview items (`("cmd"|"script"|"note", label, detail)` tuples) — without one,
   `plan_items()` falls back to a generic note and the task-view progress bar shows no phases.
3. **`commands/add_cmd.py`** — add the type to the wizard's type list (`install_type = ui.select(...)`)
   and add the type-specific prompt branch (mirrors the existing `npm`/`apt`/`git` branches).
4. **README.md** — add the type to the type table and the YAML schema field table, plus a
   worked example under "Custom packages → Examples".
5. **Tests** — extend `tests/test_catalog.py` for schema validation of the new fields; if you add
   a built-in tool using the new type, it's auto-picked-up by
   `tests/integration/test_tools.py`'s parametrization (add to CI matrix / `_SKIP` as above).

## Functions/scripts (a separate subsystem from tools)

## Links (`devstuff links`) — a fourth, deliberately tiny catalog

`links.yaml` + `links_catalog.py` + `links_registry.py` + `commands/links_cmd.py` follow the
functions pattern (bundled → user override, validated at load) for bookmarks to other tools' sites.
`links list|search|open|path`, plus a type-to-filter picker on a bare `devstuff links` in a TTY.
`links.schema.json` is hand-maintained for editors and checked against `SUPPORTED_FIELDS` by a test.
- **`url` is restricted to `http(s)` in `validate_catalog`.** The URL goes to `webbrowser.open` from a
  user-editable file; `file:`/`javascript:`/custom handlers would let a catalog launch local programs.
- **`search` matches title and description only, not the key**, terms ANDed, title hits ranked first.
  It is a pure function in `links_registry` so it is tested without a terminal.
- **"No matches" exits 0; "could not open a browser" exits 1** — same found-nothing vs. could-not-act
  split as `run_cmd`. `open` always prints the URL first, since over SSH there is no browser to find.

`src/dev_setup/functions.yaml` + `functions_catalog.py` + `functions_registry.py` +
`function_runner.py` are a parallel, independent catalog/registry from tools — functions
aren't installed/removed, they're invoked (`devstuff run <key>`), so they get their own
schema instead of overloading `GenericTool`. Some duplication with `catalog.py`/`registry.py`
is deliberate (see "Key design decisions" below).

`src/dev_setup/functions.schema.json` is a hand-maintained JSON Schema documenting every
field for editor tooling (YAML language server autocomplete/validation) — it is **not**
loaded or enforced at runtime (no `jsonschema` dependency), so if you add/change a field or
a constraint in `functions_catalog.py`'s `validate_catalog()`, update the schema file too or
they'll silently drift apart.

**Why two function `type`s exist**: a `devstuff` command is its own child process, so
anything it does with `subprocess` (env vars, `cd`, aliases) is invisible to the shell that
invoked it the moment the process exits. `type: script` is for functions that don't need to
mutate the calling shell (runs as a subprocess, like a tool's `install_script`). `type:
shell-eval` is for functions that must (`ssh-agent`, `nvm use`-style tools) — it has two
`register` modes:
- `register: bashrc` (default) — `devstuff functions enable <key>` patches a real shell
  function into `~/.bashrc` via `base.patch_bashrc`; the user calls it directly by name in a
  new shell afterward. `devstuff run` refuses to run these directly (there's nothing it
  *can* do) and points at `functions enable` instead.
- `register: eval` — `devstuff run <key>` prints resolved shell code to stdout for
  `eval "$(devstuff run key args)"`. This path must never print anything else to stdout
  (no `ui.*` calls, no prompts) since it would corrupt what gets `eval`'d — missing required
  params are reported on stderr and exit non-zero instead of being prompted for.

**Named params, not positional**: catalog `params` entries become named shell vars in the
script body (`"$key_path"`, not `$1`). `function_runner.py` injects a prelude mapping real
argv positions to those names for `script`/bashrc-registered functions (`key_path="$1"`); for
`register: eval`, which has no argv channel of its own once `eval`'d, it instead bakes the
already-resolved values in as shell-quoted literals (`key_path='/path/with spaces'`).

**Gotcha if you touch `render_bashrc_function`**: it must strip blank lines from the function
body. `remove_bashrc_block` (shared with tool bashrc patches) treats the first blank line
after its marker as the end of the block, so a blank line inside the rendered function would
make `functions disable` orphan everything after it — closing brace included.

Functions have a `category` field (defaults to `custom`, freeform — not an enum) that
`functions list` groups/sorts by, mirroring tools. A `script`-type function that shells out to
another CLI should guard on `command -v <tool>` and point at `devstuff install <tool>` in the
error rather than let a raw "command not found" surface — see `validate-yaml`/`aws-saml-reauth`
in `functions.yaml`. If that CLI is only reachable via nvm (like `pi`), source
`"$HOME/.nvm/nvm.sh"` first (see `acc-check`) — `script`-type functions run via a non-login,
non-interactive `bash <tmpfile>`, so `~/.bashrc`/nvm's shell init never runs on their own. When
the CLI isn't a catalog tool at all, name the distro package instead (`whats-on-port` points at
`apt-get install iproute2`) — pointing at `devstuff install ss` would be a lie.

**`run_cmd` flattens every non-zero exit to 1**, so a `script` function cannot signal a *result*
through its exit code — only whether it ran. A "found nothing" answer should therefore exit 0 and
say so, or the user gets a red "command failed" banner under a correct result; keep non-zero for
"could not perform the lookup" (see `whats-on-port`'s comment on this).

The way this rule actually gets broken is not a stray `exit 1` — it is **a bare `[ -n "$x" ] &&
echo …` as the last statement of a branch**, which silently becomes the script's exit status when
the test is false. `which-ansible` shipped that bug in its first draft: "no global ansible found",
a correct answer, exited 1. Use a full `if`, and end such scripts with an explicit `exit 0`. It is
only catchable by *running* every branch, not by reading them.

Not yet built: an `add` wizard and `catalog import`/`export` for functions, analogous to the
ones tools already have.

## Configurators (`configure/`) — tool-specific wizards, deliberately *not* catalog-driven

`src/dev_setup/configure/` holds per-tool setup wizards (`devstuff configure <tool>`), registered
in a `CONFIGURATORS` dict keyed by catalog tool key. There are eleven:
`configure/starship/{model,render,preview,fonts,wizard}.py`,
`configure/commitizen/{model,render,detect,validate,wizard}.py`,
`configure/precommit/{model,render,detect,validate,wizard}.py` (the package can't be named
`pre-commit`, so the hyphenated catalog key maps to the `precommit` package in `CONFIGURATORS`),
`configure/docker/{model,render,detect,validate,wizard}.py`,
`configure/bat/{model,render,detect,preview,wizard}.py`,
`configure/ansible/{model,render,detect,validate,wizard}.py`,
`configure/lazygit/{model,render,detect,validate,wizard}.py`,
`configure/btop/{model,render,detect,validate,capability,wizard}.py`,
`configure/reptyr/wizard.py`,
`configure/syncthing/{model,api,detect,wizard}.py` (the only one that configures a *running
service* through its REST API rather than writing a file — `--output` is refused) and
`configure/tmux/{model,detect,render,preview,validate,wizard}.py` (the only one that writes a
*generated theme file* and keeps a marker'd `source-file` block in the user's own config rather
than owning the whole file — tmux loads both `~/.tmux.conf` and `$XDG_CONFIG_HOME/tmux/tmux.conf`
when both exist, home first and XDG last, so the block goes at the end of the XDG file).

**The pattern they all share, and the one thing that matters most when adding another:**
*measure the tool, don't recall it.* Every configurator's `model.py` was built by interrogating
the installed binary, and in every single case that turned up something a plausible-sounding
memory would have got wrong — see each one's "things learned" block below. If you are adding a
configurator and you have not run the tool, you are guessing.

**The second shared pattern: work out what the tool's own validator does *not* check.** All four
of the newer wizards found their reason to exist there. `dockerd --validate`, `pre-commit
validate-config`, `ansible-config validate` and lazygit's startup check each accept configs that
are silently broken, and each in a different way. Establishing that boundary — by writing a
deliberately broken config and seeing what happens — is the first thing to do, not the last.

**Why this one breaks the YAML-catalog rule.** Installation generalises into ~7 mechanisms, which
is what makes `GenericTool` possible. Configuration does not: starship's config is a TOML file of
format strings, palette tables and powerline transition glyphs; another tool's would be shell
exports or `git config` calls. Expressing this wizard in YAML would need conditional questions, an
ordered section model with colour roles, and a template language — a programming language spelled
in YAML. So configurators are Python, dispatched from a dict, the same shape as `_INSTALLERS` in
`generic.py`. Full reasoning in `docs/specs/starship-config/stack-decisions.md` (SD-1).

A configurator that finds a missing *prerequisite* should offer to install it through
`install_cmd.install_by_key(key)` rather than telling the user to run a second command — that is
what the starship wizard does for `nerd-font`.

**Adding a configurator** — a new module plus one dict entry. The module must expose
`run(*, target: Path | None = None)` (returns `None` if the user cancelled; writes nothing until
they confirm) and `config_path() -> Path`. Everything generic — the picker, install-state check,
`--list`/`--path`/`--output`, and the post-install offer in `install_cmd.py` — reads the registry,
so none of it needs touching. There is deliberately **no `configure:` field in `tools.yaml`**: user
catalogs are strictly validated, so a catalog naming a nonexistent configurator would add a
load-time failure mode for nothing.

**Within the starship configurator, `model.py` is the data and everything else reads it.**
`SECTIONS` (ordered — declaration order *is* prompt order), `PALETTES` and `PRESETS` drive both the
TOML emitter and the offline preview, which is what stops those two from drifting. Adding a section
or palette is one entry; no other file changes.

**Things learned from the real binary — don't "simplify" these away:**
- `symbol` is emitted for every section whose body contains `$symbol`, *including as an empty
  string*. Omit it and starship's built-in Nerd Font glyph leaks into the `plain` preset. The
  converse is unit-tested: a section carrying an icon its body can't render is a bug (that's why
  `directory`, which has no `symbol` key at all, has no icon).
- Not every module spells the colour key `style` — hence `Section.style_key` (`username` wants
  `style_user`). `battery` is deliberately absent: it accepts neither `style` nor `symbol` (both
  live in its `[[battery.display]]` array), so it would cost three quirk fields for one section.
- `kubernetes`, `time`, `azure`, `status` and `shlvl` ship *disabled*; listing them in `format`
  isn't enough, they need `disabled = false`. `os` and `git_metrics` are absent for the same
  reason `battery` is: `os` takes its symbol from an `[os.symbols]` distro table, `git_metrics`
  has `added_style`/`deleted_style` instead of `style`.
- Format strings are emitted as TOML **literal** strings (`'…'`) so starship's `$`, `[`, and `\[`
  grammar needs no escaping. The multi-line top-level `format` is the one basic string, and it
  contains no backslashes of its own beyond the line continuations.
- Powerline transitions are emitted per **run of consecutive sections sharing a palette role**, not
  per section — otherwise two adjacent language segments draw an arrow between two identical
  backgrounds. The three powerline presets differ *only* in the four glyphs in their `Powerline`
  record (`POWERLINES` in `model.py`); nothing in the emitter knows which variant it is drawing.
- Any literal text the emitter writes into a format string is escaped with `_escape_format()`.
  This is not theoretical: `success_symbol = '[$](bold fg:ok)'` made starship read `$` as the start
  of a variable name, so the `plain` preset shipped with *no prompt symbol at all* until it was
  caught by sweeping every combination and asserting empty stderr.
- A custom module (`custom.compose`) is a normal `Section`, but its dotted key has to be written
  `${custom.compose}` in `format` — hence `Section.ref`. It also runs a shell command on **every**
  prompt, so it carries a `when` guard, and anything needing the network is disqualified.
- Symbols for new sections come from `starship print-config --default` — the module's own shipped
  glyph — rather than being picked from a Nerd Font chart that can't be verified without the font.
- The sample project must never gain a `bun.lock`: starship's `nodejs` module lists it as a
  *negative* detector, so it silently switches the Node section off in previews.
- The live preview runs `starship prompt` with `STARSHIP_SHELL=nu`, not `bash`: for bash, starship
  wraps escapes in readline's `\[`/`\]` markers, which are invisible inside a `PS1` and print
  literally anywhere else. It also overrides `PWD` (starship prefers it over the real cwd) and
  makes a second `--right` call, since `right_format` is not part of the left prompt.
- Every preview failure path returns `None` and degrades to the offline renderer. A preview must
  never be able to end the wizard.
- The Nerd Font gate (`configure/starship/fonts.py`) is allowed to answer "don't know": without
  fontconfig there is nothing to enumerate, and `None` means *stay silent* rather than warn. It
  also refuses to install over SSH — the glyphs are drawn by the client's terminal — and always
  says that installing a font does not repoint the terminal at it. The install itself goes through
  the ordinary catalog path (`nerd-font` in `tools.yaml` → `install_cmd.install_by_key`), never a
  private download (SD-10).

**Within the commitizen configurator, the object being configured is a list of commit types, not
a settings sheet.** `TYPES` in `model.py` is ordered (declaration order *is* prompt order, changelog
order and regex-alternation order), and `render.py` derives all nine `cz_customize` settings from
it — so adding a type is one `ChangeType` record and it reaches `bump_pattern`, `bump_map`,
`schema_pattern`, `change_type_map`, `change_type_order`, `commit_parser` and `questions` with no
other edit. Full reasoning in `docs/specs/commitizen-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- `bump_map` is an **ordered** map and commitizen `break`s at the first key that `re.match`es, so
  the two breaking-change rules (`^.+!$`, `^BREAKING[\-\ ]CHANGE`) must be emitted first. Reorder
  them and `feat(api)!:` silently ships as a MINOR.
- What `bump_map`'s keys are matched against is **group 1 of `bump_pattern`** (`feat(api)!`), not
  the commit message. That is why `^.+!$` works at all, and why every selected type belongs in the
  pattern even when it has no map entry.
- `schema_pattern` must always accept the `bump:` prefix (`ALWAYS_ACCEPTED` in `model.py`):
  `cz bump` writes its own commit with that prefix, and `cz check --rev-range` over a release
  otherwise rejects commitizen's own commit. `cz_conventional_commits` accepts `bump` for exactly
  this reason without ever offering it in the picker.
- `commit_parser`'s trailing `|\w+!` alternative is load-bearing: it is what keeps `docs!: …` (a
  breaking change on a type with no changelog section) in the release notes at all. Verified — it
  lands in an unlabelled group rather than vanishing.
- The `BREAKING CHANGE` changelog heading only collects commits with a **footer**. A `feat!:` still
  bumps the major but is written up under Features, because that is the type it declared.
- Regexes are emitted as TOML **literal** strings (`'…'`) so no backslash needs doubling;
  `message_template` and `schema` are the exceptions (they carry real newlines, so they are basic
  strings). A user-supplied value containing a quote falls back to a basic string automatically.
- `config_path()` mirrors `commitizen.config.read_cfg`: search order *and* the rule that a file
  without a `commitizen` section doesn't count — otherwise every Python project on disk looks
  already-configured because it has a `pyproject.toml`.
- The `pyproject.toml` splice is line-based, so it verifies itself by parsing the result back and
  comparing the settings; a mismatch returns `None` and the caller writes `.cz.toml` instead. Don't
  replace that check with reasoning about which files it can handle.
- `validate.py` is the "measured, not assumed" half: it replays commits through the real
  `cz bump --dry-run` in a throwaway repo. It runs on an explicit menu action plus once at save
  time — not on every redraw (~3s, unlike starship's millisecond preview) — and a disagreement
  *warns*, it never vetoes a save. Keep that distinction in the comments.

**Within the pre-commit configurator, the object being configured is a curated catalog of hooks,
not arbitrary YAML.** `REPOS`/`HOOKS`/`PRESETS` in `model.py` are ordered and everything else reads
them — adding a hook is one `Hook` record and it reaches the picker, any preset naming it, the
language detector, the emitter and the preview with no other edit. Full reasoning in
`docs/specs/precommit-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **`default_install_hook_types` is derived from the selected hooks' stages, never asked.**
  `pre-commit install` installs *only* the `pre-commit` git hook unless given `--install-hook-types`,
  so a `commit-msg` hook (commitizen's) without this yields a config that validates, an install
  that reports success, and a hook that never fires. `install_hook_types()` feeds three places: the
  emitted key, the `pre-commit install --hook-type` flags, and a check in `verify()`. Verified end
  to end — with it, `git commit -m "oops no convention"` is rejected.
- **`pre-commit validate-config` does not check hook ids.** It reads the file's shape and never
  opens a repository, so a mistyped id passes and fails on the user's next commit. That is why
  `validate.resolve()` (`pre-commit install-hooks`, network, minutes) exists as a separate level
  from `verify()` (offline, milliseconds, runs before every save). Don't collapse them.
- **Quoting asks the YAML parser rather than a rules table** (`render._str`): a scalar is written
  bare only if `yaml.safe_load(value) == value`. This is what keeps shfmt's indent width `'2'` a
  string, which pre-commit's schema requires, and a rev like `1.0` from becoming a float.
- **`repos:` with nothing under it parses as null, not `[]`,** and pre-commit rejects it — the
  emitter special-cases `repos: []`. Found by the round-trip assertion, not by reasoning.
- **The emitter writes YAML by hand for the comments, and `render.matches()` parses it back and
  compares against `render.data()`.** Those two representations must stay in sync; the round-trip
  test over every preset is what enforces it. Don't swap in `yaml.safe_dump` (loses the comments)
  or ruamel (a new runtime dependency for one wizard).
- **`pre-commit autoupdate` can move a pin to a prerelease** (observed: isort `8.0.1` → `9.0.0b1`),
  so "refresh the revs" shows a diff and confirms rather than applying silently. The GitHub tags
  API is *not* version-ordered and disagreed with autoupdate in both directions — every rev in
  `REPOS` is what autoupdate itself resolved.
- **`ruff-check` carries `--exit-non-zero-on-fix` deliberately.** Without it the hook exits 0
  having rewritten files, and the fixes silently miss the commit that triggered them.
- **`Hook.needs` is load-bearing, not documentation.** It surfaces prerequisites on the review
  screen *and* derives the pre-commit.ci `skip` list — pre-commit.ci has no Docker daemon, so
  every `language: docker` hook must be skipped there or the whole CI run fails.
- **Language detection goes through `git ls-files`** so gitignored content can't decide the
  answer, and needs two files before a language counts — one stray `.sh` in a Python repo must not
  pull in two Docker-backed hooks.
- **The commitizen hook is only suggested when a commitizen config exists.** It runs `cz check`,
  which fails *every* commit without one.
- Conflicting hook pairs (`ruff-format` + `black`) are **warned about, not refused** — but no
  shipped preset may contain one, which is a test.

**Within the docker configurator, the object being configured is a daemon that has to be
restarted before anything takes effect.** Full reasoning in `docs/specs/docker-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **`dockerd --validate` accepts five configs that break every container.** Measured: an
  unloadable log driver, an unknown log option for the chosen driver, `compress: "true"` with
  `max-file: "1"`, an address pool `size` below its base prefix, and `hosts` alongside a systemd
  unit passing `-H`. The daemon starts healthy and every `docker run` then fails with an error
  that never mentions daemon.json. `validate.py` runs `--validate` *and* those checks; do not
  collapse it into "the tool already validates this".
- **Per-driver `log-opts` are measured, and two contradict the obvious guess.** `local` *does*
  take `tag`/`labels`/`env`; `journald` does *not* take `max-size`/`max-file`/`compress`. So
  `log_opts()` filters by driver rather than emitting whatever was set.
- **`none` is not in `docker info`'s `Plugins.Log`** — it is built into the daemon. The plugin
  list is "drivers that certainly exist", not "all valid drivers", hence `BUILTIN_DRIVERS`.
- **Only non-default values are written.** A config restating a default freezes it across
  daemon upgrades. This makes `Setting.default` and the `DockerConfig` field default a pair that
  must agree — which is a test, not a convention.
- **daemon.json has no comment syntax**, so it cannot carry a "generated by" marker (an unknown
  key is rejected — measured). The overwrite path shows a unified diff instead, which answers a
  better question anyway.
- **The restart is a separate confirmation and reads the daemon's *current* live-restore state**,
  not the new config's: turning live-restore on protects the *next* restart, not the one applying
  it.
- Writes go through `sudo install` staged via a temp file, never a redirect — a truncating
  redirect that fails leaves the daemon with half a config.

**Within the bat configurator, the preview is the deliverable** — it is the closest sibling to
starship's. Full reasoning in `docs/specs/bat-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **A bad theme is a warning and exit 0.** bat prints `[bat warning]: Unknown theme` to stderr —
  which a pager swallows — and carries on with the default forever. Every theme named is checked
  against `bat --list-themes`. A bad `--style` component, by contrast, is a hard error and needs
  no help; the checks are asymmetric on purpose.
- **The theme list is read at run time, not tabled.** `bat cache --build` lets users add their
  own. The shipped table is the offline fallback plus the light/dark metadata bat does not
  expose — and a test asserts every shipped name still exists, so the fallback can't rot.
- **Classifying themes by foreground luminance is wrong for Solarized.** Both variants share one
  palette by design and measure identically; three more (`ansi`, `base16`, `base16-256`) emit no
  true colour at all. Hence three modes, hand-corrected against the measurement.
- **Unquoted values containing spaces are split into arguments** — `--theme=Solarized (dark)`
  makes bat try to open a file called `(dark)`. Every value is quoted.
- **`rule` is a subset of `grid`** and bat says so. Found when the live check rejected a
  "turn everything on" preset; all 21 component pairs were then swept and this is the only one.
- The preview clears every `BAT_*` variable, because they beat the config file — otherwise it
  would render the environment's theme while claiming to show the candidate's.

**Within the ansible configurator, the check that matters is "did ansible *read* this",
not "is this valid".** Full reasoning in `docs/specs/ansible-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **`[ssh_connection]` is not a section ansible-core reads.** `pipelining` moved to `[defaults]`.
  Verified both ways: under `[ssh_connection]` nothing appears in `ansible-config dump
  --only-changed`; under `[defaults]` it appears as `ANSIBLE_PIPELINING`. That stanza is the most
  copy-pasted three lines in Ansible and it is inert.
- **So the load-bearing check is the dump comparison**, not `ansible-config validate`. Every
  setting written must appear in `ansible-config dump --only-changed` sourced from our file. A
  test proves the check can *fail* by moving `pipelining` back into `[ssh_connection]`.
- **The `yaml` stdout callback was removed** — superseded by `callback_result_format`. Setting
  `stdout_callback = yaml` passes every check and produces JSON. The first draft of the `project`
  preset did exactly this.
- **`ansible-config validate` rejects a working setting.** `callback_result_format` is a
  callback-*plugin* option and the validator only knows core settings. So it is unreliable in
  both directions. Hence `Setting.dump_type`, the discounted complaint (stated in the check's own
  detail, never silent), and the warning telling the user what they will see.
- **Plugin options dump under `-t <type>` and in lowercase**, unlike core settings' SHOUTING_CASE.
- **Values are never quoted.** `inventory = "./inv"` becomes a path containing quotes, and
  `pipelining = "True"` is read as **False** — quoting a boolean inverts it. The reader coerces
  the way ansible does, not the way `configparser` would.
- **A retired section is preserved and reported, never migrated.** The wizard cannot know whether
  an older ansible elsewhere still reads it.
- **ansible ignores `./ansible.cfg` in a world-writable directory** — warned about before the
  questions and again after the save.

**Within the lazygit configurator, the tool provides no usable way to check a config's keys.**
Full reasoning in `docs/specs/lazygit-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **lazygit rejects wrong *types* and silently ignores unknown *keys* and invalid enum values.**
  Everything in the package follows from that split. Two live tests assert both halves, so a
  future lazygit changing either is caught.
- **`lazygit --config` is not a key list.** It omits every setting with no default, including
  `git.paging.pager` — the delta integration everyone wants. Treating it as authoritative would
  have made the wizard refuse to write the most-wanted setting there is.
- **Keys were verified with a type probe**: set the key to a value of obviously the wrong type
  and start lazygit; a real key errors, an unknown one is ignored. The method is recorded in
  `model.py` so the table can be re-derived. It is what found `git.paging.useConfig` dead.
- **The defaults dump *is* used for values**, and `default_drift()` compares it against the
  model — which caught `gui.sidePanelWidth` being modelled as a string when it is a float. A
  setting absent from the dump is explicitly *not* drift.
- **PyYAML cannot load lazygit's own default config.** `expandAll: =` hits YAML's
  `tag:yaml.org,2002:value` and `safe_load` raises. All parsing goes through `render.load()`, and
  `=` is quoted on the way out.
- **A list of mappings must not be hand-emitted.** The first emitter stringified
  `customCommands` — the user data this wizard most promises not to damage. Carried-over
  structures go through `yaml.safe_dump` and are re-indented; only settings the wizard authors
  are hand-emitted, because only those need comments.
- **Icons reuse `configure/starship/fonts.detect()`**, including its `None` — "cannot tell" is
  not "no", and inverting that would nag every user without fontconfig.

**Within the syncthing configurator, a 200 from the REST API is not evidence the config
changed.** Everything below was measured against syncthing v2.1.6; full reasoning in
`docs/specs/syncthing-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **Writes go to the collection endpoints with POST, never `PUT …/<id>`.** The collection
  POSTs upsert and carry any id in the body — a folder id containing `/` 404s the
  `PUT /rest/config/folders/<id>` route even percent-encoded, and POSTs fine.
- **The device must be written before the folder that lists it.** A folder `devices` entry
  naming a device absent from `config.devices` is *silently dropped* with a 200 — that is why
  `wizard.apply` posts in that order and `model.verify` re-reads the config afterwards.
- **An unknown folder `type` is stored as `sendreceive`**, not rejected — so the mode comes
  from a picker, and `verify()` compares the stored type to what was asked for.
- **Syncthing accepts nested/overlapping folder paths without complaint** — the overlap check
  is `model.paths_overlap`, ours alone, and it compares resolved paths (`/a/sync` vs
  `/a/sync2` must not match).
- **The wizard always sends an absolute, resolved folder path** — syncthing accepts relative
  and `~/` paths and resolves them against the daemon's working directory, which is not
  necessarily the user's home.
- **The API key is never printed, logged or put on a command line** — it lives in the
  `X-API-Key` header, `Endpoint.__repr__` redacts it, and error paths escape outside text
  through `rich.markup.escape` before Rich sees it.
- **Linger is asked about in the wizard, never set by the install** — `loginctl
  enable-linger` needs sudo and changes a system-wide property; a `None` from
  `detect.linger_enabled()` means "cannot tell" and stays quiet.
- The tool's install uses the **official apt repo (stable-v2)**, not the Ubuntu archive
  (1.29), and its remove deliberately leaves the apt source, keyring, config and linger in
  place.

**Within the btop configurator, the tool rewrites its own config file — and validates in
three classes.** Everything below was measured against 1.3.0 (Ubuntu 24.04 apt), 1.4.6
(Ubuntu 26.04 apt, GPU build) and 1.4.7 (upstream static musl); full reasoning in
`docs/specs/btop-config/`.

**Things learned from the real binary — don't "simplify" these away:**
- **btop rewrites the whole file, or leaves it alone.** The rewrite (every key, its own
  comments, anything else gone) fires on a wrong-version `#?` first line, a rejected value,
  or an in-app change (`save_config_on_exit = true`; 1.3.0 has no such key and always
  saves). Otherwise the file is byte-identical — comments, unknown keys, partial files
  included. `render.to_text` therefore *splices*: it replaces a value inside its own line
  and appends only absent-and-non-default keys. There is no "generated by" marker — btop's
  next save would erase it, so overwrite is always diff + confirm.
- **The three validation classes decide which check sees what.** Rejected-and-logged
  (`update_ms = "abc"`, `vim_keys = yes`, a bad `graph_symbol`); rejected-silently
  (`shown_boxes` with an unknown token); kept-silently (`proc_sorting = "bogus"`, an
  unknown `color_theme`). The pty `launch` check — which diffs what btop saved back — can
  only see the first two; `verify` carries the enum/theme/boxes checks, and the launch's
  own detail says so. btop.log WARNINGs are never the signal: the GPU build logs a PMU
  warning on every start.
- **`found.keys` comes from the binary, and `None` is a real answer.** The key set varies
  by version *and* build flags (1.4.7's `disable_mouse`, the apt GPU build's `shown_gpus`,
  1.3.0 missing `save_config_on_exit`). `--default-config` provides it on 1.4+; on 1.3.0 a
  first-run probe reads the file a pty'd btop writes. `None` means "could not ask" — the
  wizard offers every setting then; it never means "no keys".
- **The `#?` header is taken verbatim from the binary** — `#? Config file for btop v.1.4.6`
  vs `v. 1.3.0` (a space). Constructing it would guess at exactly the string the rewrite
  check keys on.
- **A `"` can never appear inside a string value** — `clock_format = "a"b"` saves back as
  `"a"` (a quoted value ends at the second quote). `verify` refuses what cannot be written.
- **The live check isolates HOME, never `-c`** — 1.3.0 has no `-c` flag; a minimal env
  (HOME, TERM, LANG, PATH) keeps a stray `XDG_CONFIG_HOME` from redirecting the sandbox at
  the user's real config.
- **No preset may set `save_config_on_exit`** — it changes how btop treats the file itself
  (a running btop with in-app changes overwrites external edits; measured). It is only ever
  the user's explicit answer.
- **The `cap_perfmon` offer verifies with `getcap`, nothing more** — upstream's `make
  setcap` is required for CPU package watts and Intel GPU stats, apt drops it on upgrade,
  and whether watts appear is unknowable where power counters are hidden. It is refused
  when the binary is not root-owned or is group/other-writable — a capability others can
  replace is a privilege hole, not a fix.

Not yet built: configurators for anything other than starship, commitizen, pre-commit, docker,
bat, ansible, lazygit, btop, reptyr and syncthing; `repo: local` pre-commit hook authoring and hooks outside the curated
catalog; lazygit keybindings and `customCommands` authoring (both preserved, never edited);
ansible fact-caching backends; the syncthing `sendonly`/`receiveencrypted` folder modes,
sharing more than one folder per run, and automating the server-side approval (still a manual
step, printed at the end); and — for pre-commit and commitizen only — round-tripping an
existing hand-edited config back into wizard state. The four newer configurators *do* round-trip,
because JSON, INI, bat's flag list and lazygit's YAML are all flat enough to preserve faithfully;
pre-commit's is not, and that asymmetry is deliberate (see each spec's stack-decisions).

## Specs (`docs/specs/`)

Design documents live in `docs/specs/<feature>/` — `specifications.md` (numbered, testable
requirements), `stack-decisions.md` (choices *and* rejected alternatives with reasons), and
`development-plan.md` (milestones, testing strategy, risks). See `docs/specs/README.md` for the
conventions.

When working on a feature that has a spec, read it first and **keep it current in the same PR** —
a spec that no longer matches the code is worse than no spec. Record resolved open questions with
a date and the answer rather than deleting them, and when a live finding contradicts a
requirement, update the requirement and note what was learned. New features of any size should
get a spec directory before implementation starts.

## The agent (`devstuff agent`) — a third catalog subsystem

`devstuff agent` and `devstuff tui --chat` share one assistant with two modes. The default is the
**scoped assistant** (`agent/scoped.py`): a fixed six-tool catalog toolbox (find/read, install
a named package, run a named script function, draft/register create-only extensions) where
every mutating call previews the exact definition and asks `ui.confirm` — no shell, no
filesystem, no `agent_tools.yaml` loading, nothing persisted. `--workspace`/`--dir` selects
the legacy mode below; `--yolo` exists only there.

Plain `devstuff tui` is not the chat: it's the model-free workspace (`tui_workspace.py`), a
menu driving the same `ScopedActions` (`find`/`definition` for reads, `execute` for the
rest — identical validation and approvals) with no Ollama client anywhere. It also runs the
full profile loop (`tui_profile.py`, `--profile` to open one on launch): `profile_cmd`'s
`review_profile`/`execute_review` and the shared `show_diff`/`show_plan`/`show_result`
renderers — the review is pinned across the approval pause, `generic.forget_probes()` runs
before every build, apply is one confirmed `execute_review`, and there is no implicit retry
or rollback. Chat is opt-in
via `--chat` or 'Enable chat', which runs the provider flow in `agent/chat_setup.py`:
Ollama (loopback-only, no-redirect transport, cloud-alias tags rejected, confirm-gated
`ollama pull`, authored-hardware suggestion rows, `num_ctx` ≤4096) or an
OpenAI-compatible endpoint (`agent/openai_compat.py` — URL validation, off-loopback
consent before contact, `--api-key-env` name-only, `GET /models` picker). Both launch
through `run_scoped_chat` in `commands/agent_cmd.py` over the `ChatClient` Protocol;
`ToolCall.id` round-trips OpenAI-style `tool_call_id`s (Ollama calls have none).
`devstuff agent` keeps the explicit remote-host path unchanged.

The legacy mode: `agent_tools.yaml` is an interactive session where a local Ollama model
calls devstuff's tools plus a workspace-scoped filesystem/shell kit. It follows the same
catalog-driven shape as tools and functions: `agent/catalog.py` validates `agent_tools.yaml`
(bundled → user override), `agent/registry.py` turns it into `AgentTool` objects, and
`agent/primitives.py` dispatches by `impl` through a `_PRIMITIVES` dict — the same
strategy-dispatch pattern as `_INSTALLERS` in `generic.py`.

**Adding an agent tool**: if it bridges to something that already exists (a catalog tool, a
`functions.yaml` entry), it is a pure YAML edit — `impl: catalog` or `impl: function` plus a
`target`. Only a genuinely new mechanism needs a new `impl: primitive` callable registered in
`_PRIMITIVES`. `type: script` functions are auto-exposed as `fn_<key>` tools with no edit at all.

`outdated` and `profile_diff` are bridges that return the *same JSON* as `devstuff outdated --json` /
`profile diff --json`, built by the same functions (`updates.build_rows`, `profile.compare`) so the command
and the tool cannot disagree. A parameter of `type: array` is always a list of strings, and
`AgentTool.bind()` checks names, never types — the bridge is the type check (`_string_list`). The
`devstuff mcp` server (spec in `docs/specs/mcp/`) gates tools by `mcp.core.classify` — `(impl, target)`, never
the `mutating` label or the key — and a test fails when a bridge is added to `_BRIDGES` without a gate row.

**The MCP server** (`mcp/`, `commands/mcp_cmd.py`, spec in `docs/specs/mcp/`) — things that are load-bearing:
- **`core.py` is pure; the transports are not.** Gating, binding, JSON-RPC and the probe lifecycle are tested with
  hand-built frames and a fake runner. Listing and calling read **one** `Toolbox`, so a tool that is off is absent
  from `tools/list` *and* refused by `tools/call` — a list-only check passes when dispatch is wide open.
- **A request's `id` is echoed with its type, and a notification is the *absence* of the key**, never a falsy
  value: Claude Code sends an integer `0` for `initialize`. Unknown methods are `-32601`, not `{}` — the real
  client opens with `server/discover` and falls back to `initialize`. Measured: both the SDK and Claude Code
  fall back on `{}` too, so no real-client test can catch that regression; the raw-frame tests are what pin it.
- **The protocol channel is moved at the descriptor level** (`stdio.isolate_stdio`): private non-inheritable
  `dup`s, then fd 1 → stderr and fd 0 → `/dev/null`. Anything that prints, however it does it, lands on stderr.
  The test leaks through five routes and has a control showing the same leaks corrupt an un-isolated stream.
- **The server detaches from its terminal first** (`process.detach`): `/dev/null` stdin does *not* stop `sudo`
  prompting on `/dev/tty`. `setsid`, else fork + supervisor (`EPERM` from a shell), then verify and fail closed.
  The supervisor forwards `SIGHUP` as `SIGTERM` or a closed terminal orphans the server.
- **HTTP: three checks stand in front of every route, in this order — `Origin`/`Host` (403), then the bearer
  token (401, `hmac.compare_digest`), then the route.** `Host` is checked before the token so a 403 never reveals
  whether a token would have been accepted; it must carry the *bound port* and name `localhost`, an IP literal
  or an `--allow-host` name (DNS rebinding needs a name the attacker controls). There are no CORS headers, ever.
  The token file is `0600`, persistent (a fresh token per run broke every configured client), refused if
  group/other-readable *even when rotating*, and never printed — the path is.
- **A gated-off tool is indistinguishable from a made-up one over HTTP too**: 404 for POST, 405 for any other
  method on `/tools/<anything>`. `OpenAPI` is generated from the same `Toolbox` as `tools/list`, and
  `tests/test_mcp_openapi.py` checks it three ways — the validator (necessary: it accepts an operation with no
  `responses` and a `security` entry naming no scheme), set equality across all framings, and a client that reads
  *only* the document and checks statuses and bodies against each operation's own schema.
- **Shutdown must not wait for idle keep-alive connections** (`McpHTTPServer.server_close` wakes them) — only for
  running calls. `ThreadingMixIn.server_close` joins every request thread, so one forgotten connection made
  SIGTERM hang forever until a test caught it.
- **Real-client tests prove "connects", not "correct on the wire".** `tests/integration/test_mcp_claude.py` (real
  `claude mcp list`, skipped without `claude`) and `test_mcp_conformance.py` (the SDK, skipped without `mcp`) cannot
  fail on a wrong or missing answer to `server/discover` — measured, both clients fall back anyway — so the raw-frame
  tests are what pin `-32601` and id echo. The suite uses `mcp.Client`, which sends `server/discover`; the lower-level
  `ClientSession` does not, and a suite built on it never reaches the fallback.
- **`--print-config` is pure and never contains the token** (`mcp/printconfig.py`). The launcher is the console
  script's absolute path or `<interpreter> -m dev_setup`, never a bare name; HTTP snippets read the token with
  `$(cat <file>)` at paste time. A test pastes each printed command through `bash -c` into a fresh `HOME`.
- **Reads are never blocked by an install; they are kept honest.** `generic._once` memos live as long as the
  process, so `Dispatcher` clears them when a burst of reads starts and after every mutation (in `finally`), and
  re-runs a read a mutation straddled. The advisory note is a *separate* content item so JSON stays parseable.

**Security invariants — do not weaken these without deliberate thought:**
- `Workspace.resolve()` in `agent/sandbox.py` is the *only* thing standing between the model and
  the filesystem. It resolves symlinks and `..` **before** the containment check; reordering that
  reintroduces a symlink escape. Prompt instructions are not a control and never will be.
- The command denylist (`check_command`) runs **before** any confirmation prompt and is
  deliberately not disabled by `--yolo`. The prompt is a human attention filter; attention
  degrades over a session, the denylist does not.
- Credential dirs are blocked for **read** as well as write — exfiltrating an SSH key into a model
  context is as bad as overwriting one. `~/.config/devstuff` is readable but not writable, so
  the agent cannot author catalogs (FR-14a).
- `assess()` (the launch guard) is advisory UX, not a control. Keep that distinction in comments;
  the risk is a future reader mistaking a warning for enforcement.

**Everything in the loop returns errors to the model rather than raising.** Unknown tool, bad
arguments, sandbox refusal, a crashing tool — all become `role: tool` messages so the agent can
re-plan. A malformed tool call must never end a session. `max_iterations` is what stops a runaway.

**`cd` is a tool, not a shell command**, for the same reason `shell-eval` functions exist: each
`run_command` is its own subprocess, so a shell `cd` evaporates on exit. And `shell-eval`
functions are excluded from the toolbox entirely — they exist to mutate the calling shell, which
an agent subprocess has no way to do (mirroring the guard in `run_cmd.py`).

**Ollama response-shape handling all lives in `ollama.parse_message()`.** Builds differ on
whether reasoning arrives in `message.thinking` or as inline `<think>` tags in `content`, and
whether tool calls arrive in `tool_calls` or as JSON inside `content`. Think-stripping must stay
*ahead* of the content-JSON fallback, or a reasoning preamble hides the tool call. Keep new
quirks in that one function.

**Model choice is measured, not assumed.** `ollama show` reports a `capabilities` array;
preflight requires `tools` in it. The default (`gemma4:latest`) was picked by running the same
scaffolding prompt across local models — lfm2.5 had `write_file` available and still shelled out
to `echo >`, corrupting the content through shell quoting. If you change the default, re-run that
comparison rather than reasoning from parameter counts.

`agent_tools.schema.json` is hand-maintained for editor tooling and **not** enforced at runtime —
same arrangement, and same drift hazard, as `functions.schema.json`.

First-run UX: `agent/wizard.py` builds `agent.yaml` on the first interactive run (host → a
pick-list of tool-capable models → reasoning visibility), re-runnable via `devstuff agent
--setup`. It configures only those three fields deliberately — a first-run wizard asking about
`num_ctx` and timeouts would be worse than one asking nothing; everything else keeps its default
and is hand-editable.

Not yet built: an `add` wizard for agent tools, and `catalog import`/`export` for them.

## Key design decisions (don't relitigate these)

- **uv owns Python provisioning.** The bash wrapper only guarantees `uv` is present; Python
  version and virtualenv management is delegated entirely to `uv run`.
- **Catalogs are the source of truth, not Python classes.** There is deliberately no per-tool
  subclass — everything is `GenericTool` driven by YAML data, so adding a tool is a data change.
- **`install()`/`remove()` raise, they don't return status codes.** No `InstallResult` enum;
  callers catch `RuntimeError`/`CalledProcessError`.
- **Invalid catalogs fail loudly at load time** — malformed YAML, unsupported version, unknown
  fields, bad `requires` all raise `CatalogError` immediately rather than silently degrading.
- **Custom install/remove scripts are plain strings**, written to a temp file at run time, so
  `bash` gets full script-parsing fidelity instead of `bash -c "..."` string quoting problems.
- **The agent's safety boundary is the workspace root, enforced in code.** Not a sandbox
  technology (bubblewrap/firejail) and not model instructions — `Path.resolve()` containment plus
  a command denylist, both unit-tested. Chosen so it works with zero new dependencies and fails
  closed; if you want stronger isolation, add it *around* this, not instead of it.
- **No new runtime dependencies for the agent.** The Ollama transport is stdlib `urllib` against
  `/api/chat`; the REPL uses `prompt_toolkit`, already vendored via questionary. devstuff is a
  globally installed CLI, so every dependency is a cost paid by users who never run `agent`.
- **Configuration is Python, installation is YAML.** The no-per-tool-code rule covers *install
  mechanisms*, which generalise; per-tool config formats don't. `configure/` is a registry of
  Python wizards on purpose — see the section above before trying to fold it into `tools.yaml`.
- **A config wizard previews with the real binary, not an approximation.** `starship prompt`
  against a temp config in a throwaway project is the source of truth; the offline renderer is a
  labelled fallback for when the tool isn't installed (and is what unit tests exercise).
- **Functions get a parallel catalog/registry instead of extending `GenericTool`.** The
  schemas diverge enough (no `requires` inference, a `params` list, no install/remove
  lifecycle) that folding them into the tool catalog would be lossy; some duplication with
  `catalog.py`/`registry.py` is an accepted tradeoff over a forced shared abstraction.
- **Add-ons are gated by settings flags, not pip extras or plugins.** There are no heavy
  optional dependencies to gate, so an extra would be cosmetic; a plugin system forks the
  release story before any add-on needs to leave the repo. See
  [`docs/specs/addons/stack-decisions.md`](docs/specs/addons/stack-decisions.md) D-1.

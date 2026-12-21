# Core and add-ons — stack decisions

Decisions with rejected alternatives, per `docs/specs/README.md` conventions.

## D-1 — Gating mechanism: settings flags, not pip extras or plugins

**Chosen:** a `features:` mapping in `~/.config/devstuff/settings.yaml`, toggled by a new
`devstuff features` command; command registration in `cli._register_commands` and the
`print_help()` table consult it.

**Why:** the clutter is a *presentation* problem — `--help` shows 20 commands and nobody can
tell which matter. Flags fix exactly that with ~1 file of new logic, no packaging change, and
they work identically under pipx, pip and `./devstuff` from source. Settings storage already
exists (`settings.py`, atomic writes, `terminal_input` precedent).

**Rejected:**

- *pip extras (`devstuff[agent]`).* There are no heavy optional dependencies to gate — the
  runtime deps are click/pyyaml/rich/questionary for everything. An extra would be cosmetic
  (a marker on code that is always installed) and would require a reinstall to toggle.
  Revisit only if P3 packaging lands.
- *Entry-point plugin system (separate distributions).* Maximum separation, but it forks the
  release story (version alignment across packages) before we know add-ons need to live
  outside the repo. Kept as the P3 evolution path, not the P1 mechanism.
- *Lazy imports alone.* Helps startup time, not help clutter. Adopted anyway as a constraint
  (FR-5) because the codebase already does it for configurators.
- *Hiding commands behind a `--full`/`experimental` flag.* Cheap, but stateless: the user
  re-learns the same wall every session, and `doctor`/`features` have nothing to report on.

## D-2 — Add-ons stay in the same wheel (for now)

**Chosen:** P1 moves no code. Add-on modules keep their current paths; only registration and
help are gated.

**Why:** smallest reversible step. The win (clean help, explicit enablement) is visible to
users on day one; the structural payoff (a `dev_setup/addons/` namespace) is internal and can
wait until the boundary is proven. If P2 happens, re-exports keep old import paths working for
one release.

**Rejected:** moving everything under `dev_setup/addons/` in the same PR — a large diff with no
user-visible benefit, and it collides with the in-flight configurator work.

## D-3 — Disabled command errors, not vanishes

**Chosen:** a disabled add-on's command still exists in the Click group but fails with a usage
error naming the enable command (FR-3).

**Why:** "No such command: agent" forces the user to guess where it went. The error is the
discovery path. It also keeps shell completion and scripting honest: the command is known, just
off.

**Rejected:** unregistering the Click command entirely — cleaner help, but loses the named
error and makes `features` the only way to discover what exists.

## D-4 — Defaults: off for fresh installs, additive migration

**Chosen:** no `settings.yaml` ⇒ all add-ons off (FR-4). An existing file gains `features:`
with defaults merged in; `terminal_input` is never touched.

**Why:** the core promise ("install and track tools") should be what a new user meets. Sawyer's
own migration keeps his current set on (Q-3) so the change is invisible to him until he wants
it otherwise.

**Rejected:** defaulting add-ons on — preserves current behaviour exactly, but ships the same
clutter to every new user, which is the problem being fixed.

## D-5 — `configure` stays core, configurators are not gated

**Chosen:** the `configure` command and the CONFIGURATORS registry are core. Individual
configurators (tmux, syncthing, …) are not add-ons and are not individually enableable.

**Why:** configuring an installed tool is part of the tool lifecycle, and the registry already
lazy-loads each wizard (`Configurator.module`, imported on demand). Gating 11 wizards behind 11
flags would be noise. The 18k lines are the feature, not the clutter (NG-2).

**Rejected:** treating each configurator as an add-on — 20 commands become 30 toggles.

# Specs

Design documents for features and significant changes, one directory per feature.

```
docs/specs/
└── <feature>/
    ├── specifications.md    # what it does: numbered, testable requirements
    ├── stack-decisions.md   # what we chose and what we rejected, with reasons
    └── development-plan.md  # milestones, testing strategy, risks
```

## Why these exist

Git history records *what changed*. These record *what was decided and why* — including the
options that were rejected, which is the part that gets re-litigated eighteen months later when
nobody remembers why the obvious approach wasn't taken.

They are most useful when they capture:

- **Rejected alternatives with their reasons.** "We didn't use the official Ollama package
  because it pulls httpx + pydantic into every install" is worth more than the decision alone.
- **Findings that changed the design.** A spec that still describes the original guess is worse
  than no spec. When reality contradicts a requirement, update it and say when and why.
- **Explicit non-goals.** Scope creep is easiest to resist against a written out-of-scope list.

## Conventions

- **Keep them current, or delete them.** A stale spec is actively misleading. If a document no
  longer matches the code, fix it in the same PR that broke it.
- **Mark resolved questions with a date and the answer**, rather than deleting the row — the fact
  that something was once open is information.
- **Requirements are numbered and testable** (FR-1, NFR-1) so tests and commits can cite them.
- **Distinguish advisory behaviour from enforced behaviour.** Where a spec describes a security
  property, say which mechanism is the control and which is merely a warning.

## Existing specs

| Feature | Status |
|---------|--------|
| [`agent/`](agent/) — `devstuff agent`, the local-model agent | Complete (v1) |
| [`devstuff-agent/`](devstuff-agent/) — scoped assistant shared by `agent` (default) and `tui`; legacy workspace mode behind `--workspace`/`--dir` | Implemented (experimental; live Ollama session and dep-aware installs pending) |
| [`starship-config/`](starship-config/) — `devstuff configure starship`, the prompt wizard | Complete (v1) |
| [`commitizen-config/`](commitizen-config/) — `devstuff configure commitizen`, the commit-convention and bump-rule wizard | Complete (v1) |
| [`precommit-config/`](precommit-config/) — `devstuff configure pre-commit`, the git-hook wizard | Complete (v1) |
| [`docker-config/`](docker-config/) — `devstuff configure docker`, the daemon.json wizard | Complete (v1) |
| [`bat-config/`](bat-config/) — `devstuff configure bat`, the theme and decoration wizard | Complete (v1) |
| [`ansible-config/`](ansible-config/) — `devstuff configure ansible`, the ansible.cfg wizard | Complete (v1) |
| [`lazygit-config/`](lazygit-config/) — `devstuff configure lazygit`, the icons/pager/panels wizard | Complete (v1) |
| [`btop-config/`](btop-config/) — the `btop` tool plus `devstuff configure btop`, the btop.conf wizard and the `cap_perfmon` offer | Complete (v1; first real install is the CI canary, and grant/revoke are unit-tested only — no sudo on the dev host) |
| [`syncthing-config/`](syncthing-config/) — the `syncthing` tool plus `devstuff configure syncthing`, device pairing over the local API | Complete (v1; CI install passed, live wizard pending) |
| [`tmux-config/`](tmux-config/) — `devstuff configure tmux`, the status-bar/pane-border colour wizard with QoL settings | Interactive wizard tested by Sawyer (confirmed 2026-12-20), validation checked against tmux 3.6 |
| [`fmhy-picks/`](fmhy-picks/) — five tools (delta, ripgrep, ShellCheck, fzf, OpenCode) and five links chosen from the FMHY wiki, plus the lazygit wizard's delta install offer | Implemented 2026-10-13 (all five installs verified, interactive lazygit offer pending) |
| [`managed-by/`](managed-by/) — manager notes in `list` and the `install` picker (`managed_by` field + uv/nvm probes + system-copy flags) | Implemented 2026-10-13 |
| [`verbose-mode/`](verbose-mode/) — `-v`/`-vv`, the process-wide verbosity level | Complete (v1) |
| [`outdated/`](outdated/) — `devstuff outdated`, the read-only installed-vs-latest report | Complete (v1) |
| [`profile/`](profile/) — `devstuff profile snapshot` / `diff`, a portable description of a machine's tools | Complete (v1: snapshot, diff; apply is its own spec) |
| [`plan-and-progress/`](plan-and-progress/) — plan preview, live progress view and the guided `add` wizard for `install`/`remove`/`update`/`add` | Implemented (documented after the fact; no `stack-decisions.md`) |
| [`profile-apply/`](profile-apply/) — `devstuff profile apply`, make a machine match a profile | Complete (v1: apply, six bundles; container tests passed 2026-12-19) |
| [`mcp/`](mcp/) — `devstuff mcp`, devstuff's tools as an MCP (stdio + HTTP) and OpenAPI tool server | Built 2026-10-12 (M-1…M-4: stdio, HTTP, OpenAPI, `--print-config`, conformance suites; live Claude Code `tools/call` verified over stdio) |
| [`install-reliability-terminal-ux/`](install-reliability-terminal-ux/) — shared managed-child lifecycle, prompt policy, run diagnostics and explicit postconditions, plus terminal theme and TUI evaluation | Core implemented; lead integration, real sudo/Docker/systemd VM, transparent-terminal QA and TUI comparison pending. Dev-only fixture preview; no TUI promotion. |
| [`addons/`](addons/) — split the 20-command surface into a small core and opt-in add-ons (`agent`, `mcp`, `tui`, `skills`, `links`) behind a `devstuff features` flag | P1 implemented 2026-12-21 (`feat/core-addons`: lookup-time gating, settings migration, features command); Q-1…Q-4 answered; P2 deferred |

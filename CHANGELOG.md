## v2.31.0 (2026-12-22)

### Features

- **features**: gate add-on commands behind devstuff features flags

## v2.30.0 (2026-12-21)

### Features

- **config**: add a tmux theme wizard and preserve picker defaults

## v2.29.0 (2026-12-20)

### Features

- **config**: persist per-user installer terminal input preferences

### Bug Fixes

- **install**: explain blocked sudo prompts and keep password entry clear
- **ci**: install transitive prerequisites and the Node atomic runtime

## v2.28.0 (2026-11-20)

### Features

- **tui**: add a profile-first workspace and optional chat
- **tui**: add read-only catalog browser

### Bug Fixes

- **install**: supervise installers and refresh terminal progress

## v2.27.0 (2026-11-16)

### Features

- **list**: tag tools as sudo-required vs user-level installs

### Bug Fixes

- **install**: dedupe apt refreshes, fix catalog install/update defects
- **install**: harden installs against hangs, add subprocess logging

## v2.26.0 (2026-10-19)

### Features

- **tools**: add btop and the 'devstuff configure btop' wizard

### Bug Fixes

- **btop**: don't escape questionary prompts
- **btop**: escape check details at display, getcap parsing, rewrite detection

## v2.25.0 (2026-10-13)

### Features

- **list**: note which catalog tool manages, or could manage, each tool

## v2.24.0 (2026-10-13)

### Features

- **tools**: add delta, ripgrep, ShellCheck, fzf and OpenCode; add five FMHY links

## v2.23.0 (2026-10-13)

### Features

- **tools**: add tmux, gum and bubblewrap; add Druid, Homepage, Server Box and tmux wiki links

## v2.22.0 (2026-10-12)

### Features

- **syncthing**: add the syncthing tool and a device-pairing configurator

## v2.21.0 (2026-10-12)

### Features

- **links**: add regex101, Prometheus, CVEdetails and Security Onion

## v2.20.0 (2026-10-12)

### Features

- **tools**: add ghgrab and arcane-cli

## v2.19.0 (2026-10-12)

### Features

- **links**: add eight developer links

## v2.18.0 (2026-10-12)

### Features

- **mcp**: M-4 — --print-config, and the SDK and Claude Code conformance suites

## v2.17.0 (2026-10-12)

### Features

- **mcp**: M-3 — devstuff mcp --http: MCP, REST and an OpenAPI document

## v2.16.0 (2026-10-12)

### Features

- **mcp**: M-2 — devstuff mcp over stdio, with the detach and supervisor

## v2.15.0 (2026-10-12)

### Features

- **mcp**: M-1 — outdated and profile_diff bridges, tool classification, sudo measurement

## v2.14.0 (2026-10-11)

### Features

- **ui**: plan preview, live progress view and a guided add wizard

## v2.13.0 (2026-10-11)

### Features

- **profile**: add bundled profiles, `@name`, to apply and diff
- **profile**: add `devstuff profile apply`
- **profile**: add the apply executor
- **profile**: add the apply step runner and forget_probes
- **profile**: add the apply planner

## v2.12.0 (2026-10-10)

### Features

- **profile**: add `devstuff profile diff`
- **profile**: add the diff classifier
- **profile**: add `devstuff profile snapshot`
- **generic**: add installed_version() and supports_pin() for profiles
- **profile**: add the profile file model, strict loader and dumper

## v2.11.0 (2026-10-10)

### Features

- **outdated**: add `devstuff outdated`, a read-only update report
- **updates**: classify tools into five honest states

### Bug Fixes

- **update**: a failed uv probe is unknown, not current; add UpdateStatus.note
- **update**: probe uv once per run instead of once per tool

### Refactors

- **update**: move the update collector into a shared module

## v2.10.0 (2026-10-10)

### Features

- **starship**: add per-section color and icon customization

## v2.9.0 (2026-10-10)

### Features

- **ui**: modernize terminal UI with cohesive violet-cyan theme

## v2.8.0 (2026-10-10)

### Features

- **links**: add `devstuff links` section for browsing, searching, and opening tool links

## v2.7.0 (2026-10-07)

### Features

- **tools**: add llamactl (LlamaDeploy CLI) to ai-tools
- **tools**: add devin, claude-code, codex, and hey-dave to ai-tools

## v2.6.0 (2026-09-09)

### Features

- **ci**: add a manual Codex agent for PR review and CI failure triage

- **functions**: add `pids-of username` to list a user's process IDs

## v2.5.0 (2026-09-09)

### Features

- **reptyr**: add tool and ptrace permission wizard

## v2.4.0 (2026-08-20)

### Features

- **ci**: publish build-patch updates as PEP 440 post-releases

## v2.3.0 (2026-08-13)

### Features

- make uv the install backbone, and fix ansible (#42)

## v2.2.1 (2026-08-05)

### Bug Fixes

- repair the two failing builtin install integration tests (#40)

## v2.2.0 (2026-08-05)

### Features

- **cli**: add -v/-vv verbose mode across every command

## v2.1.0 (2026-08-04)

### Features

- **functions**: add whats-on-port to find what is holding a port

## v2.0.0 (2026-08-04)

### BREAKING CHANGE

- the `dev-setup` command alias is removed. Config/data moved
from ~/.config/dev-setup and ~/.local/share/dev-setup to the devstuff
equivalents. bashrc block markers renamed (dev-setup: bat -> devstuff: bat,
dev-setup-fn:<key> -> devstuff-fn:<key>). Existing users run `devstuff
doctor --fix` to migrate.

### Features

- drop dev-setup alias, rename paths to devstuff, add doctor command
- **configure**: add pre-commit, docker, bat, ansible and lazygit wizards

### Bug Fixes

- **dev**: copy the devstuff wheel, not the stale dev_setup name

## v1.18.0 (2026-08-01)

### Features

- **configure**: add commitizen tool and configuration wizard

## v1.17.0 (2026-07-31)

### Feat

- starship config font validation and install
- **configure**: add a starship prompt setup wizard with live preview

## v1.16.0 (2026-07-24)

### Feat

- **agent**: first-run setup wizard for agent configuration
- **agent**: multi-line input and slash completion in the REPL
- **agent**: milestone 4 — transcripts, /history, docs, schema
- **agent**: complete milestone 2 — tools, sandbox denylist, approval loop
- **agent**: add workspace sandbox, launch guard, and smoke suite
- **agent**: add ollama-backed agent scaffold (milestone 1)

### Fix

- **agent**: correct argument mapping and output capture for function tools

## v1.15.1 (2026-07-20)

### Fix

- make aws update idempotent (pass --update over existing install)
- repair broken update paths for llm-checker and ruby

## v1.15.0 (2026-07-18)

### Feat

- complete pre-commit tool integration

## v1.14.2 (2026-07-12)

### Fix

- make interactive prompts abortable with Ctrl+C/Ctrl+D

## v1.14.1 (2026-07-12)

### Fix

- discover skills by SKILL.md marker, not just a skills/ folder

## v1.14.0 (2026-07-12)

### Feat

- add skills command to append GitHub skills to claude, codex, pi

## v1.13.1 (2026-07-11)

## v1.13.0 (2026-07-05)

### Feat

- add category field, yq tool, and 4 new functions

## v1.12.0 (2026-07-05)

### Feat

- add functions/scripts subsystem (dev-setup run / functions)

### Fix

- enforce required function params — empty values and bashrc calls

## v1.11.0 (2026-07-05)

### Feat

- add interactive update picker with recommended-update detection
- add update command to upgrade installed packages
- add CLAUDE.md for project guidance and tool installation instructions
- group interactive install picker by category with aligned columns and parallel status probe

### Refactor

- dataclass GenericTool with strategy dispatch, recursive requires, sha256 script verification, parallel list, ruff lint + unit tests

## v1.10.0 (2026-07-04)

### Feat

- **catalog**: add ansible and ansible-vault tools

## v1.9.1 (2026-07-01)

### Fix

- correct lmstudio tool entry and add homebrew

## v1.9.0 (2026-07-01)

### Feat

- remove eza tool and update llm-checker configuration in tools.yaml

## v1.8.2 (2026-07-01)

### Fix

- bump workflow silently dropped the tag after lockfile sync

## v1.8.1 (2026-07-01)

### Fix

- move GH_PAT presence check out of step if: condition
- harden bump workflow and close CI/removal gaps found in review

## v1.8.0 (2026-06-28)

### Feat

- **catalog**: add ipython to tools
- add bat and pre-commit to tool catalog

### Fix

- update git push command to ensure tags are pushed correctly
- update Pi Coding Agent tool configuration for improved installation and usage
- enhance Makefile with run-tests options for improved testing flexibility
- remove legacy migration and correct YAML refactor bugs

## v1.7.1 (2026-06-27)

### Fix

- include whichllm and corrected uv.lock

## v1.7.0 (2026-06-27)

### Feat

- load tools from YAML catalogs

## v1.6.0 (2026-06-26)

### Feat

- update add_cmd to support uvx package type and enhance GenericTool for uv dependencies

## v1.5.0 (2026-06-26)

### Feat

- post-add remove script validation for bash tools

### Fix

- restore zip permissions explicitly and surface aws installer errors
- resolve CI install failures for aws, htop, php, ruby

## v1.4.0 (2026-06-19)

### Feat

- add eza builtin tool

## v1.3.0 (2026-06-19)

### Feat

- gate tool availability on required dependencies

## v1.2.0 (2026-06-19)

### Feat

- add docker-compose.yml to dev/ sandbox
- add dev/ sandbox with Dockerfile for local install testing
- add docs command to open tool documentation in the browser
- add Go, Java, and Ruby builtin tools under languages category
- add gh, mkcert, ollama, and pi-coding-agent builtin tools
- add --verbose/-v flag to stream install/remove output

### Docs

- add Prerequisites section to README

### Chore

- add commitizen dev dep and unify version source

## v1.1.0 (2026-06-18)

### Feat

- add aws-cli and saml2aws built-in packages
- add bash type for multi-step custom installs
- add help_cmd field to all tools, display in list output
- enhance project metadata in pyproject.toml

### Refactor

- improve maintainability and extensibility for new tool additions
- switch from uv-run to pip/pipx install pattern

### Docs

- add comprehensive README

## v1.0.0 (2026-06-17)

### Feat

- initial Python implementation of dev-setup CLI

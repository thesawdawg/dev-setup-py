# tmux configuration wizard — specifications

`devstuff configure tmux`: a wizard that personalizes tmux's look (status bar, window list,
pane borders, message and mode lines, clock) and a handful of quality-of-life settings,
by writing a **generated theme file** and keeping **one marker'd `source-file` block** in
the user's own tmux config. Mirrors the bat/btop configurator pattern.

## Functional requirements

- **FR-1 — Never clobber user config.** The wizard writes only two things:
  `$XDG_CONFIG_HOME/tmux/devstuff-theme.conf` (default `~/.config/tmux/devstuff-theme.conf`)
  and a marker'd block (`# >>> devstuff tmux theme >>>` … `# <<< … <<<`) appended to the
  user's config file. Everything outside the markers is preserved verbatim, including
  content after an existing block.
- **FR-2 — The source block goes into the file tmux loads *last*.** Measured on tmux 3.6:
  when both `~/.tmux.conf` and `$XDG_CONFIG_HOME/tmux/tmux.conf` exist, tmux sources home
  first and XDG last, so the XDG file wins conflicts. The wizard appends to the XDG file
  when it exists, else `~/.tmux.conf` (creating it when neither exists).
- **FR-3 — The `source-file` path is absolute.** Measured: tmux's `source-file` does not
  expand `~` (rc=1, "No such file or directory").
- **FR-4 — Palette presets from the starship families.** Eight palettes (terminal-default
  plus catppuccin mocha/latte, nord, gruvbox dark, tokyo night, dracula, rose pine) with the
  same hex values as `configure/starship/model.py` where the family is shared, so prompt and
  multiplexer can match. A test pins the shared values so they cannot drift silently.
- **FR-5 — Per-role colour override.** Any one palette role (bar bg/fg, accent, muted, warn)
  can be replaced with a literal tmux colour, starship-style.
- **FR-6 — Quality-of-life settings**, all measured settable on tmux 3.6: `mouse`,
  `history-limit`, `base-index`/`pane-base-index 1`, `renumber-windows`, `set-titles`,
  `set -s focus-events`, `set -s escape-time 10`. `mouse` is always written (the file is
  the whole truth, not a diff); the others appear only when chosen.
- **FR-7 — Preview is terminal-rendered swatches** (Sawyer, 2026-12-10): a mock status bar,
  pane borders and message line drawn with Rich using the same colour strings the file will
  contain, plus a swatch table of every role. No live tmux session is launched.
- **FR-8 — Save-time check against the real binary.** `tmux -f bad.conf new-session`
  silently swallows config errors (measured: rc=0, no output), so validation uses
  `tmux -L <unique-socket> source-file candidate.conf` on a throwaway server and scrapes
  tmux's own reject messages (`invalid style`, `bad colour`, …). An offline colour-syntax
  pass names offending lines even when no server can start.
- **FR-9 — Idempotent re-runs.** The theme file carries machine-readable metadata comments
  (`# devstuff palette: X`, `# devstuff overrides: a=v`) so a re-run reads its own output
  back as the starting point; the source block is replaced in place, never stacked.
- **FR-10 — Foreign theme files are protected.** If the theme path exists but was not
  written by this wizard (no generated header), saving shows a diff, requires an explicit
  overwrite confirm, and keeps a timestamped backup.
- **FR-11 — `--output` writes the theme only.** With `--output`, the user's own config is
  not touched (mirrors starship's bashrc behaviour); the wizard prints a
  `tmux -f <file> new-session` command to try it.
- **FR-12 — Cancel writes nothing.** Every exit path before Save leaves the filesystem
  untouched.

## Non-goals

- **NG-1 — No live hidden tmux session** for preview (agreed 2026-12-10; swatches instead).
- **NG-2 — No key bindings, plugins (tpm), or status-left/right composition.** That is
  oh-my-tmux/tmuxinator territory; this wizard does colours, borders, and QoL only.
- **NG-3 — No editing of the user's existing config lines.** Append/replace the marker'd
  block only.
- **NG-4 — No `window-status-last/activity/bell` or `message-command` roles in v1** — the
  options exist and are measured, but the role set is kept to what the swatch preview shows.

## Things the binary taught us (measured, tmux 3.6, 2026-12-10)

1. Both `~/.tmux.conf` **and** `$XDG_CONFIG_HOME/tmux/tmux.conf` are sourced when both
   exist — home first, XDG last (proved by a conflict test: home's `display-time` survived,
   XDG's `status-interval` won). An earlier guess that only XDG is loaded was wrong.
2. `source-file` does not expand `~`.
3. `tmux -f bad.conf new-session` swallows config errors; `source-file` on a live server
   reports them and returns rc=1.
4. Bright colours are **unhyphenated** (`brightblack`); `bright-black` (starship's spelling)
   is rejected. `purple`, `grey`, `gray` are accepted names.
5. Quoted style values are fine (`"bg=#1e1e2e,fg=#cdd6f4,bold"`).
6. `kill-server` leaves the socket file behind, and restarting on the same socket name
   immediately fails with "server exited unexpectedly" — the validate harness uses a unique
   socket per call and removes the file.
7. Real defaults: `mouse off`, `history-limit 2000`, `base-index 0` — so `mouse on` is a
   genuine change, not a no-op restatement.
8. Rich 15 no longer parses `"fg=X bg=Y"` style strings — the preview bridges tmux colour
   names (`brightblack`→`bright_black`, `colour196`→`color(196)`, `grey`→`gray`) and uses
   the `"fg on bg"` form.
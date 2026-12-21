# tmux configuration wizard — stack decisions

## Generated theme file + marker'd source block (chosen)

**Chosen:** write `$XDG_CONFIG_HOME/tmux/devstuff-theme.conf`, append one marker'd
`source-file` block to the user's config. Re-running replaces the theme file wholesale and
the block in place; `devstuff remove`-style undo is deleting one block and one file.

**Rejected — own the whole config file:** tmux users frequently carry oh-my-tmux or large
hand-built configs (Sawyer's host has a 2132-line oh-my-tmux `tmux.conf`). Overwriting or
even rewriting those is exactly what the other configurators' "never clobber" rule exists
to prevent, and tmux has no include-guard concept to lean on.

**Rejected — splice settings into the user's file like btop does:** btop's config is a flat
key=value file the wizard can regenerate safely; a tmux config is arbitrary scripting
conditions and loops. The marker'd block is the honest boundary.

## Source block lands in the XDG file when present (measured, not guessed)

tmux 3.6 sources `~/.tmux.conf` **and** `$XDG_CONFIG_HOME/tmux/tmux.conf` when both exist —
home first, XDG last. The block must go in the *last-loaded* file to win conflicts, which
is the XDG file when it exists. The first guess ("tmux prefers XDG and ignores home") was
wrong in a way that happened to pick the same target, but the reasoning is now measured
and recorded in specifications.md.

## Palette families borrowed from starship

The hex values are starship's (catppuccin, nord, gruvbox, tokyo night, dracula, rose pine)
so `devstuff configure starship` and `devstuff configure tmux` can match on one machine.
A test (`test_palette_colours_match_the_starship_families`) pins the shared roles so an
edit to one side fails loudly. The tmux side adds a `bar_fg` role starship does not have.

## Validation via `source-file` on a throwaway server

`tmux -f candidate new-session` proves nothing (silently swallows errors — measured).
`source-file` on a clean `-L` server reports tmux's own reject messages with rc=1, which is
the same authority the user's tmux will use at load time. Socket names are unique per call
because a stale socket file breaks the next start (measured).

## Preview: Rich swatches, no live session

Agreed with Sawyer 2026-12-10. A live hidden session would show tmux's real layout but
needs a pty dance for every keystroke; swatches show the colours (the thing being decided)
and the mock bar/borders/message give the structure. What swatches cannot show is checked
against the real binary at save time instead (FR-8).

## `mouse` always written; other QoL only when chosen

The theme file is the whole truth about the theme, not a diff against tmux defaults — an
omitted `mouse` line would round-trip to the model default and silently flip a user's
choice on re-run. Measured defaults (`mouse off`) make the explicit line meaningful.
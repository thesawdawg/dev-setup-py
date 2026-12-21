"""`devstuff configure tmux` — the tmux look-and-feel and quality-of-life wizard.

tmux is configured by a flat file of `set` commands rather than a structured
format, so this package follows the bat/btop shape: a data model of palettes and
style roles, a renderer that emits `set -g` lines, terminal-rendered swatch
previews, and a validator that asks the real tmux binary whether it accepts the
result (see validate.py — tmux's own config loader silently swallows errors when
a config is passed with `-f`, so the wizard validates by `source-file` on a
throwaway server instead).
"""

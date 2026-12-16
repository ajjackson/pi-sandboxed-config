#!/usr/bin/env sh
set -eu

wid="${1:-}"
[ -n "$wid" ] || exit 0

out=$(
  tmux list-panes -t "$wid" -F "#{pane_dead}|#{pane_current_command}|#{pane_title}" 2>/dev/null |
    awk -F"|" '
      {
        dead = $1
        cmd = $2
        sub(/^[^|]*\|[^|]*\|/, "", $0)
        t = $0

        if (dead == "1" || cmd ~ /^(zsh|bash|fish|sh)$/) next

        sym = ""
        if (index(t, "⚡ π [") == 1) sym = "⚡"
        else if (index(t, "× π [") == 1) sym = "×"
        else if (index(t, "? π [") == 1) sym = "?"
        else if (index(t, "✓ π [") == 1) sym = "✓"
        else if (index(t, "π [") == 1) sym = "π"

        if (sym != "") res = (res == "" ? sym : res "|" sym)
      }
      END { print res }
    '
)

if [ -n "$out" ]; then
  inact=$(printf "%s" "$out" | sed -e "s/×/#[fg=brightred,bold]×#[fg=brightwhite,nobold]/g" -e "s/?/#[bold]?#[nobold]/g")
  act=$(printf "%s" "$out" | sed -e "s/×/#[fg=brightred,bold]×#[fg=blue,nobold]/g" -e "s/?/#[bold]?#[nobold]/g")
  tmux set-option -w -t "$wid" @pi_status "$out" \; \
    set-option -w -t "$wid" @pi_status_inactive "$inact" \; \
    set-option -w -t "$wid" @pi_status_active "$act"
else
  tmux set-option -w -u -t "$wid" @pi_status 2>/dev/null || true
  tmux set-option -w -u -t "$wid" @pi_status_inactive 2>/dev/null || true
  tmux set-option -w -u -t "$wid" @pi_status_active 2>/dev/null || true
fi

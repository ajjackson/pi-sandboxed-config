# tmux Tab Status Indicators

The `container-info` extension publishes agent lifecycle state into the terminal title via `OSC 0` without modifying tmux session or tab names. The displayed states are working, done, error, blocked, and idle.

When multiple `pi` panes share one tmux tab, their state indicators are joined with `|` in pane order.

## Host `tmux.conf` Integration

Running `just install` installs `pi-status` (requires `fish`) to `~/.local/bin/pi-status`. Add the following block to your host `~/.config/tmux/tmux.conf` (or `~/.tmux.conf`). The `-x` guard makes it a silent no-op on machines where `pi-status` is not installed, so it is safe to share in a general dotfiles repo:

```tmux
# Example tab styles (adjust fg=brightwhite / fg=blue below to match your theme)
set -g window-status-style bg=blue,fg=brightwhite
set -g window-status-current-style bg=brightwhite,fg=blue

set -g window-status-format "#I:#{?@pi_status_inactive,#{@pi_status_inactive} ,}#W#{?window_flags,#{window_flags}, }"
set -g window-status-current-format "#I:#{?@pi_status_active,#{@pi_status_active} ,}#W#{?window_flags,#{window_flags}, }"

# Aggregate containerized pi pane statuses per window into @pi_status (requires tmux 3.2+)
set-hook -g pane-title-changed 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
set-hook -g after-kill-pane 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
set-hook -g pane-died 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
set-hook -g pane-exited 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
```

## Nested / Remote tmux Requirements

If you run `pi-launch` inside a nested remote tmux session (for example, over SSH for session persistence), the inner tmux server must forward `#{pane_title}` to the outer SSH PTY.

As `tmux.conf` lines on the remote host:

```tmux
set -g set-titles on
set -g set-titles-string "#{pane_title}"
set -as terminal-features ',*:title'

# Optional: keep the remote tmux session visually invisible
set -g status off
set -g pane-border-status off
```

As tmux CLI `set` flags for headless wrapper scripts:

```bash
tmux new-session -A -s "$session" \; \
  set -g status off \; \
  set -g pane-border-status off \; \
  set -g set-titles on \; \
  set -g set-titles-string "#{pane_title}" \; \
  set -as terminal-features ',*:title'
```

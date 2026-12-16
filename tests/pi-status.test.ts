import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { describe, it } from "node:test";

const scriptPath = resolve(import.meta.dirname, "../bin/pi-status");
const hasFish = spawnSync("fish", ["--version"], { stdio: "ignore" }).status === 0;

function runWithMockTmux(paneLines: string[]): string[] {
  const dir = mkdtempSync(join(tmpdir(), "pi-status-test-"));
  const logFile = join(dir, "tmux-calls.log");
  const panesFile = join(dir, "panes.txt");
  const mockTmux = join(dir, "tmux");

  writeFileSync(panesFile, paneLines.join("\n") + (paneLines.length ? "\n" : ""), "utf8");
  writeFileSync(
    mockTmux,
    `#!/usr/bin/env sh
if [ "$1" = "list-panes" ]; then
  cat "${panesFile}"
  exit 0
fi
printf '%s\\n' "$*" >> "${logFile}"
`,
    "utf8",
  );
  chmodSync(mockTmux, 0o755);

  try {
    execFileSync("fish", ["--no-config", scriptPath, "@4"], {
      env: { ...process.env, PATH: `${dir}:${process.env.PATH ?? ""}`, LC_ALL: "C.UTF-8" },
      encoding: "utf8",
    });
    if (!existsSync(logFile)) return [];
    const content = readFileSync(logFile, "utf8").trim();
    return content ? content.split("\n") : [];
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

describe("pi-status", { skip: hasFish ? false : "fish not installed" }, () => {
  it("combines multiple pi panes in order and skips bare shells and dead panes", () => {
    const calls = runWithMockTmux([
      "0|python3.12|⚡ π [api]",
      "0|zsh|⚡ π [stale-shell]",
      "1|podman|× π [dead-pane]",
      "0|podman|π [web]",
      "0|ssh|? π [remote]",
    ]);

    assert.equal(calls.length, 1);
    assert.equal(
      calls[0],
      "set-option -w -t @4 @pi_status ⚡|π|? ; set-option -w -t @4 @pi_status_inactive ⚡|π|#[bold]?#[nobold] ; set-option -w -t @4 @pi_status_active ⚡|π|#[bold]?#[nobold]",
    );
  });

  it("styles error × as bold brightred for both inactive and active formats", () => {
    const calls = runWithMockTmux(["0|podman|× π [api]", "0|podman|✓ π [web]"]);

    assert.equal(calls.length, 1);
    assert.equal(
      calls[0],
      "set-option -w -t @4 @pi_status ×|✓ ; set-option -w -t @4 @pi_status_inactive #[fg=brightred,bold]×#[fg=brightwhite,nobold]|✓ ; set-option -w -t @4 @pi_status_active #[fg=brightred,bold]×#[fg=blue,nobold]|✓",
    );
  });

  it("unsets window options when no active pi pane remains", () => {
    const calls = runWithMockTmux(["0|zsh|π [stale]", "1|ssh|⚡ π [dead]", "0|nvim|README.md"]);

    assert.deepEqual(calls, [
      "set-option -w -u -t @4 @pi_status",
      "set-option -w -u -t @4 @pi_status_inactive",
      "set-option -w -u -t @4 @pi_status_active",
    ]);
  });
});

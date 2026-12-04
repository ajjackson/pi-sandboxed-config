import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { existsSync } from "node:fs";
import { join } from "node:path";

// Starts the AiiDA daemon of this workbench when a pi process starts, and stops it on quit.
// The first start installs the pixi environment, which can take several minutes.
const STATUS_KEY = "aiida";
const UP_TIMEOUT_MS = 30 * 60 * 1000;
const DOWN_TIMEOUT_MS = 30 * 1000;
const STATUS_TIMEOUT_MS = 60 * 1000;

function lastLine(text: string): string {
  return text.trim().split("\n").pop() ?? "";
}

export default function (pi: ExtensionAPI) {
  let started = false;

  async function startDaemon(ctx: ExtensionContext): Promise<void> {
    ctx.ui.setStatus(STATUS_KEY, "aiida: starting…");
    const result = await pi.exec("pixi", ["run", "--quiet", "up"], { cwd: ctx.cwd, timeout: UP_TIMEOUT_MS });
    if (result.code === 0) {
      ctx.ui.setStatus(STATUS_KEY, "aiida: daemon up");
      return;
    }
    ctx.ui.setStatus(STATUS_KEY, "aiida: start failed");
    ctx.ui.notify(
      `AiiDA workbench start failed (pixi run up, exit ${result.code}): ${lastLine(result.stderr || result.stdout)}. ` +
        "Run `pixi run up` to see the full output, then `/mcp reconnect aiida`.",
      "error",
    );
  }

  pi.on("session_start", async (_event, ctx) => {
    // `pixi run up` is idempotent, so any start reason (startup, resume, reload) may run it
    if (started || !existsSync(join(ctx.cwd, "pixi.toml"))) return;
    started = true;
    // Run in the background so the session does not wait for the environment install
    void startDaemon(ctx);
  });

  pi.on("session_shutdown", async (event, ctx) => {
    if (!started || event.reason !== "quit") return;
    await pi.exec("pixi", ["run", "--quiet", "down"], { cwd: ctx.cwd, timeout: DOWN_TIMEOUT_MS });
  });

  pi.registerCommand("aiida", {
    description: "Show AiiDA workbench status (verdi status)",
    handler: async (_args, ctx) => {
      const result = await pi.exec("pixi", ["run", "--quiet", "status"], { cwd: ctx.cwd, timeout: STATUS_TIMEOUT_MS });
      ctx.ui.notify((result.stdout || result.stderr).trim(), result.code === 0 ? "info" : "warning");
    },
  });
}

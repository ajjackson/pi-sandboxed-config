export type AgentStatus = "idle" | "working" | "blocked" | "done" | "error";

const STATUS_PREFIX: Record<AgentStatus, string> = {
  idle: "",
  working: "⚡ ",
  blocked: "? ",
  done: "✓ ",
  error: "× ",
};

export class TitleStatusTracker {
  private containerName: string;
  private runActive = false;
  private blockedCount = 0;
  private runOutcome: "done" | "error" = "done";
  private restingStatus: "idle" | "done" | "error" = "idle";

  constructor(containerName: string) {
    this.containerName = containerName;
  }

  getStatus(): AgentStatus {
    if (this.blockedCount > 0) return "blocked";
    if (this.runActive) return "working";
    return this.restingStatus;
  }

  formatTitle(): string {
    return `${STATUS_PREFIX[this.getStatus()]}π [${this.containerName}]`;
  }

  onSessionStart(): string {
    this.runActive = false;
    this.blockedCount = 0;
    this.runOutcome = "done";
    this.restingStatus = "idle";
    return this.formatTitle();
  }

  onAgentStart(): string {
    this.runActive = true;
    this.runOutcome = "done";
    return this.formatTitle();
  }

  onMessageEnd(role: string, stopReason?: string): void {
    if (role !== "assistant") return;
    this.runOutcome = stopReason === "error" ? "error" : "done";
  }

  onAgentSettled(aborted?: boolean): string {
    this.runActive = false;
    this.restingStatus = aborted ? "idle" : this.runOutcome;
    return this.formatTitle();
  }

  onPromptStart(): string {
    this.blockedCount += 1;
    return this.formatTitle();
  }

  onPromptEnd(): string {
    this.blockedCount = Math.max(0, this.blockedCount - 1);
    return this.formatTitle();
  }

  onUserInput(): string {
    if (!this.runActive) {
      this.restingStatus = "idle";
    }
    return this.formatTitle();
  }

  onShutdown(): string {
    this.runActive = false;
    this.blockedCount = 0;
    this.runOutcome = "done";
    this.restingStatus = "idle";
    return this.formatTitle();
  }
}

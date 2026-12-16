import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { TitleStatusTracker } from "../extensions/container-info/title-state.ts";

describe("TitleStatusTracker", () => {
  it("transitions idle -> working -> done -> idle on user input", () => {
    const tracker = new TitleStatusTracker("pi-demo");

    assert.equal(tracker.onSessionStart(), "π [pi-demo]");
    assert.equal(tracker.onAgentStart(), "⚡ π [pi-demo]");

    tracker.onMessageEnd("assistant", "stop");
    assert.equal(tracker.onAgentSettled(false), "✓ π [pi-demo]");

    assert.equal(tracker.onUserInput(), "π [pi-demo]");
  });

  it("reports error when last assistant message stops with error and clears on retry or input", () => {
    const tracker = new TitleStatusTracker("pi-demo");

    tracker.onAgentStart();
    tracker.onMessageEnd("assistant", "error");
    assert.equal(tracker.onAgentSettled(false), "× π [pi-demo]");

    // Starting a new run clears previous error
    assert.equal(tracker.onAgentStart(), "⚡ π [pi-demo]");
    tracker.onMessageEnd("assistant", "error");
    // Successful retry in the same run replaces error outcome
    tracker.onMessageEnd("assistant", "stop");
    assert.equal(tracker.onAgentSettled(false), "✓ π [pi-demo]");

    // User input clears resting done state
    assert.equal(tracker.onUserInput(), "π [pi-demo]");
  });

  it("resets to idle when run is aborted", () => {
    const tracker = new TitleStatusTracker("pi-demo");

    tracker.onAgentStart();
    tracker.onMessageEnd("assistant", "error");
    assert.equal(tracker.onAgentSettled(true), "π [pi-demo]");
  });

  it("prioritizes blocked prompt over working/idle and restores prior state", () => {
    const tracker = new TitleStatusTracker("pi-demo");

    assert.equal(tracker.onPromptStart(), "? π [pi-demo]");
    assert.equal(tracker.onPromptEnd(), "π [pi-demo]");

    tracker.onAgentStart();
    assert.equal(tracker.onPromptStart(), "? π [pi-demo]");
    // Nested prompt stays blocked until both close
    assert.equal(tracker.onPromptStart(), "? π [pi-demo]");
    assert.equal(tracker.onPromptEnd(), "? π [pi-demo]");
    assert.equal(tracker.onPromptEnd(), "⚡ π [pi-demo]");
  });

  it("resets resting state on shutdown", () => {
    const tracker = new TitleStatusTracker("pi-demo");

    tracker.onAgentStart();
    tracker.onMessageEnd("assistant", "stop");
    tracker.onAgentSettled(false);
    assert.equal(tracker.formatTitle(), "✓ π [pi-demo]");
    assert.equal(tracker.onShutdown(), "π [pi-demo]");
  });
});

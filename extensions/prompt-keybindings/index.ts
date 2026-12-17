import { CustomEditor, type ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { matchesKey } from "@earendil-works/pi-tui";
import {
  type CursorPosition,
  type EditResult,
  transformWordCase,
  transposeChars,
  transposeWords,
} from "./prompt-ops.ts";

const CTRL_A = "\x01";
const CTRL_E = "\x05";
const ARROW_RIGHT = "\x1b[C";
const ARROW_LEFT = "\x1b[D";

export class PromptKeybindingsEditor extends CustomEditor {
  private moveToCursor(target: CursorPosition): void {
    const maxSteps = 2000;
    let steps = 0;

    while (this.getCursor().line > target.line && steps < maxSteps) {
      super.handleInput(CTRL_A);
      super.handleInput(ARROW_LEFT);
      steps++;
    }

    while (this.getCursor().line < target.line && steps < maxSteps) {
      super.handleInput(CTRL_E);
      super.handleInput(ARROW_RIGHT);
      steps++;
    }

    const lineLen = this.getLines()[target.line]?.length ?? 0;
    const clampedCol = Math.max(0, Math.min(target.col, lineLen));

    if (clampedCol <= lineLen / 2) {
      super.handleInput(CTRL_A);
      while (this.getCursor().col < clampedCol && steps < maxSteps) {
        super.handleInput(ARROW_RIGHT);
        steps++;
      }
    } else {
      super.handleInput(CTRL_E);
      while (this.getCursor().col > clampedCol && steps < maxSteps) {
        super.handleInput(ARROW_LEFT);
        steps++;
      }
    }
  }

  private applyEdit(result: EditResult | null): void {
    if (!result) return;
    this.setText(result.text);
    this.moveToCursor(result.cursor);
  }

  handleInput(data: string): void {
    if (matchesKey(data, "alt+u")) {
      this.applyEdit(transformWordCase(this.getLines(), this.getCursor(), "upcase"));
      return;
    }

    if (matchesKey(data, "alt+c")) {
      this.applyEdit(transformWordCase(this.getLines(), this.getCursor(), "capitalize"));
      return;
    }

    if (matchesKey(data, "alt+l")) {
      this.applyEdit(transformWordCase(this.getLines(), this.getCursor(), "downcase"));
      return;
    }

    if (matchesKey(data, "alt+t")) {
      this.applyEdit(transposeWords(this.getLines(), this.getCursor()));
      return;
    }

    if (matchesKey(data, "ctrl+t")) {
      this.applyEdit(transposeChars(this.getLines(), this.getCursor()));
      return;
    }

    if (matchesKey(data, "alt+<") || matchesKey(data, "alt+shift+,") || data === "\x1b<") {
      this.moveToCursor({ line: 0, col: 0 });
      return;
    }

    if (matchesKey(data, "alt+>") || matchesKey(data, "alt+shift+.") || data === "\x1b>") {
      const lines = this.getLines();
      const lastLine = Math.max(0, lines.length - 1);
      const lastCol = lines[lastLine]?.length ?? 0;
      this.moveToCursor({ line: lastLine, col: lastCol });
      return;
    }

    super.handleInput(data);
  }
}

export default function (pi: ExtensionAPI) {
  pi.on("session_start", (_event, ctx) => {
    ctx.ui.setEditorComponent((tui, theme, keybindings) =>
      new PromptKeybindingsEditor(tui, theme, keybindings),
    );
  });
}

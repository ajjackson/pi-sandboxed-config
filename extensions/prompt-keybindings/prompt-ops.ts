export interface CursorPosition {
  line: number;
  col: number;
}

export interface EditResult {
  text: string;
  cursor: CursorPosition;
}

export type WordCaseMode = "upcase" | "capitalize" | "downcase";

const WORD_CHAR_RE = /[\p{L}\p{N}]/u;

function isWordChar(ch: string): boolean {
  return WORD_CHAR_RE.test(ch);
}

export function cursorToOffset(lines: string[], cursor: CursorPosition): number {
  let offset = 0;
  const targetLine = Math.max(0, Math.min(cursor.line, lines.length - 1));
  for (let i = 0; i < targetLine; i++) {
    offset += lines[i].length + 1;
  }
  const lineLen = lines[targetLine]?.length ?? 0;
  return offset + Math.max(0, Math.min(cursor.col, lineLen));
}

export function offsetToCursor(text: string, offset: number): CursorPosition {
  const clamped = Math.max(0, Math.min(offset, text.length));
  let line = 0;
  let lineStart = 0;
  for (let i = 0; i < clamped; i++) {
    if (text[i] === "\n") {
      line++;
      lineStart = i + 1;
    }
  }
  return { line, col: clamped - lineStart };
}

interface WordSpan {
  start: number;
  end: number;
}

function findWords(text: string): WordSpan[] {
  const words: WordSpan[] = [];
  let i = 0;
  while (i < text.length) {
    if (isWordChar(text[i])) {
      const start = i;
      i++;
      while (i < text.length && isWordChar(text[i])) {
        i++;
      }
      words.push({ start, end: i });
    } else {
      i++;
    }
  }
  return words;
}

export function transformWordCase(
  lines: string[],
  cursor: CursorPosition,
  mode: WordCaseMode,
): EditResult | null {
  const text = lines.join("\n");
  let start = cursorToOffset(lines, cursor);

  while (start < text.length && !isWordChar(text[start])) {
    start++;
  }
  if (start >= text.length) {
    return null;
  }

  let end = start + 1;
  while (end < text.length && isWordChar(text[end])) {
    end++;
  }

  const word = text.slice(start, end);
  let transformed: string;
  switch (mode) {
    case "upcase":
      transformed = word.toUpperCase();
      break;
    case "downcase":
      transformed = word.toLowerCase();
      break;
    case "capitalize": {
      const chars = Array.from(word);
      transformed = chars[0].toUpperCase() + chars.slice(1).join("").toLowerCase();
      break;
    }
  }

  const newText = text.slice(0, start) + transformed + text.slice(end);
  return {
    text: newText,
    cursor: offsetToCursor(newText, start + transformed.length),
  };
}

export function transposeChars(
  lines: string[],
  cursor: CursorPosition,
): EditResult | null {
  const lineIndex = Math.max(0, Math.min(cursor.line, lines.length - 1));
  const lineStr = lines[lineIndex] ?? "";
  if (cursor.col <= 0 || lineStr.length < 2) {
    return null;
  }

  const chars = Array.from(lineStr);
  if (chars.length < 2) {
    return null;
  }

  const atEnd = cursor.col >= lineStr.length;
  const swapIndex = atEnd ? chars.length - 1 : cursor.col;
  if (swapIndex <= 0 || swapIndex >= chars.length) {
    return null;
  }

  const tmp = chars[swapIndex - 1];
  chars[swapIndex - 1] = chars[swapIndex];
  chars[swapIndex] = tmp;

  const updatedLines = [...lines];
  updatedLines[lineIndex] = chars.join("");
  const nextCol = atEnd ? lineStr.length : Math.min(cursor.col + 1, updatedLines[lineIndex].length);

  return {
    text: updatedLines.join("\n"),
    cursor: { line: lineIndex, col: nextCol },
  };
}

export function transposeWords(
  lines: string[],
  cursor: CursorPosition,
): EditResult | null {
  const text = lines.join("\n");
  const words = findWords(text);
  if (words.length < 2) {
    return null;
  }

  const offset = cursorToOffset(lines, cursor);
  let firstIndex = -1;

  if (offset <= words[0].end) {
    firstIndex = 0;
  } else if (offset >= words[words.length - 1].start) {
    firstIndex = words.length - 2;
  } else {
    for (let i = 1; i < words.length; i++) {
      if (offset <= words[i].end) {
        firstIndex = i - 1;
        break;
      }
    }
  }

  if (firstIndex === -1) {
    return null;
  }

  const w1 = words[firstIndex];
  const w2 = words[firstIndex + 1];
  const word1 = text.slice(w1.start, w1.end);
  const sep = text.slice(w1.end, w2.start);
  const word2 = text.slice(w2.start, w2.end);

  const newText = text.slice(0, w1.start) + word2 + sep + word1 + text.slice(w2.end);
  return {
    text: newText,
    cursor: offsetToCursor(newText, w2.end),
  };
}

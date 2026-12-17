import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  transformWordCase,
  transposeChars,
  transposeWords,
} from "../extensions/prompt-keybindings/prompt-ops.ts";

describe("transformWordCase", () => {
  it("upcases word from start (M-u)", () => {
    const res = transformWordCase(["hello world"], { line: 0, col: 0 }, "upcase");
    assert.deepEqual(res, { text: "HELLO world", cursor: { line: 0, col: 5 } });
  });

  it("upcases remainder of word from middle (M-u)", () => {
    const res = transformWordCase(["hello world"], { line: 0, col: 2 }, "upcase");
    assert.deepEqual(res, { text: "heLLO world", cursor: { line: 0, col: 5 } });
  });

  it("skips leading whitespace before upcasing (M-u)", () => {
    const res = transformWordCase(["hello   world"], { line: 0, col: 5 }, "upcase");
    assert.deepEqual(res, { text: "hello   WORLD", cursor: { line: 0, col: 13 } });
  });

  it("returns null when no word follows cursor (M-u)", () => {
    const res = transformWordCase(["hello   "], { line: 0, col: 5 }, "upcase");
    assert.equal(res, null);
  });

  it("capitalizes lowercase word (M-c)", () => {
    const res = transformWordCase(["hello world"], { line: 0, col: 0 }, "capitalize");
    assert.deepEqual(res, { text: "Hello world", cursor: { line: 0, col: 5 } });
  });

  it("capitalizes mixed-case word (M-c)", () => {
    const res = transformWordCase(["hELLO world"], { line: 0, col: 0 }, "capitalize");
    assert.deepEqual(res, { text: "Hello world", cursor: { line: 0, col: 5 } });
  });

  it("downcases uppercase word (M-l)", () => {
    const res = transformWordCase(["HELLO world"], { line: 0, col: 0 }, "downcase");
    assert.deepEqual(res, { text: "hello world", cursor: { line: 0, col: 5 } });
  });

  it("crosses line boundaries when searching for next word", () => {
    const res = transformWordCase(["hello ", "world"], { line: 0, col: 5 }, "upcase");
    assert.deepEqual(res, { text: "hello \nWORLD", cursor: { line: 1, col: 5 } });
  });
});

describe("transposeChars", () => {
  it("swaps characters around cursor in middle of word (C-t)", () => {
    const res = transposeChars(["teh"], { line: 0, col: 2 });
    assert.deepEqual(res, { text: "the", cursor: { line: 0, col: 3 } });
  });

  it("swaps last two characters when cursor is at end of line (C-t)", () => {
    const res = transposeChars(["teh"], { line: 0, col: 3 });
    assert.deepEqual(res, { text: "the", cursor: { line: 0, col: 3 } });
  });

  it("returns null at column 0 or on lines shorter than two characters", () => {
    assert.equal(transposeChars(["teh"], { line: 0, col: 0 }), null);
    assert.equal(transposeChars(["a"], { line: 0, col: 1 }), null);
    assert.equal(transposeChars([""], { line: 0, col: 0 }), null);
  });

  it("operates on the active line in multi-line prompts", () => {
    const res = transposeChars(["first", "teh"], { line: 1, col: 2 });
    assert.deepEqual(res, { text: "first\nthe", cursor: { line: 1, col: 3 } });
  });
});

describe("transposeWords", () => {
  it("swaps words when cursor is between them (M-t)", () => {
    const res = transposeWords(["foo bar baz"], { line: 0, col: 3 });
    assert.deepEqual(res, { text: "bar foo baz", cursor: { line: 0, col: 7 } });
  });

  it("swaps current word with following word when cursor is inside first word (M-t)", () => {
    const res = transposeWords(["foo bar"], { line: 0, col: 1 });
    assert.deepEqual(res, { text: "bar foo", cursor: { line: 0, col: 7 } });
  });

  it("swaps previous and current word when cursor is at start of second word (M-b then M-t)", () => {
    const res = transposeWords(["foo bar"], { line: 0, col: 4 });
    assert.deepEqual(res, { text: "bar foo", cursor: { line: 0, col: 7 } });
  });

  it("swaps last two words when cursor is at or after the last word (M-t)", () => {
    const res = transposeWords(["foo bar baz"], { line: 0, col: 8 });
    assert.deepEqual(res, { text: "foo baz bar", cursor: { line: 0, col: 11 } });
  });

  it("returns null when fewer than two words exist", () => {
    assert.equal(transposeWords(["foo"], { line: 0, col: 1 }), null);
    assert.equal(transposeWords(["   "], { line: 0, col: 1 }), null);
  });

  it("preserves multi-line separators when transposing across lines", () => {
    const res = transposeWords(["foo", "bar"], { line: 0, col: 3 });
    assert.deepEqual(res, { text: "bar\nfoo", cursor: { line: 1, col: 3 } });
  });
});

import { describe, expect, it } from "vitest";
import { parseSSE } from "../api/stream";
import { citeify, formatBytes, relevance } from "./citations";

describe("parseSSE", () => {
  it("parses complete events and ignores heartbeat comments", () => {
    const { events, rest } = parseSSE(
      'event: meta\ndata: {"conversation_id":"c1","title":"T","is_new":true}\n\n: ping\n\nevent: token\ndata: {"text":"Hi"}\n\n',
    );
    expect(events).toEqual([
      { type: "meta", conversation_id: "c1", title: "T", is_new: true },
      { type: "token", text: "Hi" },
    ]);
    expect(rest).toBe("");
  });

  it("keeps a partial event in the remainder until the rest arrives", () => {
    const first = parseSSE('event: token\ndata: {"text":"He');
    expect(first.events).toEqual([]);
    const second = parseSSE(first.rest + 'llo"}\n\n');
    expect(second.events).toEqual([{ type: "token", text: "Hello" }]);
  });

  it("handles CRLF line endings and skips malformed JSON", () => {
    const { events } = parseSSE('event: token\r\ndata: {bad\r\n\r\nevent: token\r\ndata: {"text":"ok"}\r\n\r\n');
    expect(events).toEqual([{ type: "token", text: "ok" }]);
  });
});

describe("citeify", () => {
  it("links valid citations, including lists", () => {
    expect(citeify("Uses SQLite [1] and SQLAlchemy [2, 3].", 3)).toBe(
      "Uses SQLite [1](#cite-1) and SQLAlchemy [2](#cite-2)[3](#cite-3).",
    );
  });
  it("leaves out-of-range citations as plain text", () => {
    expect(citeify("Made up [9].", 2)).toBe("Made up [9].");
    expect(citeify("Zero [0].", 2)).toBe("Zero [0].");
  });
  it("does not touch existing markdown links", () => {
    expect(citeify("[1](http://x.y)", 2)).toBe("[1](http://x.y)");
  });
});

describe("helpers", () => {
  it("relevance maps distance to a clamped percentage", () => {
    expect(relevance(0.17)).toBe(83);
    expect(relevance(1.4)).toBe(0);
    expect(relevance(-0.2)).toBe(100);
  });
  it("formats bytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });
});

import { conversationToMarkdown, safeFilename } from "./export";
import type { Message } from "../types";

describe("export", () => {
  const base: Pick<Message, "sources" | "refused" | "status" | "feedback"> = { sources: [], refused: false, status: "complete", feedback: null };
  it("renders questions, answers and sources", () => {
    const msgs: Message[] = [
      { ...base, id: 1, role: "user", content: "What DB?" },
      { ...base, id: 2, role: "assistant", content: "SQLite [1].",
        sources: [{ n: 1, doc_id: "d", filename: "a.pdf", page: 5, distance: 0.2, snippet: "" }] },
    ];
    const md = conversationToMarkdown("My chat", msgs, new Date("2026-01-02T03:04:05Z"));
    expect(md).toContain("# My chat");
    expect(md).toContain("## Q: What DB?");
    expect(md).toContain("- [1] a.pdf, page 5");
    expect(md).toContain("2026-01-02 03:04 UTC");
  });
  it("makes safe filenames", () => {
    expect(safeFilename("What's in ../../etc?")).toBe("Whats-in-etc.md");
    expect(safeFilename("???")).toBe("conversation.md");
  });
});

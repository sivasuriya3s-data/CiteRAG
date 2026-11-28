import type { Message } from "../types";

/** Render a conversation as Markdown, keeping the citations so the export stays verifiable. */
export function conversationToMarkdown(title: string, messages: Message[], exportedAt = new Date()): string {
  const out = [`# ${title}`, `_Exported ${exportedAt.toISOString().slice(0, 16).replace("T", " ")} UTC_`, ""];
  for (const m of messages) {
    if (m.role === "user") { out.push(`## Q: ${m.content.replace(/\n+/g, " ")}`, ""); continue; }
    out.push(m.content || "_(no answer)_", "");
    if (m.sources.length) {
      out.push("**Sources**", ...m.sources.map((s) => `- [${s.n}] ${s.filename}, page ${s.page}`), "");
    }
  }
  return out.join("\n");
}

export function safeFilename(title: string): string {
  return (title.replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-").slice(0, 60) || "conversation") + ".md";
}

export function downloadText(filename: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

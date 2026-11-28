import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { useChat } from "../hooks";
import type { PublicConfig } from "../types";
import { conversationToMarkdown, downloadText, safeFilename } from "../lib/export";
import { MessageView } from "./MessageView";

type Chat = ReturnType<typeof useChat>;

const SUGGESTIONS = ["Summarize this document in five bullet points.", "What are the key requirements mentioned?", "List any numbers, dates or deadlines."];

interface ChatProps {
  chat: Chat; config?: PublicConfig; onMenu: () => void; onDocs: () => void;
  scope: string[]; scopeNames: string[]; onClearScope: () => void; title: string;
}

export function ChatView({ chat, config, onMenu, onDocs, scope, scopeNames, onClearScope, title }: ChatProps) {
  const { messages, streaming, loading, send, stop, rate } = chat;
  const [text, setText] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);                 // auto-scroll only while the user is at the bottom
  const box = useRef<HTMLTextAreaElement>(null);
  const docs = useQuery({ queryKey: ["documents"], queryFn: api.documents });
  const ready = docs.data?.filter((d) => d.status === "ready").length ?? 0;
  const max = config?.max_question_chars ?? 2000;

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  useEffect(() => { if (!streaming) box.current?.focus(); }, [streaming, chat.conversationId]);

  function submit(q = text) {
    const question = q.trim();
    if (!question || streaming || question.length > max) return;
    setText("");
    stick.current = true;
    void send(question, scope);
  }
  const onKey = (e: KeyboardEvent) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } };
  const lastUser = [...messages].reverse().find((m) => m.role === "user");

  return (
    <main className="chat">
      <header className="topbar">
        <button className="icon-btn mobile-only" onClick={onMenu} aria-label="Open menu">☰</button>
        <div className="topbar-title">Ask your documents</div>
        {messages.length > 0 && !streaming && (
          <button className="btn ghost small" onClick={() => downloadText(safeFilename(title), conversationToMarkdown(title, messages))}
            title="Download this conversation, with sources, as Markdown">Export</button>
        )}
        <button className="btn ghost small" onClick={onDocs}>Documents{ready ? ` (${ready})` : ""}</button>
      </header>

      <div className="scroll" ref={scroller} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
        <div className="thread" role="log" aria-label="Conversation">
          {loading && <div className="muted center pad">Loading conversation…</div>}
          {!loading && messages.length === 0 && (
            <div className="empty">
              <h2>{ready ? "What would you like to know?" : "Add a document to begin"}</h2>
              <p className="muted">{ready
                ? "Answers are drawn only from your documents, with the source page cited. If the answer isn't there, you'll be told."
                : "Upload a PDF in the Knowledge base panel. It's indexed in the background, usually within a few seconds."}</p>
              {ready > 0 && <div className="chips">{SUGGESTIONS.map((s) => <button key={s} className="chip" onClick={() => submit(s)}>{s}</button>)}</div>}
            </div>
          )}
          {messages.map((m, i) => (
            <MessageView key={m.id} m={m} isLast={i === messages.length - 1} onRate={(id, v) => void rate(id, v)}
              onRetry={lastUser && !streaming ? () => submit(lastUser.content) : undefined}
              onRegenerate={lastUser && !streaming ? () => submit(lastUser.content) : undefined} />
          ))}
        </div>
      </div>

      <div className="composer-wrap">
        {scope.length > 0 && (
          <div className="scope-chip">
            <span title={scopeNames.join(", ")}>🔎 Searching {scope.length === 1 ? scopeNames[0] : `${scope.length} selected documents`}</span>
            <button className="icon-btn" onClick={onClearScope} aria-label="Search all documents again">×</button>
          </div>
        )}
        <div className="composer">
          <textarea ref={box} rows={1} value={text} placeholder={ready ? "Ask a question about your documents…" : "Upload a document first…"}
            aria-label="Your question" maxLength={max + 200}
            onChange={(e) => { setText(e.target.value); e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 180) + "px"; }}
            onKeyDown={onKey} />
          {streaming
            ? <button className="btn danger" onClick={stop} aria-label="Stop generating">■ Stop</button>
            : <button className="btn primary" onClick={() => submit()} disabled={!text.trim() || text.length > max} aria-label="Send">Send</button>}
        </div>
        <div className="hint muted small">
          <span>Enter to send · Shift+Enter for a new line</span>
          {text.length > max * 0.8 && <span className={text.length > max ? "over" : ""}>{text.length}/{max}</span>}
        </div>
      </div>
    </main>
  );
}

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./api/client";
import { streamChat } from "./api/stream";
import type { ChatEvent, Message } from "./types";

/* ------------------------------------------------------------------ toasts */
interface Toast { id: number; kind: "error" | "success" | "info"; text: string }
const ToastCtx = createContext<(kind: Toast["kind"], text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-3), { id, kind, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 7000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            {t.text}
            <button aria-label="Dismiss" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))}>×</button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const errText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong.");

/* ------------------------------------------------------------------ chat state */
const blank = (role: Message["role"], content: string, status: Message["status"]): Message => ({
  id: `${role[0]}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
  role, content, sources: [], refused: false, status, feedback: null,
});

/**
 * Owns the visible conversation: loads history, sends a question, applies streamed events,
 * supports Stop, and keeps working if the user switches conversations mid-stream.
 */
export function useChat() {
  const qc = useQueryClient();
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [loading, setLoading] = useState(false);
  const idRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const toast = useToast();

  const setConv = (id: string | null) => { idRef.current = id; setConversationId(id); };

  const open = useCallback(async (id: string | null) => {
    abortRef.current?.abort();
    if (!id) { setConv(null); setMessages([]); return; }
    setLoading(true);
    try {
      const conv = await api.conversation(id);
      setConv(id);
      setMessages(conv.messages.map((m) => ({ ...m, status: m.status as Message["status"] })));
    } catch (e) {
      toast("error", errText(e));
    } finally { setLoading(false); }
  }, [toast]);

  const send = useCallback(async (question: string, docIds?: string[]) => {
    const user = blank("user", question, "complete");
    const bot = blank("assistant", "", "streaming");
    let botId: Message["id"] = bot.id;
    const patch = (fn: (m: Message) => Message) => setMessages((ms) => ms.map((m) => (m.id === botId ? fn(m) : m)));
    setMessages((ms) => [...ms, user, bot]);
    setStreaming(true);
    const ctl = new AbortController();
    abortRef.current = ctl;

    const onEvent = (ev: ChatEvent) => {
      switch (ev.type) {
        case "meta": setConv(ev.conversation_id); break;
        case "sources": patch((m) => ({ ...m, sources: ev.sources })); break;
        case "token": patch((m) => ({ ...m, content: m.content + ev.text })); break;
        case "done": {
          const old = botId;
          if (ev.message_id != null) botId = ev.message_id;
          setMessages((ms) => ms.map((m) => (m.id === old ? { ...m, id: botId, status: "complete", refused: ev.refused } : m)));
          break;
        }
        case "error": patch((m) => ({ ...m, status: "error", error: ev.message })); break;
      }
    };

    try {
      await streamChat({ question, conversation_id: idRef.current, doc_ids: docIds?.length ? docIds : undefined }, onEvent, ctl.signal);
      patch((m) => (m.status === "streaming" ? { ...m, status: "error", error: "The connection ended before the answer finished." } : m));
    } catch (e) {
      if ((e as Error).name === "AbortError") patch((m) => ({ ...m, status: "cancelled" }));
      else patch((m) => ({ ...m, status: "error", error: errText(e) }));
    } finally {
      if (abortRef.current === ctl) { abortRef.current = null; setStreaming(false); }
      qc.invalidateQueries({ queryKey: ["conversations"] });
    }
  }, [qc]);

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const rate = useCallback(async (id: number, value: 1 | -1 | null) => {
    const prev = messages.find((m) => m.id === id)?.feedback ?? null;
    const next = prev === value ? null : value;
    setMessages((ms) => ms.map((m) => (m.id === id ? { ...m, feedback: next } : m)));   // optimistic
    try { await api.feedback(id, next ?? 0); }
    catch (e) {
      setMessages((ms) => ms.map((m) => (m.id === id ? { ...m, feedback: prev } : m)));  // roll back
      toast("error", errText(e));
    }
  }, [messages, toast]);

  useEffect(() => () => abortRef.current?.abort(), []);
  return { conversationId, messages, streaming, loading, open, send, stop, rate };
}

/* ------------------------------------------------------------------ theme */
export type Theme = "system" | "light" | "dark";

/** Persisted light/dark/system preference, applied as <html data-theme>. "system" follows the OS. */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    try { return (localStorage.getItem("theme") as Theme) || "system"; } catch { return "system"; }
  });
  useEffect(() => {
    const root = document.documentElement;
    if (theme === "system") root.removeAttribute("data-theme"); else root.setAttribute("data-theme", theme);
    try { localStorage.setItem("theme", theme); } catch { /* storage blocked: preference just won't persist */ }
  }, [theme]);
  const cycle = useCallback(() => setTheme((t) => (t === "system" ? "light" : t === "light" ? "dark" : "system")), []);
  return { theme, cycle };
}

import type { ChatEvent } from "../types";
import { ApiError, AUTH_EXPIRED, CSRF_HEADERS, toApiError } from "./client";

/**
 * Parse as many complete Server-Sent Events as `buffer` contains.
 * An event ends at a blank line. Lines starting with ":" are comments (our heartbeats) and are ignored.
 * Returns the parsed events plus the unconsumed remainder (an event cut off mid-chunk).
 */
export function parseSSE(buffer: string): { events: ChatEvent[]; rest: string } {
  const events: ChatEvent[] = [];
  const blocks = buffer.replace(/\r\n/g, "\n").split("\n\n");
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let name = "";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (!name || data.length === 0) continue;
    try {
      events.push({ type: name, ...JSON.parse(data.join("\n")) } as ChatEvent);
    } catch { /* ignore a malformed event rather than killing the whole stream */ }
  }
  return { events, rest };
}

/**
 * POST a question and invoke `onEvent` for each event as it arrives.
 * (EventSource can't POST, so we read the response body stream directly.)
 * Resolves when the stream ends; rejects with ApiError for HTTP-level failures. Abort via `signal`.
 */
export async function streamChat(
  body: { question: string; conversation_id: string | null; doc_ids?: string[] },
  onEvent: (e: ChatEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch("/api/chat/stream", {
      method: "POST", credentials: "same-origin", signal,
      headers: { ...CSRF_HEADERS, "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network", "Can't reach the server. Check your connection.");
  }
  if (!res.ok || !res.body) {
    if (res.status === 401) window.dispatchEvent(new Event(AUTH_EXPIRED));
    throw await toApiError(res);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parsed = parseSSE(buffer);
    buffer = parsed.rest;
    parsed.events.forEach(onEvent);
  }
}

export interface User { id: string; email: string; role: "user" | "admin"; is_active?: boolean }

export type DocStatus = "pending" | "processing" | "ready" | "failed";
export interface Doc {
  id: string; filename: string; size_bytes: number; status: DocStatus;
  error: string | null; pages: number; chunks: number; created_at: string;
}

export interface Conversation { id: string; title: string; created_at: string; updated_at: string }

export interface Source {
  n: number; doc_id: string; filename: string; page: number; distance: number; snippet: string;
}

export interface Message {
  /** Server id once persisted; a client-generated string key while streaming. */
  id: number | string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  refused: boolean;
  status: "complete" | "cancelled" | "error" | "streaming";
  feedback: 1 | -1 | null;
  error?: string;
}

export interface PublicConfig { max_upload_mb: number; max_question_chars: number; llm_model: string; embed_model: string }

/** Events sent by POST /api/chat/stream */
export type ChatEvent =
  | { type: "meta"; conversation_id: string; title: string; is_new: boolean }
  | { type: "sources"; sources: Source[] }
  | { type: "token"; text: string }
  | { type: "done"; message_id: number | null; refused: boolean; latency_ms: number }
  | { type: "error"; code: string; message: string };

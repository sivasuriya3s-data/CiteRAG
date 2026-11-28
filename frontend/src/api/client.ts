import type { Conversation, Doc, Message, PublicConfig, User } from "../types";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId?: string) {
    super(message);
  }
}

export const AUTH_EXPIRED = "auth:expired";

/** Build an ApiError from a failed response, using the server's single error shape. */
export async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body = await res.json();
    const e = body?.error;
    if (e) return new ApiError(res.status, e.code, e.message, e.request_id);
  } catch { /* not JSON (e.g. a proxy error page) */ }
  const msg = res.status >= 500 ? "The server is unavailable. Please try again." : `Request failed (${res.status}).`;
  return new ApiError(res.status, "http_error", msg);
}

export const CSRF_HEADERS = { "X-Requested-With": "fetch" } as const;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      credentials: "same-origin",
      ...init,
      headers: { ...CSRF_HEADERS, ...(init.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
  } catch {
    throw new ApiError(0, "network", "Can't reach the server. Check your connection.");
  }
  if (!res.ok) {
    const err = await toApiError(res);
    // A 401 from /auth/* is a normal "not signed in" answer, not an expired session. Dispatching here would
    // clear the query cache while /auth/me is still in flight and leave the app stuck on "Loading…".
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event(AUTH_EXPIRED));
    throw err;
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

const json = (body: unknown) => ({ body: JSON.stringify(body) });

export const api = {
  login: (email: string, password: string) => request<User>("/auth/login", { method: "POST", ...json({ email, password }) }),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  me: () => request<User>("/auth/me"),
  config: () => request<PublicConfig>("/config"),

  users: () => request<User[]>("/admin/users"),
  createUser: (email: string, password: string, role: "user" | "admin") =>
    request<User>("/admin/users", { method: "POST", ...json({ email, password, role }) }),
  setUserActive: (id: string, active: boolean) =>
    request<void>(`/admin/users/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),

  documents: () => request<Doc[]>("/documents"),
  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Doc>("/documents", { method: "POST", body: form });
  },
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  documentFileUrl: (id: string, page?: number) => `/api/documents/${id}/file${page ? `#page=${page}` : ""}`,

  conversations: () => request<Conversation[]>("/conversations"),
  conversation: (id: string) => request<Conversation & { messages: Message[] }>(`/conversations/${id}`),
  renameConversation: (id: string, title: string) => request<Conversation>(`/conversations/${id}`, { method: "PATCH", ...json({ title }) }),
  deleteConversation: (id: string) => request<void>(`/conversations/${id}`, { method: "DELETE" }),
  feedback: (messageId: number, value: -1 | 0 | 1) => request<void>(`/messages/${messageId}/feedback`, { method: "POST", ...json({ value }) }),
};

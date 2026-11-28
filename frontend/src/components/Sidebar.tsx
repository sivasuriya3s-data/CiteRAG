import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { errText, useToast, type Theme } from "../hooks";
import { timeAgo } from "../lib/citations";
import type { User } from "../types";

interface Props {
  user: User; activeId: string | null; onSelect: (id: string | null) => void;
  onLogout: () => void; open: boolean; onClose: () => void;
  theme: Theme; onTheme: () => void; onUsers: () => void;
}

const THEME_ICON: Record<Theme, string> = { system: "🖥", light: "☀️", dark: "🌙" };

export function Sidebar({ user, activeId, onSelect, onLogout, open, onClose, theme, onTheme, onUsers }: Props) {
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const list = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (list.data ?? []).filter((c) => !q || c.title.toLowerCase().includes(q));
  }, [list.data, search]);

  const remove = useMutation({
    mutationFn: api.deleteConversation,
    onSuccess: (_, id) => { qc.invalidateQueries({ queryKey: ["conversations"] }); if (id === activeId) onSelect(null); },
    onError: (e) => toast("error", errText(e)),
  });
  const rename = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => api.renameConversation(id, title),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["conversations"] }),
    onError: (e) => toast("error", errText(e)),
  });

  function commit(id: string, original: string) {
    const title = draft.trim();
    setEditing(null);
    if (title && title !== original) rename.mutate({ id, title });
  }

  return (
    <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Conversations">
      <div className="brand">
        <span className="brand-mark" aria-hidden>
          <svg width="22" height="22" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="currentColor" /><path d="M9 9h10l4 4v10H9z" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinejoin="round" /></svg>
        </span>
        Document Q&amp;A
        <button className="icon-btn mobile-only" onClick={onClose} aria-label="Close menu">×</button>
      </div>
      <button className="btn primary block" onClick={() => { onSelect(null); onClose(); }}>+ New chat</button>
      <input type="search" className="search" placeholder="Search conversations…" aria-label="Search conversations"
        value={search} onChange={(e) => setSearch(e.target.value)} />

      <nav className="convs">
        {list.isLoading && <div className="skeleton-list">{[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}</div>}
        {list.isError && <div className="muted small pad">Couldn't load conversations. <button className="link" onClick={() => list.refetch()}>Retry</button></div>}
        {list.data?.length === 0 && <div className="muted small pad">No conversations yet.</div>}
        {list.data && list.data.length > 0 && shown.length === 0 && <div className="muted small pad">No matches for “{search}”.</div>}
        {shown.map((c) => (
          <div key={c.id} className={`conv ${c.id === activeId ? "active" : ""}`}>
            {editing === c.id ? (
              <input className="conv-edit" autoFocus value={draft} maxLength={200} aria-label="Conversation title"
                onChange={(e) => setDraft(e.target.value)} onBlur={() => commit(c.id, c.title)}
                onKeyDown={(e) => { if (e.key === "Enter") commit(c.id, c.title); if (e.key === "Escape") setEditing(null); }} />
            ) : (
              <button className="conv-main" onClick={() => { onSelect(c.id); onClose(); }}
                onDoubleClick={() => { setEditing(c.id); setDraft(c.title); }} title="Double-click to rename">
                <span className="conv-title">{c.title}</span>
                <span className="conv-time">{timeAgo(c.updated_at)}</span>
              </button>
            )}
            <button className="icon-btn conv-del" aria-label={`Delete conversation ${c.title}`}
              onClick={() => { if (window.confirm("Delete this conversation?")) remove.mutate(c.id); }}>🗑</button>
          </div>
        ))}
      </nav>

      {user.role === "admin" && <button className="btn ghost small block" onClick={() => { onUsers(); onClose(); }}>👥 Manage users</button>}
      <div className="account">
        <div className="avatar" aria-hidden>{user.email[0].toUpperCase()}</div>
        <div className="user-info"><div className="user-email" title={user.email}>{user.email}</div><div className="muted small">{user.role}</div></div>
        <button className="icon-btn" onClick={onTheme} aria-label={`Theme: ${theme}. Click to change`} title={`Theme: ${theme}`}>{THEME_ICON[theme]}</button>
        <button className="btn ghost small" onClick={onLogout}>Sign out</button>
      </div>
    </aside>
  );
}

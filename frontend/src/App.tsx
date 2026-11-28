import { useEffect, useState } from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api, ApiError, AUTH_EXPIRED } from "./api/client";
import { ChatView } from "./components/Chat";
import { DocumentsPanel } from "./components/DocumentsPanel";
import { Login } from "./components/Login";
import { Sidebar } from "./components/Sidebar";
import { UsersModal } from "./components/UsersModal";
import { useChat, useTheme, useToast, type Theme } from "./hooks";
import type { User } from "./types";

/**
 * Drop all signed-in state. Order matters: set `me` to null FIRST (the mounted observer is watching that
 * entry, so the app re-renders to the login screen), and only then remove every other cached query.
 * Calling queryClient.clear() would detach the observer and leave the UI stuck on the old screen.
 */
function signOutLocally(qc: QueryClient) {
  qc.setQueryData(["me"], null);
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
}

export default function App() {
  const qc = useQueryClient();
  const toast = useToast();
  const { theme, cycle } = useTheme();   // applied app-wide, including the login screen

  // `null` data = signed out. A 401 is a normal state here, not an error.
  const me = useQuery<User | null>({
    queryKey: ["me"],
    queryFn: async () => {
      try { return await api.me(); }
      catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e; }
    },
    retry: 1, staleTime: Infinity,
  });

  // Any request that comes back 401 (expired session) drops us to the login screen and clears cached data.
  useEffect(() => {
    const onExpired = () => signOutLocally(qc);
    window.addEventListener(AUTH_EXPIRED, onExpired);
    return () => window.removeEventListener(AUTH_EXPIRED, onExpired);
  }, [qc]);

  if (me.isLoading) return <div className="splash" role="status">Loading…</div>;
  if (me.isError) return (
    <div className="splash"><p>Can't reach the server.</p><button className="btn primary" onClick={() => me.refetch()}>Retry</button></div>
  );
  if (!me.data) return <Login />;

  return <Workspace user={me.data} theme={theme} onTheme={cycle} onLogout={async () => {
    try { await api.logout(); } catch (e) { toast("error", e instanceof ApiError ? e.message : "Sign-out failed"); }
    signOutLocally(qc);
  }} />;
}

function Workspace({ user, onLogout, theme, onTheme }: { user: User; onLogout: () => void; theme: Theme; onTheme: () => void }) {
  const chat = useChat();
  const config = useQuery({ queryKey: ["config"], queryFn: api.config, staleTime: Infinity });
  const docs = useQuery({ queryKey: ["documents"], queryFn: api.documents });
  const convs = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
  const [navOpen, setNavOpen] = useState(false);
  const [docsOpen, setDocsOpen] = useState(false);
  const [usersOpen, setUsersOpen] = useState(false);
  const [scope, setScope] = useState<string[]>([]);

  // Drop selections whose document was deleted or isn't ready, so we never send stale ids.
  const ready = docs.data?.filter((d) => d.status === "ready") ?? [];
  const activeScope = scope.filter((id) => ready.some((d) => d.id === id));
  const scopeNames = activeScope.map((id) => ready.find((d) => d.id === id)?.filename ?? "");
  const title = convs.data?.find((c) => c.id === chat.conversationId)?.title ?? "Conversation";

  return (
    <div className="app">
      <Sidebar user={user} activeId={chat.conversationId} onSelect={(id) => void chat.open(id)}
        onLogout={onLogout} open={navOpen} onClose={() => setNavOpen(false)}
        theme={theme} onTheme={onTheme} onUsers={() => setUsersOpen(true)} />
      <ChatView chat={chat} config={config.data} onMenu={() => setNavOpen(true)} onDocs={() => setDocsOpen((v) => !v)}
        scope={activeScope} scopeNames={scopeNames} onClearScope={() => setScope([])} title={title} />
      <DocumentsPanel config={config.data} open={docsOpen} onClose={() => setDocsOpen(false)} scope={activeScope} onScope={setScope} />
      {usersOpen && <UsersModal me={user} onClose={() => setUsersOpen(false)} />}
      {(navOpen || docsOpen) && <div className="scrim" onClick={() => { setNavOpen(false); setDocsOpen(false); }} />}
    </div>
  );
}

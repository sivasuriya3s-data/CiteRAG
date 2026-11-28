import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { errText, useToast } from "../hooks";
import type { User } from "../types";

/** Admin-only: list users, add a user, deactivate/reactivate. The server enforces the admin role. */
export function UsersModal({ me, onClose }: { me: User; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const users = useQuery({ queryKey: ["users"], queryFn: api.users });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"user" | "admin">("user");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const create = useMutation({
    mutationFn: () => api.createUser(email, password, role),
    onSuccess: () => { toast("success", `Created ${email}`); setEmail(""); setPassword(""); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e) => toast("error", errText(e)),
  });
  const toggle = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) => api.setUserActive(id, active),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
    onError: (e) => toast("error", errText(e)),
  });

  const submit = (e: FormEvent) => { e.preventDefault(); create.mutate(); };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal card" role="dialog" aria-modal="true" aria-labelledby="users-title" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head"><h2 id="users-title">Users</h2><button className="icon-btn" onClick={onClose} aria-label="Close">×</button></div>

        <form className="user-form" onSubmit={submit}>
          <input type="email" required placeholder="email@company.com" aria-label="New user email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <input type="password" required minLength={12} placeholder="Password (12+ characters)" aria-label="New user password" autoComplete="new-password"
            value={password} onChange={(e) => setPassword(e.target.value)} />
          <select value={role} onChange={(e) => setRole(e.target.value as "user" | "admin")} aria-label="Role">
            <option value="user">User</option><option value="admin">Admin</option>
          </select>
          <button className="btn primary" disabled={create.isPending || !email || password.length < 12}>{create.isPending ? "Adding…" : "Add user"}</button>
        </form>

        {users.isLoading && <div className="skeleton tall" />}
        {users.isError && <div className="form-error">Couldn't load users. {errText(users.error)}</div>}
        <ul className="userlist">
          {users.data?.map((u) => (
            <li key={u.id} className={u.is_active === false ? "inactive" : ""}>
              <div className="avatar small" aria-hidden>{u.email[0].toUpperCase()}</div>
              <div className="user-info"><div className="user-email">{u.email}{u.id === me.id && " (you)"}</div><div className="muted small">{u.role}{u.is_active === false && " · deactivated"}</div></div>
              {u.id !== me.id && (
                <button className="btn ghost small" disabled={toggle.isPending}
                  onClick={() => toggle.mutate({ id: u.id, active: u.is_active === false })}>
                  {u.is_active === false ? "Reactivate" : "Deactivate"}
                </button>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

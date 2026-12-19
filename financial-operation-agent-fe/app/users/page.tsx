"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { UsersIcon } from "@heroicons/react/24/outline";
import Sidebar from "../../components/Sidebar";
import { apiFetch, type ManagedUser, type Role } from "../../lib/api";
import { ROLE_LABELS } from "../../lib/cases";
import { useSession } from "../../lib/useSession";

export default function UsersPage() {
  const user = useSession();
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    apiFetch<ManagedUser[]>("/users")
      .then(setUsers)
      .catch((err) => setError(err instanceof Error ? err.message : "Không thể tải người dùng."));
  }, []);

  useEffect(() => {
    if (user?.role === "admin") load();
  }, [user, load]);

  const update = async (id: number, change: Partial<Pick<ManagedUser, "role" | "is_active">>) => {
    setError("");
    try {
      const saved = await apiFetch<ManagedUser>(`/users/${id}`, { method: "PATCH", body: JSON.stringify(change) });
      setUsers((all) => all.map((u) => (u.id === saved.id ? saved : u)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật.");
    }
  };

  return (
    <main>
      <Sidebar active="users" user={user} />
      <section className="workspace">
        <header>
          <div>
            <p className="eyebrow">ADMIN / USERS</p>
            <h1>Users &amp; roles</h1>
            <p className="sub">Gán vai trò approver, analyst, compliance và khoá tài khoản.</p>
          </div>
          <Link className="secondary" href="/">
            ← Back to workspace
          </Link>
        </header>
        {user && user.role !== "admin" ? (
          <p className="formError">Chỉ admin mới quản lý được người dùng.</p>
        ) : (
          <div className="sectionCard">
            <UsersIcon />
            <h2>Tài khoản</h2>
            {error && <p className="formError">{error}</p>}
            {users.map((u) => (
              <div className="row userRow" key={u.id}>
                <strong>{u.name}</strong>
                <span>{u.email}</span>
                <select
                  aria-label={`Vai trò của ${u.email}`}
                  value={u.role}
                  disabled={u.email === user?.email}
                  onChange={(e) => update(u.id, { role: e.target.value as Role })}
                >
                  {Object.entries(ROLE_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
                <em>{u.is_active ? "Đang hoạt động" : "Đã khoá"}</em>
                <button
                  className={u.is_active ? "reject" : "secondary"}
                  disabled={u.email === user?.email}
                  onClick={() => update(u.id, { is_active: !u.is_active })}
                >
                  {u.is_active ? "Khoá" : "Mở khoá"}
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}

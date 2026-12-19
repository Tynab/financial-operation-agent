"use client";
import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { ClipboardDocumentListIcon, UsersIcon } from "@heroicons/react/24/outline";
import Sidebar from "../../components/Sidebar";
import { apiFetch, type ManagedUser, type Role, type UserAuditEvent } from "../../lib/api";
import { ROLE_LABELS } from "../../lib/cases";
import { useSession } from "../../lib/useSession";

export default function UsersPage() {
  const user = useSession();
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [events, setEvents] = useState<UserAuditEvent[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (user?.role !== "admin") return;
    Promise.all([apiFetch<ManagedUser[]>("/users"), apiFetch<UserAuditEvent[]>("/users/audit?limit=50")])
      .then(([list, audit]) => {
        setUsers(list);
        setEvents(audit);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Không thể tải người dùng."));
  }, [user, reload]);

  const call = async (path: string, init: RequestInit, done: string) => {
    setError("");
    setNotice("");
    try {
      await apiFetch(path, init);
      setNotice(done);
      setReload((n) => n + 1);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật.");
      return false;
    }
  };

  const update = (id: number, change: Partial<Pick<ManagedUser, "role" | "is_active">>) =>
    call(`/users/${id}`, { method: "PATCH", body: JSON.stringify(change) }, "Đã cập nhật.");

  const resetPassword = (u: ManagedUser) => {
    const password = window.prompt(`Mật khẩu tạm cho ${u.email} (tối thiểu 10 ký tự). Người dùng sẽ phải đổi khi đăng nhập.`);
    if (!password) return;
    call(
      `/users/${u.id}/reset-password`,
      { method: "POST", body: JSON.stringify({ password }) },
      `Đã đặt mật khẩu tạm cho ${u.email}.`,
    );
  };

  const create = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const body = Object.fromEntries(new FormData(form));
    const ok = await call("/users", { method: "POST", body: JSON.stringify(body) }, `Đã tạo tài khoản ${body.email}.`);
    if (ok) form.reset();
  };

  return (
    <main>
      <Sidebar active="users" user={user} />
      <section className="workspace">
        <header>
          <div>
            <p className="eyebrow">ADMIN / USERS</p>
            <h1>Users &amp; roles</h1>
            <p className="sub">Tạo tài khoản, gán vai trò, khoá tài khoản và đặt lại mật khẩu.</p>
          </div>
          <Link className="secondary" href="/">
            ← Back to workspace
          </Link>
        </header>
        {user && user.role !== "admin" ? (
          <p className="formError">Chỉ admin mới quản lý được người dùng.</p>
        ) : (
          <>
            <div className="sectionCard">
              <UsersIcon />
              <h2>Tài khoản</h2>
              <form className="createUser" onSubmit={create}>
                <input required name="name" minLength={2} maxLength={120} placeholder="Họ tên" aria-label="Họ tên" />
                <input required name="email" type="email" maxLength={160} placeholder="Email" aria-label="Email" />
                <select name="role" defaultValue="operations" aria-label="Vai trò">
                  {Object.entries(ROLE_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
                <input
                  required
                  name="password"
                  type="password"
                  minLength={10}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="Mật khẩu tạm"
                  aria-label="Mật khẩu tạm"
                />
                <button className="primary">Tạo</button>
              </form>
              {error && <p className="formError">{error}</p>}
              {notice && <p className="okText">{notice}</p>}
              {users.map((u) => {
                const self = u.email === user?.email;
                return (
                  <div className="row userRow" key={u.id}>
                    <strong>{u.name}</strong>
                    <span>
                      {u.email}
                      {u.must_change_password ? " · chờ đổi mật khẩu" : ""}
                    </span>
                    <select
                      aria-label={`Vai trò của ${u.email}`}
                      value={u.role}
                      disabled={self}
                      onChange={(e) => update(u.id, { role: e.target.value as Role })}
                    >
                      {Object.entries(ROLE_LABELS).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                    <button className="secondary" disabled={self} onClick={() => resetPassword(u)}>
                      Đặt lại mật khẩu
                    </button>
                    <button
                      className={u.is_active ? "reject" : "secondary"}
                      disabled={self}
                      onClick={() => update(u.id, { is_active: !u.is_active })}
                    >
                      {u.is_active ? "Khoá" : "Mở khoá"}
                    </button>
                  </div>
                );
              })}
            </div>
            <div className="sectionCard">
              <ClipboardDocumentListIcon />
              <h2>Lịch sử thay đổi tài khoản</h2>
              {events.map((e) => (
                <div className="auditRow" key={e.id}>
                  <span>{new Date(e.created_at).toLocaleString("vi-VN")}</span>
                  <strong>{e.event_type}</strong>
                  <p>
                    {e.target_email}
                    {e.detail ? ` · ${e.detail}` : ""}
                  </p>
                  <em>{e.actor}</em>
                </div>
              ))}
            </div>
          </>
        )}
      </section>
    </main>
  );
}

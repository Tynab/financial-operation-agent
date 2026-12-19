"use client";
import Link from "next/link";
import { ShieldCheckIcon } from "@heroicons/react/24/outline";
import { logout, type SessionUser } from "../lib/api";
import { ROLE_LABELS } from "../lib/cases";

type Section = "workspace" | "approval" | "policy" | "audit" | "users";

export default function Sidebar({ active, user, pending }: { active?: Section; user: SessionUser | null | undefined; pending?: number }) {
  const cls = (s: Section) => (active === s ? "active" : "");
  return (
    <aside>
      <div className="brand">
        <div className="logo">F</div>
        <span>
          finops<span className="dim">.control</span>
        </span>
      </div>
      <nav>
        <Link className={cls("workspace")} href="/">
          Case workspace
        </Link>
        <Link className={cls("approval")} href="/approval">
          Approval queue {pending !== undefined && <b>{pending}</b>}
        </Link>
        <Link className={cls("policy")} href="/policy">
          Policy controls
        </Link>
        <Link className={cls("audit")} href="/audit">
          Audit explorer
        </Link>
        {user?.role === "admin" && (
          <Link className={cls("users")} href="/users">
            Users &amp; roles
          </Link>
        )}
      </nav>
      <div className="account">
        <span>{user?.name}</span>
        <small>{user ? ROLE_LABELS[user.role] ?? user.role : ""}</small>
        <Link href="/account">Đổi mật khẩu</Link>
        <button onClick={logout}>Đăng xuất</button>
      </div>
      <div className="sidebarBottom">
        <ShieldCheckIcon />
        <p>
          <strong>Agent safety on</strong>
          <br />
          No financial releases
        </p>
      </div>
    </aside>
  );
}

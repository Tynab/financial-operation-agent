"use client";
import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { KeyIcon } from "@heroicons/react/24/outline";
import Sidebar from "../../components/Sidebar";
import { apiFetch, saveSession, type SessionUser } from "../../lib/api";
import { useSession } from "../../lib/useSession";

export default function AccountPage() {
  const user = useSession();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    if (data.new_password !== data.confirm) {
      setError("Hai lần nhập mật khẩu mới không khớp.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const r = await apiFetch<{ access_token: string; user: SessionUser }>("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: data.current_password, new_password: data.new_password }),
      });
      saveSession(r.access_token, r.user);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không đổi được mật khẩu.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main>
      <Sidebar user={user} />
      <section className="workspace">
        <header>
          <div>
            <p className="eyebrow">ACCOUNT</p>
            <h1>Đổi mật khẩu</h1>
            <p className="sub">
              {user?.must_change_password
                ? "Tài khoản đang dùng mật khẩu tạm. Hãy đặt mật khẩu của riêng bạn để tiếp tục."
                : "Đổi mật khẩu sẽ đăng xuất các phiên khác của bạn."}
            </p>
          </div>
          {!user?.must_change_password && (
            <Link className="secondary" href="/">
              ← Back to workspace
            </Link>
          )}
        </header>
        <form className="accountForm" onSubmit={submit}>
          <label>
            Mật khẩu hiện tại
            <input required type="password" name="current_password" autoComplete="current-password" maxLength={128} />
          </label>
          <label>
            Mật khẩu mới
            <input required type="password" name="new_password" autoComplete="new-password" minLength={10} maxLength={128} />
          </label>
          <label>
            Nhập lại mật khẩu mới
            <input required type="password" name="confirm" autoComplete="new-password" minLength={10} maxLength={128} />
          </label>
          {error && <p className="formError">{error}</p>}
          <button className="primary" disabled={busy}>
            <KeyIcon />
            {busy ? "Đang lưu…" : "Đổi mật khẩu"}
          </button>
        </form>
      </section>
    </main>
  );
}

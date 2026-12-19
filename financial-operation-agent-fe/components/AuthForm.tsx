"use client";
import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { API_URL, errorMessage, saveSession } from "../lib/api";

type Meta = { allow_registration: boolean; demo_mode: boolean };

export default function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [meta, setMeta] = useState<Meta | null>(null);

  useEffect(() => {
    fetch(`${API_URL}/meta`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setMeta)
      .catch(() => setMeta(null));
  }, []);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const data = Object.fromEntries(new FormData(e.currentTarget));
    try {
      const r = await fetch(`${API_URL}/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      const json = await r.json().catch(() => null);
      if (!r.ok) throw new Error(errorMessage(json, "Không thể xác thực"));
      saveSession(json.access_token, json.user);
      router.push(json.user?.must_change_password ? "/account" : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra");
    } finally {
      setBusy(false);
    }
  };

  const registrationClosed = mode === "register" && meta && !meta.allow_registration;

  return (
    <main className="authPage">
      <section className="authCard">
        <div className="authBrand">
          <div className="logo">F</div>finops<span>.control</span>
        </div>
        <p className="eyebrow">SECURE OPERATIONS PORTAL</p>
        <h1>{mode === "login" ? "Chào mừng trở lại" : "Tạo tài khoản vận hành"}</h1>
        <p className="sub">
          {mode === "login"
            ? "Đăng nhập để truy cập các case tài chính được phân quyền."
            : "Tài khoản mới có quyền Operations officer mặc định."}
        </p>
        {registrationClosed ? (
          <p className="formError authClosed">Đăng ký đang tắt. Hãy nhờ quản trị viên tạo tài khoản.</p>
        ) : (
          <form onSubmit={submit}>
            {mode === "register" && (
              <label>
                Họ tên
                <input required name="name" minLength={2} maxLength={120} placeholder="Nguyễn Văn A" />
              </label>
            )}
            <label>
              Email
              <input required type="email" name="email" maxLength={160} autoComplete="email" placeholder="name@company.com" />
            </label>
            <label>
              Mật khẩu
              <input
                required
                type="password"
                name="password"
                minLength={mode === "register" ? 8 : 1}
                maxLength={128}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                placeholder={mode === "register" ? "Tối thiểu 8 ký tự" : ""}
              />
            </label>
            {error && <p className="formError">{error}</p>}
            <button disabled={busy} className="primary authSubmit">
              {busy ? "Đang xử lý…" : mode === "login" ? "Đăng nhập" : "Đăng ký"}
            </button>
          </form>
        )}
        {mode === "login" && meta?.allow_registration && (
          <p className="switchAuth">
            Chưa có tài khoản? <Link href="/register">Đăng ký</Link>
          </p>
        )}
        {mode === "register" && (
          <p className="switchAuth">
            Đã có tài khoản? <Link href="/login">Đăng nhập</Link>
          </p>
        )}
        {mode === "login" && meta?.demo_mode && (
          <p className="demo">
            Chế độ demo: admin@finops.local, approver@finops.local, ops@finops.local… mật khẩu DemoPass123!
          </p>
        )}
      </section>
    </main>
  );
}

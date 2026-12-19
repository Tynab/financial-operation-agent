export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

const TOKEN_KEY = "finops_token";
const USER_KEY = "finops_user";

export type Role = "operations" | "analyst" | "approver" | "compliance" | "admin";
export type SessionUser = { name: string; email: string; role: Role; must_change_password?: boolean };

export type Case = {
  id: number;
  reference: string;
  case_type: string;
  status: string;
  customer_name: string;
  customer_ref: string;
  transaction_id?: string | null;
  amount: number;
  currency: string;
  description: string;
  risk_score: number;
  recommendation?: string | null;
  draft_action?: string | null;
  created_by?: string | null;
  analysed_by?: string | null;
  decided_by?: string | null;
  version: number;
  created_at: string;
};

export type CasePii = { customer_name: string; customer_ref: string; transaction_id: string | null; description: string };

export type AuditEvent = { id: number; event_type: string; actor: string; detail: string; created_at: string };
export type ManagedUser = {
  id: number;
  name: string;
  email: string;
  role: Role;
  is_active: boolean;
  must_change_password: boolean;
};
export type UserAuditEvent = {
  id: number;
  actor: string;
  target_email: string;
  event_type: string;
  detail: string;
  created_at: string;
};

/** Fired on this tab whenever the stored session changes (the "storage" event only reaches other tabs). */
export const SESSION_EVENT = "finops-session";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function getToken(): string {
  return typeof window === "undefined" ? "" : localStorage.getItem(TOKEN_KEY) || "";
}

export function getUser(): SessionUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as SessionUser) : null;
  } catch {
    return null;
  }
}

export function saveSession(token: string | null, user: SessionUser) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  window.dispatchEvent(new Event(SESSION_EVENT));
}

export function logout() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  // Full reload on purpose: drops every piece of in-memory state from the old session.
  window.location.replace("/login");
}

/** Turns FastAPI's error body (string or validation list) into one readable message. */
export function errorMessage(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc || []).slice(1).join(".") || "body"}: ${d.msg ?? "invalid"}`)
      .join("; ");
  }
  return fallback;
}

/** Calls the API with the stored token. A 401 clears the session and goes to the login page. */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const r = await fetch(`${API_URL}${path}`, { ...init, headers });
  const body = await r.json().catch(() => null);
  if (r.status === 401 && token) {
    logout();
    throw new ApiError(401, "Phiên đăng nhập đã hết hạn");
  }
  if (!r.ok) throw new ApiError(r.status, errorMessage(body, `Yêu cầu thất bại (${r.status})`));
  return body as T;
}

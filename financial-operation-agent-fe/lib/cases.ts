import type { Case, Role, SessionUser } from "./api";

type MaybeUser = SessionUser | null | undefined;

export const STATUS_LABELS: Record<string, string> = {
  new: "Mới",
  in_review: "Đang rà soát",
  review_required: "Cần phê duyệt",
  approved: "Đã duyệt",
  rejected: "Từ chối",
  closed: "Đóng",
  escalated: "Escalated",
};

export const TYPE_LABELS: Record<string, string> = {
  payment_dispute: "Payment dispute",
  beneficiary_change: "Beneficiary change",
  motor_claim: "Motor claim",
};

export const ROLE_LABELS: Record<Role, string> = {
  operations: "Operations",
  analyst: "Analyst",
  approver: "Approver",
  compliance: "Compliance",
  admin: "Admin",
};

const ANALYSABLE = ["new", "in_review", "review_required"];
/** Cases waiting for a human decision: the approval queue. */
export const PENDING_STATUSES = ["in_review", "review_required", "escalated"];
export const OPEN_STATUSES = ["new", ...PENDING_STATUSES];
const ANALYST_ROLES: Role[] = ["operations", "analyst", "admin"];
const APPROVER_ROLES: Role[] = ["approver", "admin"];
const PII_ROLES: Role[] = ["approver", "compliance", "admin"];

/** Formats with the currency's own minor unit (VND has none, USD has cents), so 199.99 USD never shows as 200. */
export function money(value: number, currency: string): string {
  try {
    return new Intl.NumberFormat("vi-VN", { style: "currency", currency }).format(value);
  } catch {
    return `${value.toLocaleString("vi-VN")} ${currency}`;
  }
}

export function canCreateCase(user: MaybeUser): boolean {
  return !!user && ANALYST_ROLES.includes(user.role);
}

export function canAnalyse(item: Case, user: MaybeUser): boolean {
  return !!user && ANALYST_ROLES.includes(user.role) && ANALYSABLE.includes(item.status);
}

export function canRevealPii(user: MaybeUser): boolean {
  return !!user && PII_ROLES.includes(user.role);
}

/**
 * Mirrors the API rules so the UI only offers decisions the server is likely to accept.
 * The server also blocks anyone who analysed or escalated the case earlier, which it
 * reads from the audit trail.
 */
export function decisionBlockReason(item: Case, user: MaybeUser): string | null {
  if (!user || !APPROVER_ROLES.includes(user.role)) return "Chỉ approver hoặc admin được ra quyết định.";
  if (!PENDING_STATUSES.includes(item.status)) {
    return item.status === "new" ? "Cần chạy phân tích trước khi duyệt." : "Case đã có quyết định.";
  }
  if (item.status === "escalated" && user.role !== "admin") return "Case đã escalate, cần admin quyết định.";
  if (user.email === item.created_by || user.email === item.analysed_by) {
    return "Tách bạch nhiệm vụ: người tạo hoặc phân tích case không được tự duyệt.";
  }
  return null;
}

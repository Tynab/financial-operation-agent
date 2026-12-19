import type { Case, Role, SessionUser } from "./api";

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
const DECIDABLE = ["in_review", "review_required", "escalated"];
const ANALYST_ROLES: Role[] = ["operations", "analyst", "admin"];
const APPROVER_ROLES: Role[] = ["approver", "admin"];
export const OPEN_STATUSES = ["new", "in_review", "review_required", "escalated"];

export function money(value: number, currency: string): string {
  try {
    return new Intl.NumberFormat("vi-VN", { style: "currency", currency, maximumFractionDigits: 0 }).format(value);
  } catch {
    return `${value.toLocaleString("vi-VN")} ${currency}`;
  }
}

export function canCreateCase(user: SessionUser | null | undefined): boolean {
  return !!user && ANALYST_ROLES.includes(user.role);
}

export function canAnalyse(item: Case, user: SessionUser | null | undefined): boolean {
  return !!user && ANALYST_ROLES.includes(user.role) && ANALYSABLE.includes(item.status);
}

/** Mirrors the API rules so the UI only offers decisions the server will accept. */
export function decisionBlockReason(item: Case, user: SessionUser | null | undefined): string | null {
  if (!user || !APPROVER_ROLES.includes(user.role)) return "Chỉ approver hoặc admin được ra quyết định.";
  if (!DECIDABLE.includes(item.status)) {
    return item.status === "new" ? "Cần chạy phân tích trước khi duyệt." : "Case đã có quyết định.";
  }
  if (user.email === item.created_by || user.email === item.analysed_by) {
    return "Tách bạch nhiệm vụ: người tạo hoặc phân tích case không được tự duyệt.";
  }
  return null;
}

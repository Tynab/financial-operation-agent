import { describe, expect, it } from "vitest";
import type { Case, SessionUser } from "./api";
import { errorMessage } from "./api";
import { canAnalyse, canCreateCase, canRevealPii, decisionBlockReason, money } from "./cases";

const base: Case = {
  id: 1,
  reference: "DIS-2026-000001",
  case_type: "payment_dispute",
  status: "review_required",
  customer_name: "N***",
  customer_ref: "••••1234",
  amount: 6_000_000,
  currency: "VND",
  description: "test",
  risk_score: 70,
  created_by: "ops@finops.local",
  analysed_by: "analyst@finops.local",
  version: 3,
  created_at: "2026-12-19T00:00:00Z",
};
const user = (role: SessionUser["role"], email = `${role}@finops.local`): SessionUser => ({ name: role, email, role });

describe("case rules", () => {
  it("lets only approvers and admins decide", () => {
    expect(decisionBlockReason(base, user("approver"))).toBeNull();
    expect(decisionBlockReason(base, user("operations"))).toMatch(/approver/);
    expect(decisionBlockReason(base, null)).not.toBeNull();
  });

  it("enforces segregation of duties", () => {
    expect(decisionBlockReason(base, user("admin", "analyst@finops.local"))).toMatch(/Tách bạch/);
    expect(decisionBlockReason(base, user("approver", "ops@finops.local"))).toMatch(/Tách bạch/);
  });

  it("puts low-value reviewed cases in front of approvers too", () => {
    expect(decisionBlockReason({ ...base, status: "in_review" }, user("approver"))).toBeNull();
  });

  it("sends escalated cases to an admin", () => {
    expect(decisionBlockReason({ ...base, status: "escalated" }, user("approver"))).toMatch(/admin/);
    expect(decisionBlockReason({ ...base, status: "escalated" }, user("admin"))).toBeNull();
  });

  it("blocks decisions on new or decided cases", () => {
    expect(decisionBlockReason({ ...base, status: "new" }, user("approver"))).toMatch(/phân tích/);
    expect(decisionBlockReason({ ...base, status: "approved" }, user("approver"))).toMatch(/đã có quyết định/);
  });

  it("allows analysis only before a decision and for operational roles", () => {
    expect(canAnalyse(base, user("operations"))).toBe(true);
    expect(canAnalyse(base, user("approver"))).toBe(false);
    expect(canAnalyse({ ...base, status: "approved" }, user("admin"))).toBe(false);
    expect(canCreateCase(user("compliance"))).toBe(false);
    expect(canCreateCase(user("analyst"))).toBe(true);
  });

  it("limits unmasked data to approvers, compliance and admins", () => {
    expect(canRevealPii(user("operations"))).toBe(false);
    expect(canRevealPii(user("compliance"))).toBe(true);
  });
});

describe("helpers", () => {
  it("formats money with the currency's own minor unit", () => {
    expect(money(2_850_000, "VND")).toContain("2.850.000");
    expect(money(199.99, "USD")).toContain("199,99");
    expect(money(10, "XYZ1")).toContain("XYZ1");
  });

  it("reads FastAPI errors", () => {
    expect(errorMessage({ detail: "Case not found" }, "x")).toBe("Case not found");
    expect(errorMessage({ detail: [{ loc: ["body", "amount"], msg: "too big" }] }, "x")).toBe("amount: too big");
    expect(errorMessage(null, "fallback")).toBe("fallback");
  });
});

"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ClipboardDocumentListIcon, DocumentCheckIcon, ShieldCheckIcon } from "@heroicons/react/24/outline";
import Sidebar from "./Sidebar";
import Status from "./Status";
import { apiFetch, type AuditEvent, type Case } from "../lib/api";
import { PENDING_STATUSES, TYPE_LABELS, money } from "../lib/cases";
import { useSession } from "../lib/useSession";

type Section = "approval" | "policy" | "audit";

const TITLES: Record<Section, [string, string]> = {
  approval: ["Approval queue", "Cases awaiting an independent human decision."],
  policy: ["Policy controls", "Independent guardrails that control every case recommendation."],
  audit: ["Audit explorer", "Append-only activity trail for each case."],
};

export default function SectionPage({ section }: { section: Section }) {
  const user = useSession();
  const [cases, setCases] = useState<Case[]>([]);
  const [auditCase, setAuditCase] = useState<number | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!user) return;
    const query =
      section === "approval" ? `${PENDING_STATUSES.map((st) => `status=${st}`).join("&")}&limit=500` : "limit=500";
    apiFetch<Case[]>(`/cases?${query}`)
      .then((data) => {
        setCases(data);
        if (data[0]) setAuditCase((current) => current ?? data[0].id);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Không thể tải dữ liệu."));
  }, [user, section]);

  useEffect(() => {
    if (section !== "audit" || auditCase === null) return;
    // Ignore a slow answer for a case the user has already switched away from.
    let current = true;
    apiFetch<AuditEvent[]>(`/cases/${auditCase}/audit`)
      .then((data) => current && setEvents(data))
      .catch((err) => current && setError(err instanceof Error ? err.message : "Không thể tải audit."));
    return () => {
      current = false;
    };
  }, [section, auditCase]);

  const pending = cases.filter((c) => PENDING_STATUSES.includes(c.status));
  const [title, subtitle] = TITLES[section];

  return (
    <main>
      <Sidebar active={section} user={user} pending={pending.length} />
      <section className="workspace">
        <header>
          <div>
            <p className="eyebrow">OPERATIONS / {section.toUpperCase()}</p>
            <h1>{title}</h1>
            <p className="sub">{subtitle}</p>
          </div>
          <Link className="secondary" href="/">
            ← Back to workspace
          </Link>
        </header>
        {error && <p className="formError">{error}</p>}
        {section === "approval" && (
          <div className="sectionCard">
            <DocumentCheckIcon />
            <h2>Pending review</h2>
            {pending.length === 0 && <p className="empty">Không có case nào chờ duyệt.</p>}
            {pending.map((c) => (
              <div className="row" key={c.id}>
                <strong>{c.reference}</strong>
                <span>{TYPE_LABELS[c.case_type] ?? c.case_type}</span>
                <span>{money(c.amount, c.currency)}</span>
                <Status value={c.status} />
                <Link href={`/?case=${c.id}`}>Open case →</Link>
              </div>
            ))}
          </div>
        )}
        {section === "policy" && (
          <div className="policyGrid">
            <Policy title="Human approval gate" text="Refund, payout và payment release không thể được agent thực thi." />
            <Policy
              title="High-value threshold"
              text="Case từ 5.000.000 VND (hoặc 200 USD) bị gắn rủi ro cao và review_required. Mọi case đều cần approver quyết định."
            />
            <Policy
              title="Segregation of duties"
              text="Người tạo, phân tích hoặc escalate case không được tự quyết định case đó; case escalate cần admin."
            />
            <Policy
              title="Untrusted inputs"
              text="Tài liệu/email khách hàng được coi là dữ liệu không tin cậy cho đến khi xác minh."
              guideline
            />
            <Policy
              title="PII masking"
              text="Tên, mã khách hàng, mã giao dịch, số dài và email trong mô tả được che; xem bản gốc được ghi audit."
            />
            <Policy title="Final decisions" text="Case đã duyệt, từ chối hoặc đóng không thể bị phân tích lại để mở lại." />
          </div>
        )}
        {section === "audit" && (
          <div className="sectionCard">
            <ClipboardDocumentListIcon />
            <h2>Case activity</h2>
            <select
              className="auditPicker"
              aria-label="Chọn case"
              value={auditCase ?? ""}
              onChange={(e) => setAuditCase(Number(e.target.value))}
            >
              {cases.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.reference} · {TYPE_LABELS[c.case_type] ?? c.case_type}
                </option>
              ))}
            </select>
            {events.map((e) => (
              <div className="auditRow" key={e.id}>
                <span>{new Date(e.created_at).toLocaleString("vi-VN")}</span>
                <strong>{e.event_type}</strong>
                <p>{e.detail}</p>
                <em>{e.actor}</em>
              </div>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}

function Policy({ title, text, guideline }: { title: string; text: string; guideline?: boolean }) {
  return (
    <article className="policyCard">
      <ShieldCheckIcon />
      <h2>{title}</h2>
      <p>{text}</p>
      {guideline ? <span className="guideline">GUIDELINE</span> : <span>ENFORCED</span>}
    </article>
  );
}

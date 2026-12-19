"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowUpCircleIcon,
  CheckCircleIcon,
  ExclamationTriangleIcon,
  ShieldCheckIcon,
  SparklesIcon,
  XMarkIcon,
} from "@heroicons/react/24/outline";
import Sidebar from "../components/Sidebar";
import Status from "../components/Status";
import { ApiError, apiFetch, type Case, type CasePii, type SessionUser } from "../lib/api";
import {
  OPEN_STATUSES,
  PENDING_STATUSES,
  STATUS_LABELS,
  TYPE_LABELS,
  canAnalyse,
  canRevealPii,
  canCreateCase,
  decisionBlockReason,
  money,
} from "../lib/cases";
import { useSession } from "../lib/useSession";

export default function Home() {
  const user = useSession();
  const [cases, setCases] = useState<Case[]>([]);
  const [selected, setSelected] = useState<Case | null>(null);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);

  useEffect(() => {
    if (!user) return;
    apiFetch<Case[]>("/cases?limit=500")
      .then((data) => {
        setCases(data);
        const params = new URLSearchParams(window.location.search);
        const wanted = Number(params.get("case"));
        if (wanted) {
          const found = data.find((c) => c.id === wanted);
          if (found) setSelected(found);
          // Not in the first page of results: load that one case directly.
          else apiFetch<Case>(`/cases/${wanted}`).then(setSelected).catch(() => undefined);
        }
        const created = params.get("created");
        if (created) setMessage({ text: `Đã tạo case ${created}.` });
      })
      .catch((err) => setMessage({ text: err instanceof Error ? err.message : "Không thể kết nối API.", error: true }))
      .finally(() => setLoading(false));
  }, [user]);

  const visible = useMemo(() => cases.filter((c) => filter === "all" || c.status === filter), [cases, filter]);
  const pending = cases.filter((c) => PENDING_STATUSES.includes(c.status)).length;

  const act = async (path: "analyse" | "decision", body?: object) => {
    if (!selected) return;
    try {
      const updated = await apiFetch<Case>(`/cases/${selected.id}/${path}`, {
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      });
      setSelected(updated);
      setCases((all) => all.map((c) => (c.id === updated.id ? updated : c)));
      setMessage({
        text:
          path === "analyse"
            ? "Agent đã hoàn tất kiểm tra policy và tạo draft an toàn."
            : "Quyết định của approver đã được ghi vào audit.",
      });
    } catch (err) {
      setMessage({ text: err instanceof Error ? err.message : "Thao tác thất bại.", error: true });
      // Someone else changed the case: show the current version instead of the stale one.
      if (err instanceof ApiError && err.status === 409) {
        const fresh = await apiFetch<Case>(`/cases/${selected.id}`).catch(() => null);
        if (fresh) {
          setSelected(fresh);
          setCases((all) => all.map((c) => (c.id === fresh.id ? fresh : c)));
        }
      }
    }
  };

  return (
    <main>
      <Sidebar active="workspace" user={user} pending={pending} />
      <section className="workspace">
        <header>
          <div>
            <p className="eyebrow">OPERATIONS / CASE WORKSPACE</p>
            <h1>Financial case operations</h1>
            <p className="sub">Agent-assisted decisions, gated by policy and human approval.</p>
          </div>
          {canCreateCase(user) && (
            <Link className="primary" href="/cases/new">
              + New case
            </Link>
          )}
        </header>
        <div className="notice">
          <ShieldCheckIcon />
          <span>
            <strong>Control posture:</strong> Agent can read, summarise and create drafts. Refunds, payouts and releases
            require an independent approver.
          </span>
        </div>
        <div className="metrics">
          <Metric
            title="Open cases"
            value={String(cases.filter((c) => OPEN_STATUSES.includes(c.status)).length)}
            note="Across operations"
          />
          <Metric title="Approval queue" value={String(pending)} note="Requires human decision" warn />
          <Metric title="High-risk cases" value={String(cases.filter((c) => c.risk_score >= 70).length)} note="Risk score ≥ 70" />
        </div>
        <div className="content">
          <div className="caseList">
            <div className="listHead">
              <div>
                <h2>Cases</h2>
                <span>{visible.length} cases</span>
              </div>
              <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Lọc theo trạng thái">
                <option value="all">All statuses</option>
                {Object.entries(STATUS_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            {loading ? (
              <p className="empty">Loading cases…</p>
            ) : visible.length === 0 ? (
              <p className="empty">Không có case nào.</p>
            ) : (
              visible.map((c) => (
                <button className={`caseCard ${selected?.id === c.id ? "selected" : ""}`} onClick={() => setSelected(c)} key={c.id}>
                  <div className="cardTop">
                    <span className="reference">{c.reference}</span>
                    <Status value={c.status} />
                  </div>
                  <strong>{TYPE_LABELS[c.case_type] ?? c.case_type}</strong>
                  <p>
                    {c.customer_name} · {money(c.amount, c.currency)}
                  </p>
                  <div className="risk">
                    <i style={{ width: `${c.risk_score}%` }} />
                    <span>Risk {c.risk_score}</span>
                  </div>
                </button>
              ))
            )}
          </div>
          <div className="detail">
            {selected ? (
              <CaseDetail key={selected.id} item={selected} user={user} onAct={act} />
            ) : (
              <div className="emptyDetail">
                <SparklesIcon />
                <h2>Select a case</h2>
                <p>Review agent findings and take a human decision.</p>
              </div>
            )}
          </div>
        </div>
      </section>
      {message && (
        <div className={`toast ${message.error ? "toastError" : ""}`} role="status">
          {message.error ? <ExclamationTriangleIcon /> : <CheckCircleIcon />}
          {message.text}
          <button onClick={() => setMessage(null)} aria-label="Đóng">
            <XMarkIcon />
          </button>
        </div>
      )}
    </main>
  );
}

function Metric({ title, value, note, warn }: { title: string; value: string; note: string; warn?: boolean }) {
  return (
    <div className="metric">
      <p>{title}</p>
      <div>
        <strong>{value}</strong>
        {warn && <ExclamationTriangleIcon />}
      </div>
      <span>{note}</span>
    </div>
  );
}

function CaseDetail({
  item,
  user,
  onAct,
}: {
  item: Case;
  user: SessionUser | null | undefined;
  onAct: (path: "analyse" | "decision", body?: object) => Promise<void>;
}) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const blocked = decisionBlockReason(item, user);
  const run = async (path: "analyse" | "decision", body?: object) => {
    setBusy(true);
    try {
      await onAct(path, body);
    } finally {
      setBusy(false);
    }
  };
  const decide = (decision: string) => run("decision", { decision, note: note.trim(), version: item.version });
  const [pii, setPii] = useState<CasePii | null>(null);
  const reveal = async () => {
    try {
      setPii(await apiFetch<CasePii>(`/cases/${item.id}/pii`));
    } catch {
      setPii(null);
    }
  };
  return (
    <>
      <div className="detailHead">
        <div>
          <p className="eyebrow">{item.reference}</p>
          <h2>{TYPE_LABELS[item.case_type] ?? item.case_type}</h2>
          <p>{item.description}</p>
        </div>
        <Status value={item.status} />
      </div>
      <div className="infoGrid">
        <Info label="Customer" value={`${item.customer_name} (${item.customer_ref})`} />
        <Info label="Transaction" value={item.transaction_id || "Not provided"} />
        <Info label="Amount" value={money(item.amount, item.currency)} />
        <Info label="Risk score" value={`${item.risk_score}/100`} />
        <Info label="Created by" value={item.created_by || "—"} />
        <Info label={item.decided_by ? "Decided by" : "Analysed by"} value={item.decided_by || item.analysed_by || "—"} />
      </div>
      <div className="agent">
        <div className="agentIcon">
          <SparklesIcon />
        </div>
        <div>
          <p className="eyebrow">AGENT RECOMMENDATION</p>
          <h3>{item.draft_action ? `Draft: ${item.draft_action.replaceAll("_", " ")}` : "Awaiting analysis"}</h3>
          <p>
            {item.recommendation ||
              "The agent has not processed this case yet. Run analysis to evaluate independent policy rules."}
          </p>
        </div>
      </div>
      {canRevealPii(user) && (
        <div className="piiPanel">
          {pii ? (
            <>
              <p className="eyebrow">DỮ LIỆU GỐC · ĐÃ GHI AUDIT</p>
              <p>
                <strong>{pii.customer_name}</strong> · {pii.customer_ref}
                {pii.transaction_id ? ` · ${pii.transaction_id}` : ""}
              </p>
              <p>{pii.description}</p>
              <button className="linkButton" onClick={() => setPii(null)}>
                Ẩn lại
              </button>
            </>
          ) : (
            <button className="linkButton" onClick={reveal}>
              Xem dữ liệu khách hàng gốc (lần xem được ghi audit)
            </button>
          )}
        </div>
      )}
      <div className="guardrail">
        <ShieldCheckIcon />
        <div>
          <strong>Policy guardrail</strong>
          <p>Financial release endpoints are unavailable to the agent. Any draft requires an authorised human decision.</p>
        </div>
      </div>
      {!blocked && (
        <label className="noteField">
          Ghi chú quyết định <span className="optional">tuỳ chọn</span>
          <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={2} />
        </label>
      )}
      <div className="actions">
        {blocked && item.status !== "new" && <p className="blockedHint">{blocked}</p>}
        {canAnalyse(item, user) && (
          <button className="secondary" disabled={busy} onClick={() => run("analyse", { version: item.version })}>
            <SparklesIcon />
            Run agent analysis
          </button>
        )}
        {!blocked && (
          <>
            {item.status !== "escalated" && (
              <button className="secondary" disabled={busy} onClick={() => decide("escalated")}>
                <ArrowUpCircleIcon />
                Escalate
              </button>
            )}
            <button className="secondary" disabled={busy} onClick={() => decide("closed")}>
              Close
            </button>
            <button className="reject" disabled={busy} onClick={() => decide("rejected")}>
              Reject
            </button>
            <button className="primary" disabled={busy} onClick={() => decide("approved")}>
              <CheckCircleIcon />
              Approve draft
            </button>
          </>
        )}
      </div>
    </>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

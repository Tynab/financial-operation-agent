"use client";
import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeftIcon, DocumentPlusIcon, ShieldCheckIcon } from "@heroicons/react/24/outline";
import Sidebar from "../../../components/Sidebar";
import { apiFetch, type Case } from "../../../lib/api";
import { canCreateCase } from "../../../lib/cases";
import { useSession } from "../../../lib/useSession";

export default function NewCasePage() {
  const user = useSession();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const raw = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    const payload = { ...raw, amount: Number(raw.amount), transaction_id: raw.transaction_id?.trim() || null };
    try {
      const created = await apiFetch<Case>("/cases", { method: "POST", body: JSON.stringify(payload) });
      router.push(`/?case=${created.id}&created=${encodeURIComponent(created.reference)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo case");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="newCasePage">
      <Sidebar user={user} />
      <section className="workspace">
        <Link className="backLink" href="/">
          <ArrowLeftIcon /> Back to workspace
        </Link>
        <header className="newHead">
          <div>
            <p className="eyebrow">OPERATIONS / CREATE CASE</p>
            <h1>Create a financial case</h1>
            <p className="sub">Customer-provided documents and descriptions are stored as untrusted evidence.</p>
          </div>
        </header>
        {user && !canCreateCase(user) ? (
          <p className="formError">Vai trò của bạn không được tạo case.</p>
        ) : (
          <form className="newCaseForm" onSubmit={submit}>
            <section>
              <div className="formSectionTitle">
                <DocumentPlusIcon />
                <div>
                  <h2>Case details</h2>
                  <p>Define the workflow and financial context.</p>
                </div>
              </div>
              <div className="formGrid">
                <label>
                  Case type
                  <select name="case_type" defaultValue="payment_dispute">
                    <option value="payment_dispute">Payment dispute</option>
                    <option value="beneficiary_change">Beneficiary change</option>
                    <option value="motor_claim">Motor insurance claim</option>
                  </select>
                </label>
                <label>
                  Amount
                  <input required name="amount" type="number" min="0.01" max="1000000000000" step="0.01" placeholder="e.g. 2500000" />
                </label>
                <label>
                  Currency
                  <select name="currency" defaultValue="VND">
                    <option>VND</option>
                    <option>USD</option>
                  </select>
                </label>
                <label>
                  Transaction ID <span className="optional">optional</span>
                  <input name="transaction_id" maxLength={80} placeholder="TXN-123456789" />
                </label>
              </div>
            </section>
            <section>
              <div className="formSectionTitle">
                <ShieldCheckIcon />
                <div>
                  <h2>Customer reference</h2>
                  <p>PII is masked in all operational views.</p>
                </div>
              </div>
              <div className="formGrid">
                <label>
                  Customer name
                  <input required name="customer_name" minLength={2} maxLength={120} placeholder="Nguyen Minh Anh" />
                </label>
                <label>
                  Customer / policy reference
                  <input required name="customer_ref" minLength={2} maxLength={80} placeholder="CIF-849201 or POL-771-0902" />
                </label>
              </div>
            </section>
            <section>
              <div className="formSectionTitle">
                <DocumentPlusIcon />
                <div>
                  <h2>Initial evidence</h2>
                  <p>Describe the issue; the agent will later identify gaps and contradictions.</p>
                </div>
              </div>
              <label className="fullLabel">
                Case description
                <textarea
                  required
                  name="description"
                  minLength={10}
                  maxLength={5000}
                  rows={5}
                  placeholder="Enter customer statement, merchant context or claim details…"
                />
              </label>
            </section>
            {error && <p className="formError">{error}</p>}
            <div className="newActions">
              <Link href="/" className="cancel">
                Cancel
              </Link>
              <button className="primary" disabled={busy}>
                {busy ? "Creating case…" : "Create case"}
              </button>
            </div>
          </form>
        )}
      </section>
    </main>
  );
}

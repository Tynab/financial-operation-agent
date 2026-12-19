import pytest
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.main import mask, redact_text
from app.models import FinancialCase

from .conftest import decide, login, new_case


def test_list_cases_masks_customer_data(client, as_ops):
    cases = client.get("/cases", headers=as_ops).json()
    assert len(cases) == 3
    dispute = next(c for c in cases if c["reference"] == "DIS-2026-0042")
    assert dispute["customer_name"] == "N***"
    assert dispute["customer_ref"].endswith("201") and "CIF" not in dispute["customer_ref"]
    assert dispute["transaction_id"].endswith("2198")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("12345", "••••5"), ("AB", "••"), ("CIF-849201", "•••••••201"), ("TXN-983472198", "•••••••••2198")],
)
def test_mask_never_shows_more_than_a_third(value, expected):
    assert mask(value) == expected


def test_description_hides_numbers_and_emails():
    text = "SĐT 0912 345 678, CCCD 079123456789, email lan@example.com, số tiền 500k"
    out = redact_text(text)
    assert "0912" not in out and "079123456" not in out and "lan@example.com" not in out
    assert "•••••••678" in out and "[email]" in out and "500k" in out


def test_description_is_redacted_in_api_and_revealed_with_audit(client, as_ops, as_approver):
    c = new_case(client, as_ops, description="Khách gọi từ số 0912345678, CCCD 079123456789.")
    assert "0912345678" not in c["description"]
    assert client.get(f"/cases/{c['id']}/pii", headers=as_ops).status_code == 403
    raw = client.get(f"/cases/{c['id']}/pii", headers=as_approver).json()
    assert raw["customer_name"] == "Pham Van Binh" and "0912345678" in raw["description"]
    events = client.get(f"/cases/{c['id']}/audit", headers=as_ops).json()
    assert events[0]["event_type"] == "pii_revealed" and events[0]["actor"] == "approver@finops.local"


def test_status_filter_and_paging(client, as_ops):
    only_new = client.get("/cases", params={"status": "new"}, headers=as_ops).json()
    assert [c["reference"] for c in only_new] == ["CLM-2026-0088"]
    both = client.get("/cases", params=[("status", "new"), ("status", "in_review")], headers=as_ops).json()
    assert {c["status"] for c in both} == {"new", "in_review"}
    assert client.get("/cases", params={"status": "bogus"}, headers=as_ops).status_code == 422
    assert len(client.get("/cases", params={"limit": 1}, headers=as_ops).json()) == 1
    assert client.get("/cases", params={"limit": 0}, headers=as_ops).status_code == 422


def test_create_case_gets_unique_reference(client, as_ops):
    refs = {new_case(client, as_ops)["reference"] for _ in range(5)}
    assert len(refs) == 5
    assert all(r.startswith("DIS-") for r in refs)
    created = new_case(client, as_ops, case_type="motor_claim", transaction_id="")
    assert created["reference"].startswith("CLM-")
    assert created["transaction_id"] is None
    assert created["created_by"] == "ops@finops.local"
    assert created["status"] == "new"


def test_read_single_case(client, as_ops):
    c = new_case(client, as_ops)
    assert client.get(f"/cases/{c['id']}", headers=as_ops).json()["reference"] == c["reference"]
    assert client.get("/cases/9999", headers=as_ops).status_code == 404


@pytest.mark.parametrize(
    "override",
    [
        {"customer_name": "x" * 121},
        {"customer_ref": "r" * 81},
        {"currency": "EUR"},
        {"amount": 0},
        {"amount": 10**13},
        {"amount": "12.345"},
        {"amount": "1000.50"},  # VND has no minor unit
        {"description": "short"},
        {"case_type": "wire_transfer"},
        {"status": "approved"},
    ],
)
def test_create_case_validation(client, as_ops, override):
    body = {
        "case_type": "payment_dispute",
        "customer_name": "Pham Van Binh",
        "customer_ref": "CIF-555123",
        "amount": 1000,
        "description": "Mô tả đủ dài cho case.",
    }
    body.update(override)
    assert client.post("/cases", json=body, headers=as_ops).status_code == 422


def test_usd_cents_are_allowed(client, as_ops):
    assert new_case(client, as_ops, currency="USD", amount="199.99")["amount"] == 199.99


def test_roles_that_cannot_create_cases(client, as_approver, as_compliance):
    body = {
        "case_type": "motor_claim",
        "customer_name": "Pham Van Binh",
        "customer_ref": "POL-1",
        "amount": 1000,
        "description": "Mô tả đủ dài cho case.",
    }
    assert client.post("/cases", json=body, headers=as_approver).status_code == 403
    assert client.post("/cases", json=body, headers=as_compliance).status_code == 403


def test_analyse_routes_by_policy(client, as_ops):
    small = new_case(client, as_ops)
    r = client.post(f"/cases/{small['id']}/analyse", headers=as_ops).json()
    assert (r["status"], r["draft_action"], r["analysed_by"]) == ("in_review", "temporary_hold", "ops@finops.local")
    assert r["version"] == small["version"] + 1

    big = new_case(client, as_ops, amount=5_000_000)
    assert client.post(f"/cases/{big['id']}/analyse", headers=as_ops).json()["status"] == "review_required"

    usd = new_case(client, as_ops, amount=250, currency="USD")
    assert client.post(f"/cases/{usd['id']}/analyse", headers=as_ops).json()["status"] == "review_required"


def test_analyse_with_stale_version_conflicts(client, as_ops, as_analyst):
    c = new_case(client, as_ops)
    seen = {"version": c["version"]}
    assert client.post(f"/cases/{c['id']}/analyse", json=seen, headers=as_ops).status_code == 200
    stale = client.post(f"/cases/{c['id']}/analyse", json=seen, headers=as_analyst)
    assert stale.status_code == 409


def test_approver_cannot_run_analysis(client, as_approver):
    assert client.post("/cases/3/analyse", headers=as_approver).status_code == 403


def test_full_flow_with_segregation_of_duties(client, as_ops, as_approver):
    c = new_case(client, as_ops, amount=9_000_000)
    client.post(f"/cases/{c['id']}/analyse", headers=as_ops)

    # The creator cannot decide (also not allowed by role).
    assert decide(client, c["id"], "approved", as_ops).status_code == 403

    r = decide(client, c["id"], "approved", as_approver, note="Đã đối chiếu")
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["decided_by"] == "approver@finops.local"

    # A decided case can neither be decided again nor re-opened by a new analysis.
    assert decide(client, c["id"], "rejected", as_approver).status_code == 409
    assert client.post(f"/cases/{c['id']}/analyse", headers=as_ops).status_code == 409

    events = client.get(f"/cases/{c['id']}/audit", headers=as_ops).json()
    assert [e["event_type"] for e in events] == ["human_decision", "policy_evaluated", "case_created"]
    assert events[0]["detail"] == "approved: Đã đối chiếu"


def test_admin_who_analysed_cannot_approve(client, as_admin, as_ops):
    c = new_case(client, as_ops)
    client.post(f"/cases/{c['id']}/analyse", headers=as_admin)
    r = decide(client, c["id"], "approved", as_admin)
    assert r.status_code == 403
    assert "Segregation" in r.json()["detail"]


def test_reanalysis_does_not_wash_out_an_earlier_analyst(client, as_admin, as_ops, as_analyst):
    c = new_case(client, as_ops)
    client.post(f"/cases/{c['id']}/analyse", headers=as_admin)
    client.post(f"/cases/{c['id']}/analyse", headers=as_analyst)
    assert client.get(f"/cases/{c['id']}", headers=as_ops).json()["analysed_by"] == "analyst@finops.local"
    assert decide(client, c["id"], "approved", as_admin).status_code == 403


def test_new_case_cannot_be_decided_before_analysis(client, as_ops, as_approver):
    c = new_case(client, as_ops)
    assert decide(client, c["id"], "approved", as_approver).status_code == 409


def test_escalation_goes_to_a_different_admin(client, as_ops, as_approver, as_admin):
    c = new_case(client, as_ops, amount=7_000_000)
    client.post(f"/cases/{c['id']}/analyse", headers=as_ops)
    r = decide(client, c["id"], "escalated", as_approver)
    assert r.json()["status"] == "escalated"
    # The escalating approver cannot take the decision back, and other approvers cannot either.
    assert decide(client, c["id"], "approved", as_approver).status_code == 403
    assert decide(client, c["id"], "escalated", as_admin).status_code == 409
    assert decide(client, c["id"], "rejected", as_admin).status_code == 200
    kinds = [e["event_type"] for e in client.get(f"/cases/{c['id']}/audit", headers=as_ops).json()]
    assert kinds[:2] == ["human_decision", "case_escalated"]


def test_admin_who_escalated_cannot_decide(client, as_ops, as_admin):
    c = new_case(client, as_ops, amount=7_000_000)
    client.post(f"/cases/{c['id']}/analyse", headers=as_ops)
    decide(client, c["id"], "escalated", as_admin)
    assert decide(client, c["id"], "approved", as_admin).status_code == 403


def test_decision_on_a_stale_screen_is_rejected(client, as_ops, as_approver, as_admin):
    c = new_case(client, as_ops, amount=9_000_000)
    seen = client.post(f"/cases/{c['id']}/analyse", headers=as_ops).json()["version"]
    assert decide(client, c["id"], "escalated", as_admin, version=seen).status_code == 200
    late = decide(client, c["id"], "approved", as_approver, version=seen)
    assert late.status_code == 409


def test_decision_validation(client, as_approver):
    base = {"version": 1}
    assert client.post("/cases/1/decision", json={**base, "decision": "paid"}, headers=as_approver).status_code == 422
    long_note = {**base, "decision": "approved", "note": "n" * 1001}
    assert client.post("/cases/1/decision", json=long_note, headers=as_approver).status_code == 422
    no_version = {"decision": "approved"}
    assert client.post("/cases/1/decision", json=no_version, headers=as_approver).status_code == 422
    missing = {**base, "decision": "approved"}
    assert client.post("/cases/9999/decision", json=missing, headers=as_approver).status_code == 404


def test_close_is_a_decision(client, as_ops, as_approver):
    c = new_case(client, as_ops)
    client.post(f"/cases/{c['id']}/analyse", headers=as_ops)
    assert decide(client, c["id"], "closed", as_approver).json()["status"] == "closed"


def test_audit_for_unknown_case(client, as_compliance):
    assert client.get("/cases/9999/audit", headers=as_compliance).status_code == 404
    assert len(client.get("/cases/1/audit", headers=as_compliance).json()) == 1


def test_concurrent_updates_do_not_overwrite_each_other(client):
    factory = client.app.state.session_factory
    with factory() as first, factory() as second:
        a = first.get(FinancialCase, 2)
        b = second.get(FinancialCase, 2)
        a.status = "approved"
        first.commit()
        b.status = "rejected"
        with pytest.raises(StaleDataError):
            second.commit()
    with factory() as db:
        assert db.get(FinancialCase, 2).status == "approved"


def test_overlapping_write_returns_conflict(client, as_ops, as_approver, monkeypatch):
    c = new_case(client, as_ops, amount=8_000_000)
    client.post(f"/cases/{c['id']}/analyse", headers=as_ops)
    version = client.get(f"/cases/{c['id']}", headers=as_ops).json()["version"]
    original_commit = Session.commit

    def racing_commit(self):
        # Another approver decides the case between our read and our write.
        with client.app.state.session_factory() as other:
            row = other.get(FinancialCase, c["id"])
            if row.status == "review_required":
                row.status = "rejected"
                original_commit(other)
        return original_commit(self)

    monkeypatch.setattr(Session, "commit", racing_commit)
    r = decide(client, c["id"], "approved", as_approver, version=version)
    monkeypatch.undo()
    assert r.status_code == 409
    assert client.get(f"/cases/{c['id']}", headers=as_ops).json()["status"] == "rejected"


def test_deactivated_user_loses_access(client, as_admin):
    ops_headers = login(client, "ops@finops.local")
    users = client.get("/users", headers=as_admin).json()
    ops_id = next(u["id"] for u in users if u["email"] == "ops@finops.local")
    assert client.patch(f"/users/{ops_id}", json={"is_active": False}, headers=as_admin).status_code == 200
    assert client.get("/cases", headers=ops_headers).status_code == 401
    # Same answer as a wrong password, so a disabled account does not confirm the password.
    right = client.post("/auth/login", json={"email": "ops@finops.local", "password": "DemoPass123!"})
    wrong = client.post("/auth/login", json={"email": "ops@finops.local", "password": "nope"})
    assert right.status_code == wrong.status_code == 401
    assert right.json() == wrong.json()

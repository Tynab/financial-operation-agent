from decimal import Decimal

import pytest

from app import policy


@pytest.mark.parametrize(
    ("amount", "currency", "expected"),
    [
        ("4999999", "VND", False),
        ("5000000", "VND", True),
        ("199.99", "USD", False),
        ("200", "USD", True),
        ("1", "EUR", True),  # unknown currency fails closed
    ],
)
def test_high_value_threshold_per_currency(amount, currency, expected):
    assert policy.is_high_value(Decimal(amount), currency) is expected


def test_small_dispute_with_transaction_stays_in_review():
    r = policy.evaluate("payment_dispute", Decimal("100000"), "VND", "TXN-1")
    assert (r.status, r.draft_action, r.risk_score) == ("in_review", "temporary_hold", 35)


def test_dispute_without_transaction_needs_approver():
    r = policy.evaluate("payment_dispute", Decimal("100000"), "VND", None)
    assert r.status == "review_required"
    assert r.draft_action == "refund_draft"
    assert r.risk_score == 60


def test_high_value_usd_claim_needs_approver():
    r = policy.evaluate("motor_claim", Decimal("1500"), "USD", None)
    assert (r.status, r.draft_action, r.risk_score) == ("review_required", "case_package", 70)


def test_risk_is_capped():
    r = policy.evaluate("payment_dispute", Decimal("99000000"), "VND", None)
    assert r.risk_score == policy.MAX_RISK

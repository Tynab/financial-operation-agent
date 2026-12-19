"""Deterministic policy engine.

Deliberately independent from any LLM output: the risk score, the next status
and the draft action are pure functions of the case data, so they can be
reviewed, tested and audited.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# Amounts at or above these values need an independent approver.
# 200 USD is roughly 5,000,000 VND, so both currencies use the same bar.
HIGH_VALUE_THRESHOLDS: dict[str, Decimal] = {"VND": Decimal("5000000"), "USD": Decimal("200")}
SUPPORTED_CURRENCIES = tuple(HIGH_VALUE_THRESHOLDS)

BASE_RISK = 35
HIGH_VALUE_RISK = 35
MISSING_TRANSACTION_RISK = 25
MAX_RISK = 95

GATED_RECOMMENDATION = (
    "Policy gate triggered: independent approver required before any financial action. "
    "Review evidence and KYC/ledger match."
)
STANDARD_RECOMMENDATION = (
    "Initial checks complete. Agent created a non-financial draft; analyst should validate evidence."
)


@dataclass(frozen=True)
class PolicyResult:
    risk_score: int
    status: str
    draft_action: str
    recommendation: str
    high_value: bool
    missing_transaction: bool


def is_high_value(amount: Decimal, currency: str) -> bool:
    threshold = HIGH_VALUE_THRESHOLDS.get(currency)
    # Unknown currency: fail closed and require an approver.
    return threshold is None or Decimal(amount) >= threshold


def evaluate(case_type: str, amount: Decimal, currency: str, transaction_id: str | None) -> PolicyResult:
    high_value = is_high_value(amount, currency)
    missing_txn = case_type == "payment_dispute" and not transaction_id
    risk = min(
        MAX_RISK,
        BASE_RISK + (HIGH_VALUE_RISK if high_value else 0) + (MISSING_TRANSACTION_RISK if missing_txn else 0),
    )
    if high_value or missing_txn:
        return PolicyResult(
            risk_score=risk,
            status="review_required",
            draft_action="refund_draft" if case_type == "payment_dispute" else "case_package",
            recommendation=GATED_RECOMMENDATION,
            high_value=high_value,
            missing_transaction=missing_txn,
        )
    return PolicyResult(
        risk_score=risk,
        status="in_review",
        draft_action="temporary_hold" if case_type == "payment_dispute" else "case_package",
        recommendation=STANDARD_RECOMMENDATION,
        high_value=high_value,
        missing_transaction=missing_txn,
    )

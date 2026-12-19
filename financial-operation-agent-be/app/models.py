from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class CaseStatus(StrEnum):
    new = "new"
    in_review = "in_review"
    review_required = "review_required"
    approved = "approved"
    rejected = "rejected"
    closed = "closed"
    escalated = "escalated"


class CaseType(StrEnum):
    beneficiary_change = "beneficiary_change"
    payment_dispute = "payment_dispute"
    motor_claim = "motor_claim"


class Role(StrEnum):
    operations = "operations"
    analyst = "analyst"
    approver = "approver"
    compliance = "compliance"
    admin = "admin"


# A case can be (re-)analysed only before a human has decided it.
ANALYSABLE_STATUSES = {CaseStatus.new.value, CaseStatus.in_review.value, CaseStatus.review_required.value}
# Escalated cases go to a more senior approver, so they can still be decided.
DECIDABLE_STATUSES = {CaseStatus.in_review.value, CaseStatus.review_required.value, CaseStatus.escalated.value}


class FinancialCase(Base):
    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    case_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default=CaseStatus.new.value, index=True)
    customer_name: Mapped[str] = mapped_column(String(120))
    customer_ref: Mapped[str] = mapped_column(String(80))
    transaction_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(5), default="VND")
    description: Mapped[str] = mapped_column(Text)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_action: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    analysed_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    # Optimistic locking: an UPDATE only succeeds if nobody changed the row since it was read.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}

    audits: Mapped[list[AuditEvent]] = relationship(back_populates="case", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(30), default=Role.operations.value)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Bumped on password change/reset and deactivation; tokens carrying an older value stop working.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    # Set when an admin creates or resets the account; the user must pick their own password first.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    actor: Mapped[str] = mapped_column(String(160))
    event_type: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[FinancialCase] = relationship(back_populates="audits")


class UserAuditEvent(Base):
    """Append-only trail of account changes (creation, role, activation, password resets)."""

    __tablename__ = "user_audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(160))
    target_email: Mapped[str] = mapped_column(String(160), index=True)
    event_type: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

"""Financial Case Operations API.

Run migrations with ``python -m app.migrate``, then start the server with
``uvicorn app.main:create_app --factory`` so configuration is read (and
validated) at start-up.
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from . import policy
from .config import Settings
from .db import build_engine, build_sessionmaker
from .migrate import upgrade as run_migrations
from .models import (
    ANALYSABLE_STATUSES,
    DECIDABLE_STATUSES,
    AuditEvent,
    CaseStatus,
    FinancialCase,
    Role,
    User,
    UserAuditEvent,
)
from .schemas import (
    Analyse,
    ChangePassword,
    CreateCase,
    CreateUser,
    Decision,
    Login,
    Register,
    ResetPassword,
    UserUpdate,
)
from .security import LoginRateLimiter, decode_token, hash_password, issue_token, verify_password

logger = logging.getLogger("finops")

DEMO_PASSWORD = "DemoPass123!"
DEMO_USERS = [
    ("FinOps Admin", "admin@finops.local", Role.admin),
    ("Approver Demo", "approver@finops.local", Role.approver),
    ("Analyst Demo", "analyst@finops.local", Role.analyst),
    ("Operations Demo", "ops@finops.local", Role.operations),
    ("Compliance Demo", "compliance@finops.local", Role.compliance),
]
REFERENCE_PREFIX = {"payment_dispute": "DIS", "beneficiary_change": "BEN", "motor_claim": "CLM"}
ALL_ROLES = tuple(r.value for r in Role)
PII_READERS = ("approver", "compliance", "admin")
# Audit events whose actor took part in preparing a case and so may not decide it.
PARTICIPATION_EVENTS = ("case_created", "policy_evaluated", "case_escalated")
PASSWORD_CHANGE_PATHS = {"/auth/me", "/auth/change-password"}

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
# Runs of 6+ digits, optionally separated by spaces, dots or dashes: phone, ID, card and account numbers.
LONG_NUMBER_RE = re.compile(r"\d(?:[ .\-]?\d){5,}")


# ---------------------------------------------------------------- helpers


def mask(value: str, visible: int = 4) -> str:
    """Keep at most `visible` trailing characters, and never more than a third of the value."""
    keep = min(visible, len(value) // 3)
    return "•" * (len(value) - keep) + (value[-keep:] if keep else "")


def redact_text(text_value: str) -> str:
    """Mask emails and long digit runs in free text such as the case description."""

    def _number(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group())
        return "•" * (len(digits) - 3) + digits[-3:]

    return LONG_NUMBER_RE.sub(_number, EMAIL_RE.sub("[email]", text_value))


def serialize_case(c: FinancialCase) -> dict:
    return {
        "id": c.id,
        "reference": c.reference,
        "case_type": c.case_type,
        "status": c.status,
        "customer_name": c.customer_name[0] + "***",
        "customer_ref": mask(c.customer_ref),
        "transaction_id": mask(c.transaction_id) if c.transaction_id else None,
        "amount": float(c.amount),
        "currency": c.currency,
        "description": redact_text(c.description),
        "risk_score": c.risk_score,
        "recommendation": c.recommendation,
        "draft_action": c.draft_action,
        "created_by": c.created_by,
        "analysed_by": c.analysed_by,
        "decided_by": c.decided_by,
        "version": c.version,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


def serialize_user(u: User) -> dict:
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "is_active": u.is_active,
        "must_change_password": u.must_change_password,
    }


def audit(db: Session, case_id: int, actor: str, kind: str, detail: str) -> None:
    db.add(AuditEvent(case_id=case_id, actor=actor, event_type=kind, detail=detail))


def user_audit(db: Session, actor: str, target: str, kind: str, detail: str) -> None:
    db.add(UserAuditEvent(actor=actor, target_email=target, event_type=kind, detail=detail))


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def demo_cases() -> list[FinancialCase]:
    return [
        FinancialCase(
            reference="DIS-2026-0042",
            case_type="payment_dispute",
            status="review_required",
            customer_name="Nguyen Minh Anh",
            customer_ref="CIF-849201",
            transaction_id="TXN-983472198",
            amount=Decimal("2850000"),
            currency="VND",
            description="Khách hàng không nhận ra giao dịch thanh toán QR tại merchant ACME.",
            risk_score=72,
            recommendation=(
                "Evidence merchant chưa đầy đủ và giá trị vượt ngưỡng auto-review. "
                "Đề xuất temporary hold, yêu cầu bổ sung hóa đơn."
            ),
            draft_action="temporary_hold",
            created_by="system",
            analysed_by="system",
        ),
        FinancialCase(
            reference="BEN-2026-0017",
            case_type="beneficiary_change",
            status="in_review",
            customer_name="Tran Quang Huy",
            customer_ref="CIF-102948",
            amount=Decimal("12500000"),
            currency="VND",
            description="Yêu cầu đổi người thụ hưởng cho lệnh chuyển tiền định kỳ.",
            risk_score=48,
            recommendation="Đối chiếu người thụ hưởng với nguồn KYC đã xác minh trước khi tạo transfer draft.",
            draft_action="transfer_draft",
            created_by="system",
            analysed_by="system",
        ),
        FinancialCase(
            reference="CLM-2026-0088",
            case_type="motor_claim",
            status="new",
            customer_name="Le Thu Ha",
            customer_ref="POL-771-0902",
            amount=Decimal("18000000"),
            currency="VND",
            description="Khiếu nại bảo hiểm xe sau va chạm, đang chờ ảnh hiện trường.",
            risk_score=31,
            created_by="system",
        ),
    ]


# ------------------------------------------------------------- app factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = build_engine(settings.database_url)
    SessionLocal = build_sessionmaker(engine)
    limiter = LoginRateLimiter(settings.login_max_attempts, settings.login_window_seconds)
    # Spend the same time on unknown emails as on wrong passwords.
    dummy_hash = hash_password(secrets.token_urlsafe(16), settings.password_hash_iterations)

    def seed(db: Session) -> None:
        if settings.bootstrap_admin_email and not db.scalar(
            select(User.id).where(User.email == settings.bootstrap_admin_email)
        ):
            db.add(
                User(
                    name="Administrator",
                    email=settings.bootstrap_admin_email,
                    password_hash=hash_password(
                        settings.bootstrap_admin_password or "", settings.password_hash_iterations
                    ),
                    role=Role.admin.value,
                )
            )
            user_audit(db, "system", settings.bootstrap_admin_email, "user_created", "Bootstrap admin")
        if settings.seed_demo_data:
            for name, email, role in DEMO_USERS:
                if not db.scalar(select(User.id).where(User.email == email)):
                    db.add(
                        User(
                            name=name,
                            email=email,
                            password_hash=hash_password(DEMO_PASSWORD, settings.password_hash_iterations),
                            role=role.value,
                        )
                    )
            if not db.scalar(select(FinancialCase.id).limit(1)):
                samples = demo_cases()
                db.add_all(samples)
                db.flush()
                for c in samples:
                    audit(db, c.id, "system", "case_created", "Case seeded for demonstration")
        try:
            db.commit()
        except IntegrityError:
            # Another worker seeded the same rows at the same moment.
            db.rollback()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.auto_migrate:
            run_migrations(engine)
        with SessionLocal() as db:
            seed(db)
        yield
        engine.dispose()

    docs = settings.enable_docs
    app = FastAPI(
        title="Financial Case Operations API",
        version="1.2.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = SessionLocal
    app.state.login_limiter = limiter
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )

    # ------------------------------------------------------- dependencies
    bearer = HTTPBearer(auto_error=False)

    def db_session() -> Iterator[Session]:
        with SessionLocal() as db:
            yield db

    def authenticated_user(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
        db: Session = Depends(db_session),
    ) -> User:
        if not credentials:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
        decoded = decode_token(credentials.credentials, settings.jwt_secret)
        user = db.get(User, decoded[0]) if decoded else None
        if not user or not user.is_active or decoded[1] != user.token_version:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
        return user

    def current_user(request: Request, user: User = Depends(authenticated_user)) -> User:
        if user.must_change_password and request.url.path not in PASSWORD_CHANGE_PATHS:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Password change required")
        return user

    def role_required(*roles: str) -> Callable[..., User]:
        def check(user: User = Depends(current_user)) -> User:
            if user.role not in roles:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Role is not authorised for this operation")
            return user

        return check

    def get_case(db: Session, case_id: int) -> FinancialCase:
        c = db.get(FinancialCase, case_id)
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
        return c

    def check_version(c: FinancialCase, expected: int | None) -> None:
        if expected is not None and expected != c.version:
            raise HTTPException(status.HTTP_409_CONFLICT, "Case was changed by someone else. Reload and try again.")

    def commit_or_conflict(db: Session) -> None:
        try:
            db.commit()
        except StaleDataError:
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Case was changed by someone else. Reload and try again."
            ) from None

    def participants(db: Session, c: FinancialCase) -> set[str]:
        """Everyone who created, analysed or escalated the case, from the append-only audit trail."""
        actors = set(
            db.scalars(
                select(AuditEvent.actor).where(
                    AuditEvent.case_id == c.id, AuditEvent.event_type.in_(PARTICIPATION_EVENTS)
                )
            )
        )
        return actors | {a for a in (c.created_by, c.analysed_by) if a}

    def token_response(user: User) -> dict:
        return {
            "access_token": issue_token(
                user.id, user.email, user.role, user.token_version, settings.jwt_secret, settings.token_ttl_hours
            ),
            "token_type": "bearer",
            "user": me_payload(user),
        }

    def me_payload(user: User) -> dict:
        return {
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "must_change_password": user.must_change_password,
        }

    def active_admins(db: Session) -> int:
        return db.scalar(
            select(func.count()).select_from(User).where(User.role == Role.admin.value, User.is_active.is_(True))
        )

    # ------------------------------------------------------------- routes
    @app.get("/health")
    def health() -> JSONResponse:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # pragma: no cover - only when the database is down
            logger.exception("Database health check failed")
            return JSONResponse({"status": "degraded", "database": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok", "database": "ok"})

    @app.get("/meta")
    def meta() -> dict:
        return {"allow_registration": settings.allow_registration, "demo_mode": settings.seed_demo_data}

    @app.post("/auth/register", status_code=status.HTTP_201_CREATED)
    def register(payload: Register, db: Session = Depends(db_session)) -> dict:
        if not settings.allow_registration:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Self-registration is disabled. Ask an administrator.")
        user = User(
            name=payload.name,
            email=payload.email,
            password_hash=hash_password(payload.password, settings.password_hash_iterations),
            role=Role.operations.value,
        )
        db.add(user)
        user_audit(db, payload.email, payload.email, "user_registered", "Self-registration as operations")
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered") from None
        return token_response(user)

    @app.post("/auth/login")
    def login(payload: Login, request: Request, db: Session = Depends(db_session)) -> dict:
        ip, email = client_ip(request), payload.email
        wait = limiter.acquire(ip, email)
        if wait:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many sign-in attempts. Try again later.",
                headers={"Retry-After": str(wait)},
            )
        user = db.scalar(select(User).where(User.email == email))
        valid = verify_password(payload.password, user.password_hash if user else dummy_hash)
        # A disabled account answers exactly like a wrong password, so it reveals nothing.
        if not user or not valid or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
        limiter.succeeded(ip, email)
        if not user.password_hash.startswith(f"pbkdf2_sha256${settings.password_hash_iterations}$"):
            # Upgrade hashes created with an older iteration count.
            user.password_hash = hash_password(payload.password, settings.password_hash_iterations)
            db.commit()
        return token_response(user)

    @app.get("/auth/me")
    def me(user: User = Depends(current_user)) -> dict:
        return me_payload(user)

    @app.post("/auth/change-password")
    def change_password(
        payload: ChangePassword, user: User = Depends(current_user), db: Session = Depends(db_session)
    ) -> dict:
        if not verify_password(payload.current_password, user.password_hash):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
        if payload.new_password == payload.current_password:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password you have not used here")
        user.password_hash = hash_password(payload.new_password, settings.password_hash_iterations)
        user.must_change_password = False
        user.token_version += 1  # signs out every other session
        user_audit(db, user.email, user.email, "password_changed", "Changed own password")
        db.commit()
        return token_response(user)

    @app.get("/cases")
    def list_cases(
        status_filter: list[CaseStatus] | None = Query(default=None, alias="status"),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        _: User = Depends(current_user),
        db: Session = Depends(db_session),
    ) -> list[dict]:
        query = select(FinancialCase).order_by(FinancialCase.updated_at.desc(), FinancialCase.id.desc())
        if status_filter:
            query = query.where(FinancialCase.status.in_([s.value for s in status_filter]))
        return [serialize_case(c) for c in db.scalars(query.limit(limit).offset(offset)).all()]

    @app.get("/cases/{case_id}")
    def read_case(case_id: int, _: User = Depends(current_user), db: Session = Depends(db_session)) -> dict:
        return serialize_case(get_case(db, case_id))

    @app.get("/cases/{case_id}/pii")
    def reveal_pii(
        case_id: int, user: User = Depends(role_required(*PII_READERS)), db: Session = Depends(db_session)
    ) -> dict:
        c = get_case(db, case_id)
        audit(db, c.id, user.email, "pii_revealed", "Unmasked customer data viewed")
        db.commit()
        return {
            "customer_name": c.customer_name,
            "customer_ref": c.customer_ref,
            "transaction_id": c.transaction_id,
            "description": c.description,
        }

    @app.post("/cases", status_code=status.HTTP_201_CREATED)
    def create_case(
        payload: CreateCase,
        user: User = Depends(role_required("operations", "analyst", "admin")),
        db: Session = Depends(db_session),
    ) -> dict:
        data = payload.model_dump()
        data["case_type"] = payload.case_type.value
        # Temporary unique value, replaced below by a reference built from the row id.
        c = FinancialCase(reference=f"TMP-{secrets.token_hex(8)}", created_by=user.email, **data)
        db.add(c)
        db.flush()
        c.reference = f"{REFERENCE_PREFIX[c.case_type]}-{datetime.now(UTC).year}-{c.id:06d}"
        audit(db, c.id, user.email, "case_created", "Case created; customer data masked in UI")
        db.commit()
        return serialize_case(c)

    @app.post("/cases/{case_id}/analyse")
    def analyse(
        case_id: int,
        payload: Analyse | None = Body(default=None),
        user: User = Depends(role_required("operations", "analyst", "admin")),
        db: Session = Depends(db_session),
    ) -> dict:
        c = get_case(db, case_id)
        check_version(c, payload.version if payload else None)
        if c.status not in ANALYSABLE_STATUSES:
            raise HTTPException(status.HTTP_409_CONFLICT, "Decided cases cannot be re-analysed")
        result = policy.evaluate(c.case_type, c.amount, c.currency, c.transaction_id)
        c.risk_score = result.risk_score
        c.status = result.status
        c.draft_action = result.draft_action
        c.recommendation = result.recommendation
        c.analysed_by = user.email
        audit(
            db,
            c.id,
            user.email,
            "policy_evaluated",
            f"Policy evaluation completed: risk={c.risk_score}; draft only, no release endpoint invoked",
        )
        commit_or_conflict(db)
        return serialize_case(c)

    @app.post("/cases/{case_id}/decision")
    def decision(
        case_id: int,
        payload: Decision,
        user: User = Depends(role_required("approver", "admin")),
        db: Session = Depends(db_session),
    ) -> dict:
        c = get_case(db, case_id)
        check_version(c, payload.version)
        if c.status not in DECIDABLE_STATUSES:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only reviewed or escalated cases can be decided")
        if payload.decision == c.status:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Case is already {c.status}")
        if c.status == CaseStatus.escalated.value and user.role != Role.admin.value:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Escalated cases need a decision from an admin")
        if user.email in participants(db, c):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Segregation of duties: people who created, analysed or escalated a case cannot decide it",
            )
        c.status = payload.decision
        c.decided_by = user.email
        kind = "case_escalated" if payload.decision == CaseStatus.escalated.value else "human_decision"
        audit(db, c.id, user.email, kind, f"{payload.decision}: {payload.note or 'No note'}")
        commit_or_conflict(db)
        return serialize_case(c)

    @app.get("/cases/{case_id}/audit")
    def case_audit(
        case_id: int,
        _: User = Depends(role_required(*ALL_ROLES)),
        db: Session = Depends(db_session),
    ) -> list[dict]:
        get_case(db, case_id)
        events = db.scalars(
            select(AuditEvent)
            .where(AuditEvent.case_id == case_id)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        ).all()
        return [
            {"id": e.id, "actor": e.actor, "event_type": e.event_type, "detail": e.detail, "created_at": e.created_at}
            for e in events
        ]

    # ---------------------------------------------------------------- users
    @app.get("/users")
    def list_users(_: User = Depends(role_required("admin")), db: Session = Depends(db_session)) -> list[dict]:
        return [serialize_user(u) for u in db.scalars(select(User).order_by(User.id)).all()]

    @app.get("/users/audit")
    def users_audit(
        limit: int = Query(default=200, ge=1, le=1000),
        _: User = Depends(role_required("admin", "compliance")),
        db: Session = Depends(db_session),
    ) -> list[dict]:
        events = db.scalars(
            select(UserAuditEvent).order_by(UserAuditEvent.created_at.desc(), UserAuditEvent.id.desc()).limit(limit)
        ).all()
        return [
            {
                "id": e.id,
                "actor": e.actor,
                "target_email": e.target_email,
                "event_type": e.event_type,
                "detail": e.detail,
                "created_at": e.created_at,
            }
            for e in events
        ]

    @app.post("/users", status_code=status.HTTP_201_CREATED)
    def create_user(
        payload: CreateUser, admin: User = Depends(role_required("admin")), db: Session = Depends(db_session)
    ) -> dict:
        user = User(
            name=payload.name,
            email=payload.email,
            password_hash=hash_password(payload.password, settings.password_hash_iterations),
            role=payload.role.value,
            must_change_password=True,
        )
        db.add(user)
        user_audit(db, admin.email, payload.email, "user_created", f"Created with role {payload.role.value}")
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered") from None
        return serialize_user(user)

    @app.post("/users/{user_id}/reset-password")
    def reset_password(
        user_id: int,
        payload: ResetPassword,
        admin: User = Depends(role_required("admin")),
        db: Session = Depends(db_session),
    ) -> dict:
        target = db.get(User, user_id)
        if not target:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
        if target.id == admin.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use change-password for your own account")
        target.password_hash = hash_password(payload.password, settings.password_hash_iterations)
        target.must_change_password = True
        target.token_version += 1
        user_audit(db, admin.email, target.email, "password_reset", "Temporary password set by admin")
        db.commit()
        return serialize_user(target)

    @app.patch("/users/{user_id}")
    def update_user(
        user_id: int,
        payload: UserUpdate,
        admin: User = Depends(role_required("admin")),
        db: Session = Depends(db_session),
    ) -> dict:
        target = db.get(User, user_id)
        if not target:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
        new_role = payload.role.value if payload.role is not None else target.role
        new_active = payload.is_active if payload.is_active is not None else target.is_active
        loses_admin = (
            target.role == Role.admin.value and target.is_active and (new_role != Role.admin.value or not new_active)
        )
        if loses_admin and target.id == admin.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot remove your own admin access")
        if loses_admin and active_admins(db) <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "At least one active admin must remain")
        if new_role != target.role:
            user_audit(db, admin.email, target.email, "role_changed", f"{target.role} -> {new_role}")
            target.role = new_role
        if new_active != target.is_active:
            user_audit(db, admin.email, target.email, "user_activated" if new_active else "user_deactivated", "")
            target.is_active = new_active
            target.token_version += 1
        db.commit()
        return serialize_user(target)

    return app

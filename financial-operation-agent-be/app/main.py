"""Financial Case Operations API.

Run with ``uvicorn app.main:create_app --factory`` so configuration is read
(and validated) when the server starts.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from . import policy
from .config import Settings
from .db import build_engine, build_sessionmaker
from .models import (
    ANALYSABLE_STATUSES,
    DECIDABLE_STATUSES,
    AuditEvent,
    Base,
    CaseStatus,
    FinancialCase,
    Role,
    User,
)
from .schemas import CreateCase, Decision, Login, Register, UserUpdate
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


# ---------------------------------------------------------------- helpers


def mask(value: str, visible: int = 4) -> str:
    if len(value) <= visible:
        return "•" * len(value)
    return "•" * (len(value) - visible) + value[-visible:]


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
        "description": c.description,
        "risk_score": c.risk_score,
        "recommendation": c.recommendation,
        "draft_action": c.draft_action,
        "created_by": c.created_by,
        "analysed_by": c.analysed_by,
        "decided_by": c.decided_by,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


def serialize_user(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "is_active": u.is_active}


def audit(db: Session, case_id: int, actor: str, kind: str, detail: str) -> None:
    db.add(AuditEvent(case_id=case_id, actor=actor, event_type=kind, detail=detail))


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
            logger.info("Bootstrap admin %s created", settings.bootstrap_admin_email)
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
        db.commit()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        Base.metadata.create_all(engine)
        with SessionLocal() as db:
            seed(db)
        yield
        engine.dispose()

    app = FastAPI(title="Financial Case Operations API", version="1.1.0", lifespan=lifespan)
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

    def current_user(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
        db: Session = Depends(db_session),
    ) -> User:
        if not credentials:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
        user_id = decode_token(credentials.credentials, settings.jwt_secret)
        user = db.get(User, user_id) if user_id is not None else None
        if not user or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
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

    def commit_or_conflict(db: Session) -> None:
        try:
            db.commit()
        except StaleDataError:
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Case was changed by someone else. Reload and try again."
            ) from None

    def token_response(user: User) -> dict:
        return {
            "access_token": issue_token(user.id, user.email, user.role, settings.jwt_secret, settings.token_ttl_hours),
            "token_type": "bearer",
            "user": {"name": user.name, "email": user.email, "role": user.role},
        }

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
        if db.scalar(select(User.id).where(User.email == payload.email)):
            raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
        user = User(
            name=payload.name,
            email=payload.email,
            password_hash=hash_password(payload.password, settings.password_hash_iterations),
            role=Role.operations.value,
        )
        db.add(user)
        db.commit()
        return token_response(user)

    @app.post("/auth/login")
    def login(payload: Login, request: Request, db: Session = Depends(db_session)) -> dict:
        ip, email = client_ip(request), payload.email
        wait = limiter.retry_after(ip, email)
        if wait:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many failed sign-in attempts. Try again later.",
                headers={"Retry-After": str(wait)},
            )
        user = db.scalar(select(User).where(User.email == email))
        valid = verify_password(payload.password, user.password_hash if user else dummy_hash)
        if not user or not valid:
            limiter.record_failure(ip, email)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
        if not user.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled")
        limiter.reset(ip, email)
        if not user.password_hash.startswith(f"pbkdf2_sha256${settings.password_hash_iterations}$"):
            # Upgrade hashes created with the original 120k-iteration format.
            user.password_hash = hash_password(payload.password, settings.password_hash_iterations)
            db.commit()
        return token_response(user)

    @app.get("/auth/me")
    def me(user: User = Depends(current_user)) -> dict:
        return {"name": user.name, "email": user.email, "role": user.role}

    @app.get("/cases")
    def list_cases(
        status_filter: CaseStatus | None = Query(default=None, alias="status"),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        _: User = Depends(current_user),
        db: Session = Depends(db_session),
    ) -> list[dict]:
        query = select(FinancialCase).order_by(FinancialCase.updated_at.desc(), FinancialCase.id.desc())
        if status_filter:
            query = query.where(FinancialCase.status == status_filter.value)
        return [serialize_case(c) for c in db.scalars(query.limit(limit).offset(offset)).all()]

    @app.get("/cases/{case_id}")
    def read_case(case_id: int, _: User = Depends(current_user), db: Session = Depends(db_session)) -> dict:
        return serialize_case(get_case(db, case_id))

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
        year = datetime.now(UTC).year
        c.reference = f"{REFERENCE_PREFIX[c.case_type]}-{year}-{c.id:06d}"
        audit(db, c.id, user.email, "case_created", "Case created; customer data masked in UI")
        db.commit()
        return serialize_case(c)

    @app.post("/cases/{case_id}/analyse")
    def analyse(
        case_id: int,
        user: User = Depends(role_required("operations", "analyst", "admin")),
        db: Session = Depends(db_session),
    ) -> dict:
        c = get_case(db, case_id)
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
        if c.status not in DECIDABLE_STATUSES:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only reviewed or escalated cases can be decided")
        if payload.decision == c.status:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Case is already {c.status}")
        if user.email in {c.created_by, c.analysed_by}:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Segregation of duties: the person who created or analysed a case cannot decide it",
            )
        c.status = payload.decision
        c.decided_by = user.email
        audit(db, c.id, user.email, "human_decision", f"{payload.decision}: {payload.note or 'No note'}")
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

    @app.get("/users")
    def list_users(_: User = Depends(role_required("admin")), db: Session = Depends(db_session)) -> list[dict]:
        return [serialize_user(u) for u in db.scalars(select(User).order_by(User.id)).all()]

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
        removes_own_admin = (payload.role is not None and payload.role.value != Role.admin.value) or (
            payload.is_active is False
        )
        if target.id == admin.id and removes_own_admin:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot remove your own admin access")
        if payload.role is not None:
            target.role = payload.role.value
        if payload.is_active is not None:
            target.is_active = payload.is_active
        db.commit()
        logger.info(
            "User %s updated by %s: role=%s active=%s", target.email, admin.email, target.role, target.is_active
        )
        return serialize_user(target)

    return app

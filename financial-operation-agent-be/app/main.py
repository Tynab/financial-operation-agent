import os
import hashlib
import secrets
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import jwt
from fastapi import Depends, FastAPI, HTTPException, Header, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://financial:financial@db:5432/financial_ops")
JWT_SECRET = os.getenv("JWT_SECRET", "change-this-demo-secret-in-production")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)

class Base(DeclarativeBase): pass
class CaseStatus(str, Enum): new="new"; in_review="in_review"; review_required="review_required"; approved="approved"; rejected="rejected"; closed="closed"; escalated="escalated"
class CaseType(str, Enum): beneficiary_change="beneficiary_change"; payment_dispute="payment_dispute"; motor_claim="motor_claim"

class FinancialCase(Base):
    __tablename__="cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    case_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="new")
    customer_name: Mapped[str] = mapped_column(String(120))
    customer_ref: Mapped[str] = mapped_column(String(80))
    transaction_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(5), default="VND")
    description: Mapped[str] = mapped_column(Text)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    recommendation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    draft_action: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    audits: Mapped[list["AuditEvent"]] = relationship(back_populates="case", cascade="all, delete-orphan")
class User(Base):
    __tablename__="users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(30), default="operations")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
class AuditEvent(Base):
    __tablename__="audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    actor: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    case: Mapped[FinancialCase] = relationship(back_populates="audits")

def db_session():
    with SessionLocal() as db: yield db
bearer = HTTPBearer(auto_error=False)
def hash_password(password: str):
    salt=secrets.token_hex(16)
    digest=hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),120000).hex()
    return f"{salt}${digest}"
def verify_password(password: str, stored: str):
    salt,digest=stored.split("$",1)
    candidate=hashlib.pbkdf2_hmac("sha256",password.encode(),salt.encode(),120000).hex()
    return secrets.compare_digest(candidate,digest)
def issue_token(user: User):
    return jwt.encode({"sub":str(user.id),"email":user.email,"role":user.role,"exp":datetime.now(timezone.utc).timestamp()+8*3600},JWT_SECRET,algorithm="HS256")
def current_user(credentials: HTTPAuthorizationCredentials=Depends(bearer), db: Session=Depends(db_session)):
    if not credentials: raise HTTPException(status_code=401, detail="Authentication required")
    try: payload=jwt.decode(credentials.credentials,JWT_SECRET,algorithms=["HS256"]); user=db.get(User,int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError): user=None
    if not user: raise HTTPException(status_code=401, detail="Invalid or expired session")
    return user
def role_required(*roles):
    def check(user: User=Depends(current_user)):
        if user.role not in roles: raise HTTPException(status_code=403, detail="Role is not authorised for this operation")
        return user.email
    return check
def mask(value: str, visible: int = 4): return "•" * max(0, len(value)-visible) + value[-visible:]
def serialize(c: FinancialCase):
    return {"id":c.id,"reference":c.reference,"case_type":c.case_type,"status":c.status,"customer_name":c.customer_name[0]+"***","customer_ref":mask(c.customer_ref),"transaction_id":mask(c.transaction_id) if c.transaction_id else None,"amount":c.amount,"currency":c.currency,"description":c.description,"risk_score":c.risk_score,"recommendation":c.recommendation,"draft_action":c.draft_action,"created_at":c.created_at}
def audit(db, case_id, actor, kind, detail): db.add(AuditEvent(case_id=case_id, actor=actor, event_type=kind, detail=detail))

class CreateCase(BaseModel):
    case_type: CaseType; customer_name: str = Field(min_length=2); customer_ref: str; transaction_id: Optional[str]=None
    amount: float = Field(gt=0); currency: str="VND"; description: str=Field(min_length=10)
class Decision(BaseModel): decision: str; note: str = ""
class Register(BaseModel): name: str=Field(min_length=2,max_length=120); email: str; password: str=Field(min_length=8,max_length=128)
class Login(BaseModel): email: str; password: str

app=FastAPI(title="Financial Case Operations API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not db.scalar(select(User.id).limit(1)):
            db.add(User(name="FinOps Admin",email="admin@finops.local",password_hash=hash_password("DemoPass123!"),role="admin")); db.commit()
        if not db.scalar(select(FinancialCase.id).limit(1)):
            samples=[FinancialCase(reference="DIS-2026-0042",case_type="payment_dispute",status="review_required",customer_name="Nguyen Minh Anh",customer_ref="CIF-849201",transaction_id="TXN-983472198",amount=2850000,currency="VND",description="Khách hàng không nhận ra giao dịch thanh toán QR tại merchant ACME.",risk_score=72,recommendation="Evidence merchant chưa đầy đủ và giá trị vượt ngưỡng auto-review. Đề xuất temporary hold, yêu cầu bổ sung hóa đơn.",draft_action="temporary_hold"),FinancialCase(reference="BEN-2026-0017",case_type="beneficiary_change",status="in_review",customer_name="Tran Quang Huy",customer_ref="CIF-102948",amount=12500000,currency="VND",description="Yêu cầu đổi người thụ hưởng cho lệnh chuyển tiền định kỳ.",risk_score=48,recommendation="Đối chiếu người thụ hưởng với nguồn KYC đã xác minh trước khi tạo transfer draft.",draft_action="transfer_draft"),FinancialCase(reference="CLM-2026-0088",case_type="motor_claim",status="new",customer_name="Le Thu Ha",customer_ref="POL-771-0902",amount=18000000,currency="VND",description="Khiếu nại bảo hiểm xe sau va chạm, đang chờ ảnh hiện trường.",risk_score=31)]
            db.add_all(samples); db.flush()
            for c in samples: audit(db,c.id,"system","case_created","Case seeded for demonstration")
            db.commit()

@app.get("/health")
def health(): return {"status":"ok"}
@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload:Register, db:Session=Depends(db_session)):
    email=payload.email.lower().strip()
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Email is already registered")
    user=User(name=payload.name.strip(),email=email,password_hash=hash_password(payload.password),role="operations")
    db.add(user); db.commit(); db.refresh(user)
    return {"access_token":issue_token(user),"token_type":"bearer","user":{"name":user.name,"email":user.email,"role":user.role}}
@app.post("/auth/login")
def login(payload:Login, db:Session=Depends(db_session)):
    user=db.scalar(select(User).where(User.email==payload.email.lower().strip()))
    if not user or not verify_password(payload.password,user.password_hash): raise HTTPException(401,"Invalid email or password")
    return {"access_token":issue_token(user),"token_type":"bearer","user":{"name":user.name,"email":user.email,"role":user.role}}
@app.get("/auth/me")
def me(user:User=Depends(current_user)): return {"name":user.name,"email":user.email,"role":user.role}
@app.get("/cases")
def list_cases(user:User=Depends(current_user), db: Session=Depends(db_session)):
    return [serialize(c) for c in db.scalars(select(FinancialCase).order_by(FinancialCase.updated_at.desc())).all()]
@app.post("/cases", status_code=status.HTTP_201_CREATED)
def create_case(payload: CreateCase, actor: str=Depends(role_required("operations","analyst","admin")), db: Session=Depends(db_session)):
    ref=f"{payload.case_type[:3].upper()}-{datetime.now().year}-{datetime.now().strftime('%H%M%S')}"
    c=FinancialCase(reference=ref, **payload.model_dump()); db.add(c); db.flush(); audit(db,c.id,actor,"case_created","Case created; customer data masked in UI"); db.commit(); db.refresh(c); return serialize(c)
@app.post("/cases/{case_id}/analyse")
def analyse(case_id:int, actor: str=Depends(role_required("operations","analyst","admin")), db:Session=Depends(db_session)):
    c=db.get(FinancialCase,case_id)
    if not c: raise HTTPException(404,"Case not found")
    # Deterministic policy engine — deliberately independent from any LLM output.
    high_value=c.amount>=5000000; missing_txn=c.case_type=="payment_dispute" and not c.transaction_id
    c.risk_score=min(95, 35+(35 if high_value else 0)+(25 if missing_txn else 0))
    if high_value or missing_txn:
        c.status="review_required"; c.draft_action="refund_draft" if c.case_type=="payment_dispute" else "case_package"; c.recommendation="Policy gate triggered: independent approver required before any financial action. Review evidence and KYC/ledger match."
    else:
        c.status="in_review"; c.draft_action="temporary_hold" if c.case_type=="payment_dispute" else "case_package"; c.recommendation="Initial checks complete. Agent created a non-financial draft; analyst should validate evidence."
    audit(db,c.id,actor,"policy_evaluated",f"Policy evaluation completed: risk={c.risk_score}; draft only, no release endpoint invoked")
    db.commit(); db.refresh(c); return serialize(c)
@app.post("/cases/{case_id}/decision")
def decision(case_id:int,payload:Decision,actor:str=Depends(role_required("approver","admin")),db:Session=Depends(db_session)):
    if payload.decision not in {"approved","rejected","escalated","closed"}: raise HTTPException(422,"Invalid decision")
    c=db.get(FinancialCase,case_id)
    if not c: raise HTTPException(404,"Case not found")
    if c.status not in {"review_required","in_review"}: raise HTTPException(409,"Only reviewed cases can be decided")
    c.status=payload.decision; audit(db,c.id,actor,"human_decision",f"{payload.decision}: {payload.note or 'No note'}")
    db.commit(); db.refresh(c); return serialize(c)
@app.get("/cases/{case_id}/audit")
def case_audit(case_id:int, actor:str=Depends(role_required("operations","analyst","approver","compliance","admin")),db:Session=Depends(db_session)):
    if not db.get(FinancialCase,case_id): raise HTTPException(404,"Case not found")
    events=db.scalars(select(AuditEvent).where(AuditEvent.case_id==case_id).order_by(AuditEvent.created_at.desc())).all()
    return [{"id":e.id,"actor":e.actor,"event_type":e.event_type,"detail":e.detail,"created_at":e.created_at} for e in events]

import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pwdlib import PasswordHash
from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./fieldline.db").replace("postgres://", "postgresql+psycopg://", 1)
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
password_hash = PasswordHash.recommended()
SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-this-key")
ALGORITHM = "HS256"


class Base(DeclarativeBase):
    pass


class BaseLocation(Base):
    __tablename__ = "bases"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Equipment(Base):
    __tablename__ = "equipment"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(30), default="units")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(40))
    base_id: Mapped[int] = mapped_column(ForeignKey("bases.id"), nullable=True)


class Ledger(Base):
    __tablename__ = "ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    base_id: Mapped[int] = mapped_column(ForeignKey("bases.id"), index=True)
    from_base_id: Mapped[int] = mapped_column(ForeignKey("bases.id"), nullable=True)
    to_base_id: Mapped[int] = mapped_column(ForeignKey("bases.id"), nullable=True)
    person: Mapped[str] = mapped_column(String(120), nullable=True)
    reference: Mapped[str] = mapped_column(String(120), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class LoginBody(BaseModel):
    username: str
    password: str


class MovementBody(BaseModel):
    equipment_id: int
    quantity: int = Field(gt=0)
    base_id: Optional[int] = None
    from_base_id: Optional[int] = None
    to_base_id: Optional[int] = None
    person: Optional[str] = None
    reference: Optional[str] = None
    note: Optional[str] = None
    occurred_at: Optional[datetime] = None


app = FastAPI(title="Fieldline Asset API", version="1.0.0")
origins = [item.strip() for item in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
oauth = OAuth2PasswordBearer(tokenUrl="/api/login")


def db_session():
    with SessionLocal() as db:
        yield db


def current_user(token: str = Depends(oauth), db: Session = Depends(db_session)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user = db.get(User, int(payload["sub"]))
    except Exception:
        user = None
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session", headers={"WWW-Authenticate": "Bearer"})
    return user


def allowed_bases(user: User, requested: Optional[int] = None):
    if user.role == "admin":
        return [requested] if requested else None
    if user.role == "commander":
        if requested and requested != user.base_id:
            raise HTTPException(status_code=403, detail="Access is limited to your assigned base")
        return [user.base_id]
    return [requested] if requested else None


def require_role(user: User, *roles: str):
    if user.role not in roles:
        raise HTTPException(status_code=403, detail="Your role cannot perform this operation")


def seed():
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            return
        north = BaseLocation(name="North Base")
        south = BaseLocation(name="South Base")
        west = BaseLocation(name="West Base")
        db.add_all([north, south, west]); db.flush()
        rifle = Equipment(name="Service rifle", category="Weapons", unit="units")
        vehicle = Equipment(name="Utility vehicle", category="Vehicles", unit="vehicles")
        ammo = Equipment(name="5.56 mm rounds", category="Ammunition", unit="rounds")
        db.add_all([rifle, vehicle, ammo]); db.flush()
        admin = User(email="admin@fieldline.local", name="System Admin", password=password_hash.hash("Fieldline123!"), role="admin")
        commander = User(email="commander@fieldline.local", name="Alex Morgan", password=password_hash.hash("Fieldline123!"), role="commander", base_id=north.id)
        logistics = User(email="logistics@fieldline.local", name="Jordan Lee", password=password_hash.hash("Fieldline123!"), role="logistics")
        db.add_all([admin, commander, logistics]); db.flush()
        now = datetime.now(timezone.utc)
        for equip, base, qty in [(rifle, north, 180), (vehicle, north, 24), (ammo, north, 48000), (rifle, south, 120), (vehicle, south, 18), (ammo, south, 32000), (rifle, west, 90), (vehicle, west, 12), (ammo, west, 24000)]:
            db.add(Ledger(kind="opening", equipment_id=equip.id, base_id=base.id, quantity=qty, actor_id=admin.id, occurred_at=now - timedelta(days=45), note="Opening stock"))
        db.add(Ledger(kind="purchase", equipment_id=rifle.id, base_id=north.id, quantity=40, actor_id=admin.id, occurred_at=now - timedelta(days=8), reference="PO-2026-084", note="Quarterly procurement"))
        db.add(Ledger(kind="transfer_out", equipment_id=vehicle.id, base_id=north.id, from_base_id=north.id, to_base_id=south.id, quantity=3, actor_id=admin.id, occurred_at=now - timedelta(days=4), reference="TR-0021"))
        db.add(Ledger(kind="transfer_in", equipment_id=vehicle.id, base_id=south.id, from_base_id=north.id, to_base_id=south.id, quantity=3, actor_id=admin.id, occurred_at=now - timedelta(days=4), reference="TR-0021"))
        db.add(Ledger(kind="assignment", equipment_id=rifle.id, base_id=north.id, quantity=12, actor_id=admin.id, person="2nd Platoon", occurred_at=now - timedelta(days=2)))
        db.add(Ledger(kind="expenditure", equipment_id=ammo.id, base_id=north.id, quantity=1250, actor_id=admin.id, person="Training Unit", occurred_at=now - timedelta(days=1)))
        db.commit()


@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)
    if os.getenv("SEED_DEMO", "true").lower() == "true":
        seed()


def record(db: Session, user: User, kind: str, body: MovementBody):
    base_id = body.base_id or user.base_id
    if user.role == "commander":
        base_id = user.base_id
    if kind in ("transfer_out", "transfer_in"):
        if not body.from_base_id or not body.to_base_id or body.from_base_id == body.to_base_id:
            raise HTTPException(400, "Select two different bases")
        if user.role == "commander" and user.base_id not in (body.from_base_id, body.to_base_id):
            raise HTTPException(403, "Transfer must involve your assigned base")
        base_id = body.from_base_id if kind == "transfer_out" else body.to_base_id
    if not base_id:
        raise HTTPException(400, "A base is required")
    db.add(Ledger(kind=kind, equipment_id=body.equipment_id, quantity=body.quantity, base_id=base_id,
                  from_base_id=body.from_base_id, to_base_id=body.to_base_id, person=body.person,
                  reference=body.reference, note=body.note, occurred_at=body.occurred_at or datetime.now(timezone.utc), actor_id=user.id))
    db.commit()
    return {"ok": True}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(db_session)):
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    if not user or not password_hash.verify(form.password, user.password):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    token = jwt.encode({"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(hours=12)}, SECRET_KEY, algorithm=ALGORITHM)
    return {"access_token": token, "token_type": "bearer", "user": {"name": user.name, "email": user.email, "role": user.role, "base_id": user.base_id}}


@app.get("/api/me")
def me(user: User = Depends(current_user), db: Session = Depends(db_session)):
    return {"name": user.name, "email": user.email, "role": user.role, "base_id": user.base_id}


@app.get("/api/bases")
def bases(user: User = Depends(current_user), db: Session = Depends(db_session)):
    stmt = select(BaseLocation)
    if user.role == "commander": stmt = stmt.where(BaseLocation.id == user.base_id)
    return [{"id": b.id, "name": b.name} for b in db.scalars(stmt).all()]


@app.get("/api/equipment")
def equipment(user: User = Depends(current_user), db: Session = Depends(db_session)):
    return [{"id": e.id, "name": e.name, "category": e.category, "unit": e.unit} for e in db.scalars(select(Equipment)).all()]


@app.get("/api/dashboard")
def dashboard(base_id: Optional[int] = None, equipment_id: Optional[int] = None, start: Optional[date] = None, end: Optional[date] = None,
              user: User = Depends(current_user), db: Session = Depends(db_session)):
    bases_filter = allowed_bases(user, base_id)
    stmt = select(Ledger, Equipment, BaseLocation).join(Equipment).join(BaseLocation, Ledger.base_id == BaseLocation.id)
    if bases_filter: stmt = stmt.where(Ledger.base_id.in_(bases_filter))
    if equipment_id: stmt = stmt.where(Ledger.equipment_id == equipment_id)
    rows = db.execute(stmt).all()
    entries = []
    for row, equip, base in rows:
        if start and row.occurred_at.date() < start: continue
        if end and row.occurred_at.date() > end: continue
        entries.append((row, equip, base))
    result = {}
    for row, equip, base in entries:
        key = f"{base.id}:{equip.id}"
        item = result.setdefault(key, {"base_id": base.id, "base": base.name, "equipment_id": equip.id, "equipment": equip.name, "category": equip.category, "unit": equip.unit, "opening": 0, "purchases": 0, "transfer_in": 0, "transfer_out": 0, "assigned": 0, "expended": 0})
        item["opening"] += row.quantity if row.kind == "opening" else 0
        item["purchases"] += row.quantity if row.kind == "purchase" else 0
        item["transfer_in"] += row.quantity if row.kind == "transfer_in" else 0
        item["transfer_out"] += row.quantity if row.kind == "transfer_out" else 0
        item["assigned"] += row.quantity if row.kind == "assignment" else 0
        item["expended"] += row.quantity if row.kind == "expenditure" else 0
    for item in result.values():
        item["net_movement"] = item["purchases"] + item["transfer_in"] - item["transfer_out"]
        item["closing"] = item["opening"] + item["net_movement"] - item["assigned"] - item["expended"]
    return {"rows": list(result.values()), "bases": [{"id": b.id, "name": b.name} for b in db.scalars(select(BaseLocation)).all()], "equipment": [{"id": e.id, "name": e.name, "category": e.category} for e in db.scalars(select(Equipment)).all()]}


@app.get("/api/history")
def history(kind: Optional[str] = None, base_id: Optional[int] = None, equipment_id: Optional[int] = None,
            start: Optional[date] = None, end: Optional[date] = None, user: User = Depends(current_user), db: Session = Depends(db_session)):
    bases_filter = allowed_bases(user, base_id)
    stmt = select(Ledger, Equipment, BaseLocation, User).join(Equipment).join(BaseLocation, Ledger.base_id == BaseLocation.id).join(User, Ledger.actor_id == User.id).order_by(Ledger.occurred_at.desc()).limit(250)
    if bases_filter: stmt = stmt.where(Ledger.base_id.in_(bases_filter))
    if kind: stmt = stmt.where(Ledger.kind == kind)
    if equipment_id: stmt = stmt.where(Ledger.equipment_id == equipment_id)
    if start: stmt = stmt.where(Ledger.occurred_at >= datetime.combine(start, datetime.min.time(), timezone.utc))
    if end: stmt = stmt.where(Ledger.occurred_at <= datetime.combine(end, datetime.max.time(), timezone.utc))
    return [{"id": r.id, "kind": r.kind, "equipment": e.name, "equipment_id": e.id, "quantity": r.quantity, "base": b.name, "base_id": b.id, "from_base_id": r.from_base_id, "to_base_id": r.to_base_id, "person": r.person, "reference": r.reference, "note": r.note, "date": r.occurred_at.isoformat(), "actor": u.name} for r, e, b, u in db.execute(stmt).all()]


@app.post("/api/purchases", status_code=201)
def purchase(body: MovementBody, user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_role(user, "admin", "commander", "logistics"); return record(db, user, "purchase", body)


@app.post("/api/transfers", status_code=201)
def transfer(body: MovementBody, user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_role(user, "admin", "commander", "logistics")
    if not db.get(Equipment, body.equipment_id): raise HTTPException(404, "Equipment not found")
    if not body.from_base_id or not body.to_base_id or body.from_base_id == body.to_base_id: raise HTTPException(400, "Select two different bases")
    if user.role == "commander" and user.base_id not in (body.from_base_id, body.to_base_id): raise HTTPException(403, "Transfer must involve your assigned base")
    db.add_all([Ledger(kind="transfer_out", equipment_id=body.equipment_id, quantity=body.quantity, base_id=body.from_base_id, from_base_id=body.from_base_id, to_base_id=body.to_base_id, reference=body.reference, note=body.note, occurred_at=body.occurred_at or datetime.now(timezone.utc), actor_id=user.id), Ledger(kind="transfer_in", equipment_id=body.equipment_id, quantity=body.quantity, base_id=body.to_base_id, from_base_id=body.from_base_id, to_base_id=body.to_base_id, reference=body.reference, note=body.note, occurred_at=body.occurred_at or datetime.now(timezone.utc), actor_id=user.id)])
    db.commit(); return {"ok": True}


@app.post("/api/assignments", status_code=201)
def assignment(body: MovementBody, user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_role(user, "admin", "commander"); return record(db, user, "assignment", body)


@app.post("/api/expenditures", status_code=201)
def expenditure(body: MovementBody, user: User = Depends(current_user), db: Session = Depends(db_session)):
    require_role(user, "admin", "commander"); return record(db, user, "expenditure", body)

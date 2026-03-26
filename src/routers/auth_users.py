import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import check_pw, hash_pw, make_token
from ..core import ROLES
from ..db import get_db
from ..models import User
from ..schemas import LoginIn, RegisterIn, UserCreateIn
from ..services import get_user, role_guard

router = APIRouter()


@router.post("/api/auth/register")
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    old = db.query(User).filter(func.lower(User.email) == email).first()
    if old:
        raise HTTPException(409, "email уже есть")

    user = User(
        id=str(uuid.uuid4()),
        email=email,
        pw=hash_pw(data.password),
        role="EXPERIMENTER",
        is_active=True,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(user)
    db.commit()

    token = make_token(user.id, user.role)
    return {
        "access_token": token,
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
        },
    }


@router.post("/api/auth/login")
def login(data: LoginIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if not user or not check_pw(data.password, user.pw):
        raise HTTPException(401, "неверный логин или пароль")
    if not user.is_active:
        raise HTTPException(423, "пользователь выключен")

    token = make_token(user.id, user.role)
    return {
        "access_token": token,
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
        },
    }


@router.get("/api/users/me")
def me(user: User = Depends(get_user)):
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
    }


@router.post("/api/users")
def user_create(
    data: UserCreateIn,
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    email = data.email.lower()
    old = db.query(User).filter(func.lower(User.email) == email).first()
    if old:
        raise HTTPException(409, "email уже есть")
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        pw=hash_pw(data.password),
        role=data.role,
        is_active=True,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(user)
    db.commit()
    return {"id": user.id, "email": user.email, "role": user.role}


@router.get("/api/users")
def user_list(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    rows = db.query(User).order_by(User.created_at.desc()).offset(offset).limit(limit).all()
    return {
        "items": [
            {
                "id": x.id,
                "email": x.email,
                "role": x.role,
                "is_active": x.is_active,
            }
            for x in rows
        ]
    }


@router.patch("/api/users/{user_id}/role")
def user_role(
    user_id: str,
    role: str,
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    if role not in ROLES:
        raise HTTPException(422, "неверная роль")
    row = db.query(User).filter(User.id == user_id).first()
    if not row:
        raise HTTPException(404, "пользователь не найден")
    row.role = role
    row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {"id": row.id, "role": row.role}


@router.patch("/api/users/{user_id}/active")
def user_active(
    user_id: str,
    is_active: bool,
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    row = db.query(User).filter(User.id == user_id).first()
    if not row:
        raise HTTPException(404, "пользователь не найден")
    row.is_active = is_active
    row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {"id": row.id, "is_active": row.is_active}

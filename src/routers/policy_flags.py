import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..core import VALUE_TYPES, check_value
from ..db import get_db
from ..models import FeatureFlag, ReviewPolicy, User
from ..schemas import FlagIn, FlagPatchIn, PolicyIn
from ..services import get_policy, get_user, role_guard

router = APIRouter()


@router.put("/api/review-policy/{experimenter_id}")
def set_policy(
    experimenter_id: str,
    data: PolicyIn,
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    owner = db.query(User).filter(User.id == experimenter_id).first()
    if not owner:
        raise HTTPException(404, "экспериментатор не найден")

    for uid in data.approver_ids:
        row = db.query(User).filter(User.id == uid).first()
        if not row or row.role not in {"APPROVER", "ADMIN"}:
            raise HTTPException(422, f"неверный согласующий {uid}")

    row = db.query(ReviewPolicy).filter(ReviewPolicy.experimenter_id == experimenter_id).first()
    if not row:
        row = ReviewPolicy(
            id=str(uuid.uuid4()),
            experimenter_id=experimenter_id,
            approver_ids=data.approver_ids,
            min_approvals=data.min_approvals,
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(row)
    else:
        row.approver_ids = data.approver_ids
        row.min_approvals = data.min_approvals
        row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {
        "experimenter_id": experimenter_id,
        "approver_ids": row.approver_ids,
        "min_approvals": row.min_approvals,
    }


@router.get("/api/review-policy/{experimenter_id}")
def get_policy_api(
    experimenter_id: str,
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    p = get_policy(db, experimenter_id)
    return {
        "experimenter_id": experimenter_id,
        "approver_ids": p.approver_ids,
        "min_approvals": p.min_approvals,
    }


@router.post("/api/flags")
def flag_create(
    data: FlagIn,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    if data.value_type not in VALUE_TYPES:
        raise HTTPException(422, "неверный value_type")
    old = db.query(FeatureFlag).filter(FeatureFlag.key == data.key).first()
    if old:
        raise HTTPException(409, "флаг уже есть")

    val = check_value(data.value_type, data.default_value)
    row = FeatureFlag(
        id=str(uuid.uuid4()),
        key=data.key,
        value_type=data.value_type,
        default_value=val,
        description=data.description,
        created_by=user.id,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "key": row.key,
        "value_type": row.value_type,
        "default_value": row.default_value,
    }


@router.get("/api/flags")
def flag_list(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(FeatureFlag)
        .order_by(FeatureFlag.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "items": [
            {
                "key": x.key,
                "value_type": x.value_type,
                "default_value": x.default_value,
                "description": x.description,
            }
            for x in rows
        ]
    }


@router.get("/api/flags/{key}")
def flag_get(key: str, _: User = Depends(get_user), db: Session = Depends(get_db)):
    row = db.query(FeatureFlag).filter(FeatureFlag.key == key).first()
    if not row:
        raise HTTPException(404, "флаг не найден")
    return {
        "key": row.key,
        "value_type": row.value_type,
        "default_value": row.default_value,
        "description": row.description,
    }


@router.patch("/api/flags/{key}")
def flag_patch(
    key: str,
    data: FlagPatchIn,
    _: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    row = db.query(FeatureFlag).filter(FeatureFlag.key == key).first()
    if not row:
        raise HTTPException(404, "флаг не найден")
    row.default_value = check_value(row.value_type, data.default_value)
    row.description = data.description
    row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return {"key": row.key, "default_value": row.default_value}

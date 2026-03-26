import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Experiment, Learning, User
from ..schemas import LearningIn, LearningPatchIn
from ..services import add_audit, get_user, role_guard

router = APIRouter()


def _clean_tags(items: list[str]) -> list[str]:
    out = []
    seen = set()
    for raw in items:
        v = (raw or "").strip()
        if not v:
            continue
        low = v.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(v)
    return out


def _clean_links(items: list[str]) -> list[str]:
    out = []
    for raw in items:
        v = (raw or "").strip()
        if v:
            out.append(v)
    return out


def _to_item(row: Learning, score: Optional[int] = None):
    out = {
        "id": row.id,
        "experiment_id": row.experiment_id,
        "flag_key": row.flag_key,
        "owner_id": row.owner_id,
        "result": row.result,
        "hypothesis": row.hypothesis,
        "main_metric": row.main_metric,
        "summary": row.summary,
        "notes": row.notes,
        "tags": row.tags or [],
        "links": row.links or [],
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() + "Z",
        "updated_at": row.updated_at.isoformat() + "Z",
    }
    if score is not None:
        out["score"] = score
    return out


@router.post("/api/learnings")
def learning_create(
    data: LearningIn,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == data.experiment_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")

    if user.role != "ADMIN" and exp.owner_id != user.id:
        raise HTTPException(403, "только владелец может создать вывод")

    old = db.query(Learning).filter(Learning.experiment_id == data.experiment_id).first()
    if old:
        raise HTTPException(409, "вывод уже есть")

    row = Learning(
        id=str(uuid.uuid4()),
        experiment_id=exp.id,
        flag_key=exp.flag_key,
        owner_id=exp.owner_id,
        result=data.result or exp.result,
        hypothesis=data.hypothesis,
        main_metric=data.main_metric,
        summary=data.summary,
        notes=data.notes,
        tags=_clean_tags(data.tags),
        links=_clean_links(data.links),
        created_by=user.id,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(row)
    add_audit(
        db,
        exp.id,
        "learning_created",
        row.id,
        {"user_id": user.id},
    )
    db.commit()
    return _to_item(row)


@router.get("/api/learnings")
def learning_list(
    q: Optional[str] = None,
    flag_key: Optional[str] = None,
    owner_id: Optional[str] = None,
    result: Optional[str] = None,
    tag: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    query = db.query(Learning)
    if flag_key:
        query = query.filter(Learning.flag_key == flag_key)
    if owner_id:
        query = query.filter(Learning.owner_id == owner_id)
    if result:
        query = query.filter(Learning.result == result)

    rows = query.order_by(Learning.updated_at.desc()).all()

    if q:
        low = q.lower()
        rows = [
            x
            for x in rows
            if low in (x.hypothesis or "").lower()
            or low in (x.summary or "").lower()
            or low in (x.notes or "").lower()
        ]

    if tag:
        rows = [x for x in rows if tag in (x.tags or [])]

    total = len(rows)
    rows = rows[offset : offset + limit]
    return {"total": total, "items": [_to_item(x) for x in rows]}


@router.get("/api/learnings/similar/{exp_id}")
def learning_similar(
    exp_id: str,
    limit: int = Query(5, ge=1, le=20),
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")

    base = db.query(Learning).filter(Learning.experiment_id == exp_id).first()
    base_tags = set(base.tags or []) if base else set()
    base_metric = base.main_metric if base else None

    rows = db.query(Learning).filter(Learning.experiment_id != exp_id).all()
    scored = []
    for row in rows:
        score = 0
        if row.flag_key == exp.flag_key:
            score += 3
        if row.owner_id == exp.owner_id:
            score += 1
        if base_metric and row.main_metric == base_metric:
            score += 2
        if base_tags:
            score += min(3, len(base_tags.intersection(set(row.tags or []))))
        if score > 0:
            scored.append((score, row))

    scored.sort(key=lambda x: (x[0], x[1].updated_at), reverse=True)
    return {
        "items": [_to_item(row, score=score) for score, row in scored[:limit]],
        "base_learning": _to_item(base) if base else None,
    }


@router.get("/api/learnings/{learning_id}")
def learning_get(
    learning_id: str,
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    row = db.query(Learning).filter(Learning.id == learning_id).first()
    if not row:
        raise HTTPException(404, "вывод не найден")
    return _to_item(row)


@router.patch("/api/learnings/{learning_id}")
def learning_patch(
    learning_id: str,
    data: LearningPatchIn,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    row = db.query(Learning).filter(Learning.id == learning_id).first()
    if not row:
        raise HTTPException(404, "вывод не найден")
    if user.role != "ADMIN" and row.owner_id != user.id:
        raise HTTPException(403, "только владелец может редактировать вывод")

    fields = data.model_fields_set
    if "hypothesis" in fields:
        row.hypothesis = data.hypothesis
    if "main_metric" in fields:
        row.main_metric = data.main_metric
    if "summary" in fields:
        row.summary = data.summary
    if "result" in fields:
        row.result = data.result
    if "notes" in fields:
        row.notes = data.notes
    if "tags" in fields:
        row.tags = _clean_tags(data.tags or [])
    if "links" in fields:
        row.links = _clean_links(data.links or [])

    row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    add_audit(
        db,
        row.experiment_id,
        "learning_updated",
        row.id,
        {"user_id": user.id},
    )
    db.commit()
    return _to_item(row)

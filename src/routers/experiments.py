import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core import check_value
from ..db import get_db
from ..models import Approval, Audit, Experiment, FeatureFlag, User
from ..schemas import ExperimentIn, OutcomeIn, ParticipationIn, ReviewIn
from ..services import (
    add_audit,
    check_owner,
    get_policy,
    get_setting,
    get_user,
    make_rows,
    role_guard,
    set_setting,
    set_status,
)

router = APIRouter()


@router.post("/api/experiments")
def exp_create(
    data: ExperimentIn,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    flag = db.query(FeatureFlag).filter(FeatureFlag.key == data.flag_key).first()
    if not flag:
        raise HTTPException(404, "флаг не найден")

    owner_id = data.owner_id or user.id
    if user.role != "ADMIN" and owner_id != user.id:
        raise HTTPException(403, "только админ может указать другого владельца")

    variants = [
        {
            "key": v.key,
            "value": check_value(flag.value_type, v.value),
            "weight": float(v.weight),
            "is_control": bool(v.is_control),
        }
        for v in data.variants
    ]

    guardrails = [
        {
            "metric_key": g.metric_key,
            "op": g.op,
            "threshold": float(g.threshold),
            "action": g.action,
        }
        for g in data.guardrails
    ]

    row = Experiment(
        id=str(uuid.uuid4()),
        name=data.name,
        flag_key=data.flag_key,
        owner_id=owner_id,
        status="draft",
        targeting=data.targeting,
        variants=variants,
        metrics=data.metrics,
        guardrails=guardrails,
        domain=data.domain,
        result=None,
        result_reason=None,
        result_at=None,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(row)
    add_audit(db, row.id, "experiment_created", "draft", {"owner_id": owner_id})
    db.commit()
    return {"id": row.id, "status": row.status}


@router.get("/api/experiments")
def exp_list(
    status: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    q = db.query(Experiment)
    if status:
        q = q.filter(Experiment.status == status)
    rows = q.order_by(Experiment.created_at.desc()).offset(offset).limit(limit).all()
    return {
        "items": [
            {
                "id": x.id,
                "name": x.name,
                "flag_key": x.flag_key,
                "status": x.status,
                "owner_id": x.owner_id,
                "domain": x.domain,
            }
            for x in rows
        ]
    }


@router.get("/api/experiments/{exp_id}")
def exp_get(exp_id: str, _: User = Depends(get_user), db: Session = Depends(get_db)):
    row = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not row:
        raise HTTPException(404, "эксперимент не найден")
    return {
        "id": row.id,
        "name": row.name,
        "flag_key": row.flag_key,
        "owner_id": row.owner_id,
        "status": row.status,
        "targeting": row.targeting,
        "variants": row.variants,
        "metrics": row.metrics,
        "guardrails": row.guardrails,
        "domain": row.domain,
        "result": row.result,
        "result_reason": row.result_reason,
    }


@router.post("/api/experiments/{exp_id}/submit")
def exp_submit(
    exp_id: str,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    check_owner(user, exp)
    if exp.status != "draft":
        raise HTTPException(409, "отправить можно только draft")
    set_status(db, exp, "in_review", "status_change", user.id)
    db.commit()
    return {"id": exp.id, "status": exp.status}


@router.post("/api/experiments/{exp_id}/review")
def exp_review(
    exp_id: str,
    data: ReviewIn,
    user: User = Depends(role_guard("ADMIN", "APPROVER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    if exp.status != "in_review":
        raise HTTPException(409, "эксперимент не в in_review")

    policy = get_policy(db, exp.owner_id)
    allowed = set(policy.approver_ids or [])
    if user.role != "ADMIN" and user.id not in allowed:
        raise HTTPException(403, "нет в группе согласующих")

    row = (
        db.query(Approval)
        .filter(Approval.experiment_id == exp.id, Approval.approver_id == user.id)
        .first()
    )
    if not row:
        row = Approval(
            id=str(uuid.uuid4()),
            experiment_id=exp.id,
            approver_id=user.id,
            decision=data.decision,
            comment=data.comment,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(row)
    else:
        row.decision = data.decision
        row.comment = data.comment
        row.created_at = datetime.now(timezone.utc).replace(tzinfo=None)

    add_audit(
        db,
        exp.id,
        "review",
        data.decision,
        {"approver_id": user.id, "comment": data.comment},
    )
    db.flush()

    if data.decision == "reject":
        set_status(db, exp, "draft", "status_change", user.id)
        db.commit()
        return {"id": exp.id, "status": exp.status}

    count_approve = (
        db.query(func.count(Approval.id))
        .filter(Approval.experiment_id == exp.id, Approval.decision == "approve")
        .scalar()
    )
    if (count_approve or 0) >= policy.min_approvals:
        set_status(db, exp, "approved", "status_change", user.id)

    db.commit()
    return {"id": exp.id, "status": exp.status, "approvals": count_approve or 0}


@router.post("/api/experiments/{exp_id}/start")
def exp_start(
    exp_id: str,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    check_owner(user, exp)
    if exp.status != "approved":
        raise HTTPException(409, "эксперимент не одобрен")

    old = (
        db.query(Experiment)
        .filter(
            Experiment.flag_key == exp.flag_key,
            Experiment.status == "running",
            Experiment.id != exp.id,
        )
        .first()
    )
    if old:
        raise HTTPException(409, "для этого флага уже запущен другой эксперимент")

    set_status(db, exp, "running", "status_change", user.id)
    db.commit()
    return {"id": exp.id, "status": exp.status}


@router.post("/api/experiments/{exp_id}/pause")
def exp_pause(
    exp_id: str,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    check_owner(user, exp)
    if exp.status != "running":
        raise HTTPException(409, "на паузу можно только из running")
    set_status(db, exp, "paused", "status_change", user.id)
    db.commit()
    return {"id": exp.id, "status": exp.status}


@router.post("/api/experiments/{exp_id}/resume")
def exp_resume(
    exp_id: str,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    check_owner(user, exp)
    if exp.status != "paused":
        raise HTTPException(409, "возобновить можно только из paused")
    set_status(db, exp, "running", "status_change", user.id)
    db.commit()
    return {"id": exp.id, "status": exp.status}


@router.post("/api/experiments/{exp_id}/finish")
def exp_finish(
    exp_id: str,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    check_owner(user, exp)
    if exp.status not in {"running", "paused"}:
        raise HTTPException(409, "завершить можно только из running или paused")
    set_status(db, exp, "finished", "status_change", user.id)
    db.commit()
    return {"id": exp.id, "status": exp.status}


@router.post("/api/experiments/{exp_id}/outcome")
def exp_outcome(
    exp_id: str,
    data: OutcomeIn,
    user: User = Depends(role_guard("ADMIN", "EXPERIMENTER")),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    check_owner(user, exp)

    exp.result = data.result
    exp.result_reason = data.reason
    exp.result_at = datetime.now(timezone.utc).replace(tzinfo=None)
    exp.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    add_audit(
        db,
        exp.id,
        "outcome",
        data.result,
        {"reason": data.reason, "user_id": user.id},
    )
    db.commit()
    return {
        "id": exp.id,
        "result": exp.result,
        "result_reason": exp.result_reason,
    }


@router.get("/api/experiments/{exp_id}/report")
def exp_report(
    exp_id: str,
    from_ts: Optional[datetime] = Query(None),
    to_ts: Optional[datetime] = Query(None),
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")

    left = from_ts or exp.created_at
    right = to_ts or (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1))
    if right <= left:
        raise HTTPException(422, "неверный интервал времени")

    rows = make_rows(db, exp, left, right)
    selected = sorted(
        set(
            (exp.metrics or [])
            + [x.get("metric_key") for x in (exp.guardrails or []) if x.get("metric_key")]
        )
    )

    return {
        "experiment_id": exp.id,
        "status": exp.status,
        "from": left.isoformat() + "Z",
        "to": right.isoformat() + "Z",
        "selected_metrics": selected,
        "variants": rows,
        "outcome": {
            "result": exp.result,
            "reason": exp.result_reason,
            "at": exp.result_at.isoformat() + "Z" if exp.result_at else None,
        },
    }


@router.get("/api/experiments/{exp_id}/audit")
def exp_audit(
    exp_id: str,
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    exp = db.query(Experiment).filter(Experiment.id == exp_id).first()
    if not exp:
        raise HTTPException(404, "эксперимент не найден")
    rows = (
        db.query(Audit).filter(Audit.experiment_id == exp_id).order_by(Audit.created_at.asc()).all()
    )
    return {
        "items": [
            {
                "kind": x.kind,
                "msg": x.msg,
                "data": x.data,
                "created_at": x.created_at.isoformat() + "Z",
            }
            for x in rows
        ]
    }


@router.get("/api/settings/participation")
def get_participation(
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    value = int(get_setting(db, "max_variant_per_day", 3))
    return {"max_variant_per_day": value}


@router.put("/api/settings/participation")
def set_participation(
    data: ParticipationIn,
    _: User = Depends(role_guard("ADMIN")),
    db: Session = Depends(get_db),
):
    set_setting(db, "max_variant_per_day", int(data.max_variant_per_day))
    return {"max_variant_per_day": int(data.max_variant_per_day)}

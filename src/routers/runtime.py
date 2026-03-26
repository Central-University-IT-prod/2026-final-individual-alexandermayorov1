import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core import MET
from ..db import get_db
from ..models import Decision, Event, Experiment, FeatureFlag, User
from ..schemas import DecideIn, EventIn
from ..services import check_limits, get_user, is_limited, match_target, pick_variant

router = APIRouter()


@router.post("/api/decide")
def decide(
    data: DecideIn,
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    flag = db.query(FeatureFlag).filter(FeatureFlag.key == data.flag_key).first()
    if not flag:
        raise HTTPException(404, "флаг не найден")

    exp = (
        db.query(Experiment)
        .filter(Experiment.flag_key == data.flag_key, Experiment.status == "running")
        .first()
    )

    if not exp:
        decision = Decision(
            id=str(uuid.uuid4()),
            flag_key=flag.key,
            experiment_id=None,
            subject_id=data.subject_id,
            variant_key=None,
            value=flag.default_value,
            source="default",
            reason="no_active_experiment",
            attrs=data.attrs,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(decision)
        db.commit()
        MET["decide_default_total"] += 1
        return {
            "decision_id": decision.id,
            "flag_key": flag.key,
            "source": decision.source,
            "reason": decision.reason,
            "value": decision.value,
            "experiment_id": None,
            "variant_key": None,
        }

    if is_limited(db, data.subject_id):
        decision = Decision(
            id=str(uuid.uuid4()),
            flag_key=flag.key,
            experiment_id=exp.id,
            subject_id=data.subject_id,
            variant_key=None,
            value=flag.default_value,
            source="default",
            reason="participation_limit",
            attrs=data.attrs,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(decision)
        db.commit()
        MET["decide_default_total"] += 1
        return {
            "decision_id": decision.id,
            "flag_key": flag.key,
            "source": decision.source,
            "reason": decision.reason,
            "value": decision.value,
            "experiment_id": exp.id,
            "variant_key": None,
        }

    if not match_target(data.attrs, exp.targeting):
        decision = Decision(
            id=str(uuid.uuid4()),
            flag_key=flag.key,
            experiment_id=exp.id,
            subject_id=data.subject_id,
            variant_key=None,
            value=flag.default_value,
            source="default",
            reason="target_miss",
            attrs=data.attrs,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(decision)
        db.commit()
        MET["decide_default_total"] += 1
        return {
            "decision_id": decision.id,
            "flag_key": flag.key,
            "source": decision.source,
            "reason": decision.reason,
            "value": decision.value,
            "experiment_id": exp.id,
            "variant_key": None,
        }

    if exp.domain:
        conflict = (
            db.query(Decision)
            .join(Experiment, Experiment.id == Decision.experiment_id)
            .filter(
                Decision.subject_id == data.subject_id,
                Decision.source == "variant",
                Experiment.status == "running",
                Experiment.domain == exp.domain,
                Experiment.id != exp.id,
            )
            .first()
        )
        if conflict:
            decision = Decision(
                id=str(uuid.uuid4()),
                flag_key=flag.key,
                experiment_id=exp.id,
                subject_id=data.subject_id,
                variant_key=None,
                value=flag.default_value,
                source="default",
                reason="conflict_domain",
                attrs=data.attrs,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
            db.add(decision)
            db.commit()
            MET["decide_default_total"] += 1
            return {
                "decision_id": decision.id,
                "flag_key": flag.key,
                "source": decision.source,
                "reason": decision.reason,
                "value": decision.value,
                "experiment_id": exp.id,
                "variant_key": None,
            }

    variant = pick_variant(data.subject_id, exp)
    if not variant:
        raise HTTPException(500, "не удалось выбрать вариант")

    decision = Decision(
        id=str(uuid.uuid4()),
        flag_key=flag.key,
        experiment_id=exp.id,
        subject_id=data.subject_id,
        variant_key=variant["key"],
        value=variant["value"],
        source="variant",
        reason="experiment_applied",
        attrs=data.attrs,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(decision)
    db.commit()
    MET["decide_variant_total"] += 1

    return {
        "decision_id": decision.id,
        "flag_key": flag.key,
        "source": decision.source,
        "reason": decision.reason,
        "value": decision.value,
        "experiment_id": exp.id,
        "variant_key": decision.variant_key,
    }


@router.post("/api/events")
def event_in(
    data: EventIn,
    _: User = Depends(get_user),
    db: Session = Depends(get_db),
):
    old = db.query(Event).filter(Event.event_id == data.event_id).first()
    if old:
        return {"status": "duplicate", "event_id": old.event_id}

    exp = None
    exp_id = None
    variant_key = None

    if data.decision_id:
        decision = db.query(Decision).filter(Decision.id == data.decision_id).first()
        if not decision:
            raise HTTPException(404, "решение не найдено")
        exp_id = decision.experiment_id
        variant_key = decision.variant_key
        if exp_id:
            exp = db.query(Experiment).filter(Experiment.id == exp_id).first()

    ts = data.ts or datetime.now(timezone.utc).replace(tzinfo=None)

    row = Event(
        id=str(uuid.uuid4()),
        event_id=data.event_id,
        experiment_id=exp_id,
        decision_id=data.decision_id,
        subject_id=data.subject_id,
        variant_key=variant_key,
        event_type=data.event_type,
        metric_key=data.metric_key,
        value_num=data.value,
        payload=data.payload,
        ts=ts,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(row)

    if data.event_type == "exposure":
        MET["event_exposure_total"] += 1
    elif data.event_type == "conversion":
        MET["event_conversion_total"] += 1
    elif data.event_type == "error":
        MET["event_error_total"] += 1
    elif data.event_type == "latency":
        MET["event_latency_total"] += 1

    if exp:
        db.flush()
        check_limits(db, exp)

    db.commit()
    return {"status": "ok", "event_id": data.event_id}

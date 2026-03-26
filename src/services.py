import hashlib
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import Depends, Header, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .auth import hash_pw, read_token
from .db import DB_URL, get_db
from .models import Audit, Decision, Event, Experiment, ReviewPolicy, Setting, User


def add_audit(
    db: Session,
    exp_id: Optional[str],
    kind: str,
    msg: str,
    data: Optional[dict[str, Any]] = None,
):
    row = Audit(
        id=str(uuid.uuid4()),
        experiment_id=exp_id,
        kind=kind,
        msg=msg,
        data=data or {},
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(row)


def get_setting(db: Session, key: str, default: Any):
    row = db.query(Setting).filter(Setting.key == key).first()
    if row:
        return row.value
    row = Setting(
        key=key,
        value=default,
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(row)
    db.commit()
    return default


def set_setting(db: Session, key: str, value: Any):
    row = db.query(Setting).filter(Setting.key == key).first()
    if not row:
        row = Setting(
            key=key,
            value=value,
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(row)
    else:
        row.value = value
        row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()


def get_user(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_db),
):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "нужен токен")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(401, "нужен токен")

    try:
        data = read_token(token)
    except Exception:
        raise HTTPException(401, "неверный токен")

    uid = data.get("sub")
    if not uid:
        raise HTTPException(401, "неверный токен")

    user = db.query(User).filter(User.id == uid).first()
    if not user or not user.is_active:
        raise HTTPException(401, "пользователь не найден или выключен")
    return user


def role_guard(*roles: str):
    def inner(user: User = Depends(get_user)):
        if user.role not in roles:
            raise HTTPException(403, "нет доступа")
        return user

    return inner


def check_owner(user: User, exp: Experiment):
    if user.role == "ADMIN":
        return
    if exp.owner_id != user.id:
        raise HTTPException(403, "не владелец")


def match_rule(attrs: dict[str, Any], rule: dict[str, Any]) -> bool:
    field = rule.get("field")
    op = rule.get("op")
    expected = rule.get("value")
    value = attrs.get(field)

    if op == "eq":
        return value == expected
    if op == "neq":
        return value != expected
    if op == "in":
        if not isinstance(expected, list):
            return False
        return value in expected
    if op == "not_in":
        if not isinstance(expected, list):
            return False
        return value not in expected
    if op == "gt":
        try:
            return float(value) > float(expected)
        except Exception:
            return False
    if op == "lt":
        try:
            return float(value) < float(expected)
        except Exception:
            return False
    if op == "ge":
        try:
            return float(value) >= float(expected)
        except Exception:
            return False
    if op == "le":
        try:
            return float(value) <= float(expected)
        except Exception:
            return False
    return False


def match_target(attrs: dict[str, Any], targeting: Optional[dict[str, Any]]) -> bool:
    if not targeting:
        return True

    all_rules = targeting.get("all", [])
    any_rules = targeting.get("any", [])

    if all_rules:
        for rule in all_rules:
            if not match_rule(attrs, rule):
                return False

    if any_rules:
        ok = False
        for rule in any_rules:
            if match_rule(attrs, rule):
                ok = True
                break
        if not ok:
            return False

    return True


def get_policy(db: Session, experimenter_id: str):
    policy = db.query(ReviewPolicy).filter(ReviewPolicy.experimenter_id == experimenter_id).first()
    if policy:
        return policy

    rows = db.query(User).filter(User.role.in_(["APPROVER", "ADMIN"]), User.is_active).all()
    ids = [x.id for x in rows]
    return ReviewPolicy(
        id="",
        experimenter_id=experimenter_id,
        approver_ids=ids,
        min_approvals=1,
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )


def pick_variant(subject_id: str, exp: Experiment):
    variants = exp.variants or []
    total = sum(float(v.get("weight", 0)) for v in variants)
    if total <= 0:
        return None

    seed = f"{subject_id}|{exp.id}|{json.dumps(variants, sort_keys=True, ensure_ascii=False)}"
    h = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    n = int(h[:12], 16) / float(16**12)
    point = n * total

    acc = 0.0
    for item in variants:
        acc += float(item.get("weight", 0))
        if point <= acc:
            return item
    return variants[-1]


def is_limited(db: Session, subject_id: str) -> bool:
    max_per_day = int(get_setting(db, "max_variant_per_day", 3))
    from_dt = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    c = (
        db.query(func.count(Decision.id))
        .filter(
            Decision.subject_id == subject_id,
            Decision.source == "variant",
            Decision.created_at >= from_dt,
        )
        .scalar()
    )
    return (c or 0) >= max_per_day


def p95(vals: list[float]) -> Optional[float]:
    if not vals:
        return None
    arr = sorted(vals)
    if len(arr) == 1:
        return arr[0]
    idx = int(0.95 * (len(arr) - 1))
    return float(arr[idx])


def make_rows(db: Session, exp: Experiment, from_dt, to_dt):
    events = (
        db.query(Event)
        .filter(Event.experiment_id == exp.id, Event.ts >= from_dt, Event.ts < to_dt)
        .all()
    )

    rows: dict[str, dict[str, Any]] = {}
    for item in exp.variants:
        k = item.get("key")
        rows[k] = {
            "variant_key": k,
            "is_control": bool(item.get("is_control", False)),
            "exposures": 0,
            "conversions": 0,
            "errors": 0,
            "lat": [],
        }

    exposure_decisions = {
        x.decision_id for x in events if x.event_type == "exposure" and x.decision_id is not None
    }

    for ev in events:
        key = ev.variant_key
        if not key or key not in rows:
            continue
        row = rows[key]
        if ev.event_type == "exposure":
            row["exposures"] += 1
        elif ev.event_type == "conversion":
            if ev.decision_id in exposure_decisions:
                row["conversions"] += 1
        elif ev.event_type == "error":
            row["errors"] += 1
        elif ev.event_type == "latency" and ev.value_num is not None:
            row["lat"].append(float(ev.value_num))

    out = []
    for key, row in rows.items():
        ex = row["exposures"]
        conv = row["conversions"]
        err = row["errors"]
        lat95 = p95(row["lat"])
        out.append(
            {
                "variant_key": key,
                "is_control": row["is_control"],
                "exposures": ex,
                "conversions": conv,
                "conversion_rate": (conv / ex) if ex else 0.0,
                "errors": err,
                "error_rate": (err / ex) if ex else 0.0,
                "latency_p95": lat95,
            }
        )
    return out


def limit_stats(report_rows: list[dict[str, Any]]):
    if not report_rows:
        return {"conversion_rate": 0.0, "error_rate": 0.0, "latency_p95": None}

    non_control = [
        x for x in report_rows if (not x.get("is_control")) and x.get("exposures", 0) > 0
    ]
    with_exposures = [x for x in report_rows if x.get("exposures", 0) > 0]
    work = non_control or with_exposures or report_rows

    ex = sum(x["exposures"] for x in work)
    conv = sum(x["conversions"] for x in work)
    err = sum(x["errors"] for x in work)
    lats = [x["latency_p95"] for x in work if x["latency_p95"] is not None]

    return {
        "conversion_rate": (conv / ex) if ex else 0.0,
        "error_rate": (err / ex) if ex else 0.0,
        "latency_p95": max(lats) if lats else None,
    }


def is_bad(value: Optional[float], op: str, threshold: float) -> bool:
    if value is None:
        return False
    if op == "gt":
        return value > threshold
    return value < threshold


def check_limits(db: Session, exp: Experiment):
    if exp.status != "running":
        return
    if not exp.guardrails:
        return

    rows = make_rows(
        db,
        exp,
        exp.created_at,
        datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1),
    )
    m = limit_stats(rows)

    for gr in exp.guardrails:
        metric_key = gr.get("metric_key")
        op = gr.get("op")
        threshold = float(gr.get("threshold"))
        action = gr.get("action")
        value = m.get(metric_key)

        if not is_bad(value, op, threshold):
            continue

        old = (
            db.query(Audit)
            .filter(
                Audit.experiment_id == exp.id,
                Audit.kind == "guardrail_fired",
                Audit.msg == metric_key,
            )
            .first()
        )
        if old:
            continue

        add_audit(
            db,
            exp.id,
            "guardrail_fired",
            metric_key,
            {
                "value": value,
                "op": op,
                "threshold": threshold,
                "action": action,
            },
        )

        if action == "pause" and exp.status == "running":
            exp.status = "paused"
            exp.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        elif action == "rollback" and exp.status in {"running", "paused"}:
            exp.status = "finished"
            exp.result = "rollback"
            exp.result_reason = f"auto rollback by {metric_key}"
            exp.result_at = datetime.now(timezone.utc).replace(tzinfo=None)
            exp.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)

        add_audit(
            db,
            exp.id,
            "guardrail_action",
            action,
            {
                "metric_key": metric_key,
                "value": value,
            },
        )


def set_status(db: Session, exp: Experiment, new_status: str, kind: str, user_id: str):
    exp.status = new_status
    exp.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    add_audit(db, exp.id, kind, new_status, {"user_id": user_id})


def seed_admin(db: Session):
    email = os.getenv("ADMIN_EMAIL", "admin@local")
    password = os.getenv("ADMIN_PASSWORD", "Admin_12345")
    old = db.query(User).filter(func.lower(User.email) == email.lower()).first()
    if old:
        return
    user = User(
        id=str(uuid.uuid4()),
        email=email.lower(),
        pw=hash_pw(password),
        role="ADMIN",
        is_active=True,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(user)
    db.commit()


def init_storage():
    if DB_URL.startswith("sqlite"):
        path = DB_URL.replace("sqlite:///", "")
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)

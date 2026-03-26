from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from .db import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True)
    email = Column(String, nullable=False, unique=True, index=True)
    pw = Column(String, nullable=False)
    role = Column(String, nullable=False, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class ReviewPolicy(Base):
    __tablename__ = "review_policies"

    id = Column(String, primary_key=True)
    experimenter_id = Column(String, nullable=False, unique=True, index=True)
    approver_ids = Column(JSON, nullable=False, default=list)
    min_approvals = Column(Integer, nullable=False, default=1)
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class FeatureFlag(Base):
    __tablename__ = "feature_flags"

    id = Column(String, primary_key=True)
    key = Column(String, nullable=False, unique=True, index=True)
    value_type = Column(String, nullable=False)
    default_value = Column(JSON, nullable=False)
    description = Column(Text, nullable=True)
    created_by = Column(String, nullable=False)
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class Experiment(Base):
    __tablename__ = "experiments"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    flag_key = Column(String, nullable=False, index=True)
    owner_id = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    targeting = Column(JSON, nullable=True)
    variants = Column(JSON, nullable=False)
    metrics = Column(JSON, nullable=False, default=list)
    guardrails = Column(JSON, nullable=False, default=list)
    domain = Column(String, nullable=True, index=True)
    result = Column(String, nullable=True)
    result_reason = Column(Text, nullable=True)
    result_at = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class Approval(Base):
    __tablename__ = "approvals"

    id = Column(String, primary_key=True)
    experiment_id = Column(String, nullable=False, index=True)
    approver_id = Column(String, nullable=False, index=True)
    decision = Column(String, nullable=False)
    comment = Column(Text, nullable=True)
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    __table_args__ = (UniqueConstraint("experiment_id", "approver_id", name="uq_exp_approver"),)


class Decision(Base):
    __tablename__ = "decisions"

    id = Column(String, primary_key=True)
    flag_key = Column(String, nullable=False, index=True)
    experiment_id = Column(String, nullable=True, index=True)
    subject_id = Column(String, nullable=False, index=True)
    variant_key = Column(String, nullable=True, index=True)
    value = Column(JSON, nullable=False)
    source = Column(String, nullable=False, index=True)
    reason = Column(String, nullable=False)
    attrs = Column(JSON, nullable=True)
    created_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        index=True,
    )


class Event(Base):
    __tablename__ = "events"

    id = Column(String, primary_key=True)
    event_id = Column(String, nullable=False, unique=True, index=True)
    experiment_id = Column(String, nullable=True, index=True)
    decision_id = Column(String, nullable=True, index=True)
    subject_id = Column(String, nullable=False, index=True)
    variant_key = Column(String, nullable=True, index=True)
    event_type = Column(String, nullable=False, index=True)
    metric_key = Column(String, nullable=True, index=True)
    value_num = Column(Float, nullable=True)
    payload = Column(JSON, nullable=True)
    ts = Column(DateTime, nullable=False, index=True)
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class Audit(Base):
    __tablename__ = "audits"

    id = Column(String, primary_key=True)
    experiment_id = Column(String, nullable=True, index=True)
    kind = Column(String, nullable=False, index=True)
    msg = Column(Text, nullable=False)
    data = Column(JSON, nullable=True)
    created_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        index=True,
    )


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String, primary_key=True)
    value = Column(JSON, nullable=False)
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )


class Learning(Base):
    __tablename__ = "learnings"

    id = Column(String, primary_key=True)
    experiment_id = Column(String, nullable=False, unique=True, index=True)
    flag_key = Column(String, nullable=False, index=True)
    owner_id = Column(String, nullable=False, index=True)
    result = Column(String, nullable=True, index=True)
    hypothesis = Column(Text, nullable=False)
    main_metric = Column(String, nullable=False, index=True)
    summary = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)
    tags = Column(JSON, nullable=False, default=list)
    links = Column(JSON, nullable=False, default=list)
    created_by = Column(String, nullable=False, index=True)
    created_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        index=True,
    )
    updated_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        index=True,
    )


Index("ix_decisions_subject_time", Decision.subject_id, Decision.created_at)
Index("ix_events_exp_type_time", Event.experiment_id, Event.event_type, Event.ts)
Index("ix_events_decision_type", Event.decision_id, Event.event_type)

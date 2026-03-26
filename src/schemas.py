from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .core import EMAIL_RE, METRIC_KEYS, ROLES


class InBase(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RegisterIn(InBase):
    email: str = Field(..., max_length=200)
    password: str = Field(..., min_length=8, max_length=100)

    @model_validator(mode="after")
    def check_email(self):
        if not EMAIL_RE.match(self.email):
            raise ValueError("bad email")
        return self


class LoginIn(InBase):
    email: str
    password: str


class UserCreateIn(InBase):
    email: str
    password: str
    role: str

    @model_validator(mode="after")
    def check_all(self):
        if not EMAIL_RE.match(self.email):
            raise ValueError("bad email")
        if self.role not in ROLES:
            raise ValueError("bad role")
        return self


class PolicyIn(InBase):
    approver_ids: list[str] = Field(default_factory=list)
    min_approvals: int = Field(1, ge=1, le=10)


class FlagIn(InBase):
    key: str = Field(..., min_length=2, max_length=120)
    value_type: str
    default_value: Any
    description: Optional[str] = Field(None, max_length=500)


class FlagPatchIn(InBase):
    default_value: Any
    description: Optional[str] = Field(None, max_length=500)


class VariantIn(InBase):
    key: str = Field(..., min_length=1, max_length=80)
    value: Any
    weight: float = Field(..., gt=0)
    is_control: bool = False


class GuardrailIn(InBase):
    metric_key: str
    op: Literal["gt", "lt"]
    threshold: float
    action: Literal["pause", "rollback"]


class ExperimentIn(InBase):
    name: str = Field(..., min_length=2, max_length=200)
    flag_key: str
    targeting: Optional[dict[str, Any]] = None
    variants: list[VariantIn] = Field(..., min_length=2)
    metrics: list[str] = Field(default_factory=lambda: ["conversion_rate"])
    guardrails: list[GuardrailIn] = Field(default_factory=list)
    domain: Optional[str] = Field(None, max_length=80)
    owner_id: Optional[str] = None

    @model_validator(mode="after")
    def check_metrics(self):
        for item in self.metrics:
            if item not in METRIC_KEYS:
                raise ValueError("bad metric")
        for g in self.guardrails:
            if g.metric_key not in METRIC_KEYS:
                raise ValueError("bad guardrail metric")
        s = sum(v.weight for v in self.variants)
        if s <= 0:
            raise ValueError("bad weights")
        return self


class ReviewIn(InBase):
    decision: Literal["approve", "reject"]
    comment: Optional[str] = Field(None, max_length=500)


class DecideIn(InBase):
    flag_key: str
    subject_id: str
    attrs: dict[str, Any] = Field(default_factory=dict)


class EventIn(InBase):
    event_id: str
    event_type: Literal["exposure", "conversion", "error", "latency", "custom"]
    subject_id: str
    decision_id: Optional[str] = None
    metric_key: Optional[str] = None
    value: Optional[float] = None
    ts: Optional[datetime] = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_event(self):
        if self.event_type in {"exposure", "conversion"} and not self.decision_id:
            raise ValueError("decision_id required")
        if self.event_type == "latency" and self.value is None:
            raise ValueError("value required for latency")
        return self


class OutcomeIn(InBase):
    result: Literal["rollout", "rollback", "no_effect"]
    reason: str = Field(..., min_length=3, max_length=500)


class ParticipationIn(InBase):
    max_variant_per_day: int = Field(..., ge=1, le=20)


class LearningIn(InBase):
    experiment_id: str
    hypothesis: str = Field(..., min_length=3, max_length=2000)
    main_metric: str = Field(..., min_length=2, max_length=120)
    summary: str = Field(..., min_length=3, max_length=4000)
    result: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = Field(None, max_length=4000)
    tags: list[str] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)


class LearningPatchIn(InBase):
    hypothesis: Optional[str] = Field(None, min_length=3, max_length=2000)
    main_metric: Optional[str] = Field(None, min_length=2, max_length=120)
    summary: Optional[str] = Field(None, min_length=3, max_length=4000)
    result: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = Field(None, max_length=4000)
    tags: Optional[list[str]] = None
    links: Optional[list[str]] = None

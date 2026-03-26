import re
from collections import defaultdict
from typing import Any

from fastapi import HTTPException

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ROLES = {"ADMIN", "EXPERIMENTER", "APPROVER", "VIEWER"}
VALUE_TYPES = {"bool", "int", "float", "str", "json"}
METRIC_KEYS = {"conversion_rate", "error_rate", "latency_p95"}

MET: dict[str, float] = defaultdict(float)


def check_value(value_type: str, value: Any):
    if value_type == "bool":
        if isinstance(value, bool):
            return value
        raise HTTPException(422, "нужен bool")
    if value_type == "int":
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raise HTTPException(422, "нужен int")
    if value_type == "float":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        raise HTTPException(422, "нужен float")
    if value_type == "str":
        if isinstance(value, str):
            return value
        raise HTTPException(422, "нужна строка")
    return value

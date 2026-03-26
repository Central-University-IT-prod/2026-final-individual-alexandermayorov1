import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

SECRET = os.getenv("APP_SECRET", "dev-secret-0123456789-0123456789")
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "24"))


def hash_pw(text: str) -> str:
    return bcrypt.hashpw(text.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_pw(text: str, hpw: str) -> bool:
    try:
        return bcrypt.checkpw(text.encode("utf-8"), hpw.encode("utf-8"))
    except Exception:
        return False


def make_token(user_id: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=TOKEN_HOURS)).timestamp()),
    }
    return jwt.encode(payload, SECRET, algorithm="HS256")


def read_token(token: str) -> dict:
    return jwt.decode(token, SECRET, algorithms=["HS256"])

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..core import MET
from ..db import get_db

router = APIRouter()


@router.get("/ping")
def ping():
    return {"status": "ok"}


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    return {"status": "ok", "ready": True}


@router.get("/metrics", response_class=PlainTextResponse)
def metrics():
    lines = []
    for key in sorted(MET.keys()):
        lines.append(f"{key} {MET[key]}")
    return "\n".join(lines) + "\n"

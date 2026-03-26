import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request

from .core import MET
from .db import Base, engine, get_db
from .routers.auth_users import router as auth_users_router
from .routers.experiments import router as experiments_router
from .routers.learnings import router as learnings_router
from .routers.policy_flags import router as policy_flags_router
from .routers.runtime import router as runtime_router
from .routers.system import router as system_router
from .services import get_setting, init_storage, seed_admin

log = logging.getLogger("ab-platform")
logging.basicConfig(level=logging.INFO, format="%(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_storage()
    Base.metadata.create_all(bind=engine)
    db = next(get_db())
    try:
        seed_admin(db)
        get_setting(db, "max_variant_per_day", 3)
    finally:
        db.close()
    yield


app = FastAPI(title="ab-platform", lifespan=lifespan)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = datetime.now(timezone.utc).replace(tzinfo=None)
    MET["http_requests_total"] += 1
    try:
        response = await call_next(request)
    except Exception:
        MET["http_errors_total"] += 1
        raise

    ms = (datetime.now(timezone.utc).replace(tzinfo=None) - start).total_seconds() * 1000
    if response.status_code >= 500:
        MET["http_errors_total"] += 1

    response.headers["X-Process-Time-Ms"] = str(round(ms, 2))

    row = {
        "kind": "http",
        "ts": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
        "method": request.method,
        "path": request.url.path,
        "status": response.status_code,
        "ms": round(ms, 2),
    }
    log.info(json.dumps(row, ensure_ascii=False))
    return response


app.include_router(system_router)
app.include_router(auth_users_router)
app.include_router(policy_flags_router)
app.include_router(experiments_router)
app.include_router(runtime_router)
app.include_router(learnings_router)

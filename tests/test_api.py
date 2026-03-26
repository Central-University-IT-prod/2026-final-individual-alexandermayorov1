import os
import uuid

import pytest
from fastapi.testclient import TestClient

os.environ["DB_URL"] = "sqlite:///./tests/test_app.db"
os.environ["ADMIN_EMAIL"] = "admin@test.ru"
os.environ["ADMIN_PASSWORD"] = "Admin_12345"

from src.db import Base, engine
from src.main import app


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c


def login(c: TestClient, email: str, password: str):
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth_header(token: str):
    return {"Authorization": f"Bearer {token}"}


def rnd_email(prefix: str):
    return f"{prefix}_{uuid.uuid4().hex[:8]}@mail.ru"


def make_run(c: TestClient, guardrail_threshold: float = 10.0):
    admin_token = login(c, "admin@test.ru", "Admin_12345")

    ap_email = rnd_email("ap")
    ex_email = rnd_email("ex")
    pwd = "Pass_12345A"

    r = c.post(
        "/api/users",
        json={"email": ap_email, "password": pwd, "role": "APPROVER"},
        headers=auth_header(admin_token),
    )
    assert r.status_code == 200, r.text
    ap_id = r.json()["id"]

    r = c.post(
        "/api/users",
        json={"email": ex_email, "password": pwd, "role": "EXPERIMENTER"},
        headers=auth_header(admin_token),
    )
    assert r.status_code == 200, r.text
    ex_id = r.json()["id"]

    r = c.put(
        f"/api/review-policy/{ex_id}",
        json={"approver_ids": [ap_id], "min_approvals": 1},
        headers=auth_header(admin_token),
    )
    assert r.status_code == 200, r.text

    ex_token = login(c, ex_email, pwd)
    ap_token = login(c, ap_email, pwd)

    flag_key = f"flag_{uuid.uuid4().hex[:8]}"
    r = c.post(
        "/api/flags",
        json={"key": flag_key, "value_type": "str", "default_value": "green"},
        headers=auth_header(ex_token),
    )
    assert r.status_code == 200, r.text

    exp_body = {
        "name": "Тест цвета",
        "flag_key": flag_key,
        "targeting": {"all": [{"field": "country", "op": "eq", "value": "RU"}]},
        "variants": [
            {"key": "A", "value": "blue", "weight": 70, "is_control": True},
            {"key": "B", "value": "red", "weight": 30, "is_control": False},
        ],
        "metrics": ["conversion_rate", "error_rate"],
        "guardrails": [
            {
                "metric_key": "error_rate",
                "op": "gt",
                "threshold": guardrail_threshold,
                "action": "pause",
            }
        ],
        "domain": "checkout",
    }
    r = c.post("/api/experiments", json=exp_body, headers=auth_header(ex_token))
    assert r.status_code == 200, r.text
    exp_id = r.json()["id"]

    r = c.post(f"/api/experiments/{exp_id}/submit", headers=auth_header(ex_token))
    assert r.status_code == 200, r.text

    r = c.post(
        f"/api/experiments/{exp_id}/review",
        json={"decision": "approve", "comment": "ок"},
        headers=auth_header(ap_token),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"

    r = c.post(f"/api/experiments/{exp_id}/start", headers=auth_header(ex_token))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "running"

    return {
        "admin_token": admin_token,
        "ex_token": ex_token,
        "ap_token": ap_token,
        "exp_id": exp_id,
        "flag_key": flag_key,
    }


def make_sub(c: TestClient):
    admin_token = login(c, "admin@test.ru", "Admin_12345")
    ex_email = rnd_email("ex")
    pwd = "Pass_12345A"

    r = c.post(
        "/api/users",
        json={"email": ex_email, "password": pwd, "role": "EXPERIMENTER"},
        headers=auth_header(admin_token),
    )
    assert r.status_code == 200, r.text
    ex_id = r.json()["id"]

    ex_token = login(c, ex_email, pwd)

    flag_key = f"flag_{uuid.uuid4().hex[:8]}"
    r = c.post(
        "/api/flags",
        json={"key": flag_key, "value_type": "str", "default_value": "green"},
        headers=auth_header(ex_token),
    )
    assert r.status_code == 200, r.text

    exp_body = {
        "name": "Только отправка",
        "flag_key": flag_key,
        "targeting": {"all": [{"field": "country", "op": "eq", "value": "RU"}]},
        "variants": [
            {"key": "A", "value": "blue", "weight": 70, "is_control": True},
            {"key": "B", "value": "red", "weight": 30, "is_control": False},
        ],
        "metrics": ["conversion_rate"],
        "guardrails": [],
        "domain": "checkout",
    }
    r = c.post("/api/experiments", json=exp_body, headers=auth_header(ex_token))
    assert r.status_code == 200, r.text
    exp_id = r.json()["id"]

    r = c.post(f"/api/experiments/{exp_id}/submit", headers=auth_header(ex_token))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "in_review"

    return {
        "admin_token": admin_token,
        "ex_token": ex_token,
        "ex_id": ex_id,
        "exp_id": exp_id,
        "flag_key": flag_key,
    }


def test_bad_event(client: TestClient):
    t = login(client, "admin@test.ru", "Admin_12345")
    r = client.post(
        "/api/events",
        json={"event_id": "e-1", "event_type": "exposure", "subject_id": "u-1"},
        headers=auth_header(t),
    )
    assert r.status_code == 422


def test_main_flow(client: TestClient):
    x = make_run(client, guardrail_threshold=10.0)
    t = x["ex_token"]

    r1 = client.post(
        "/api/decide",
        json={"flag_key": x["flag_key"], "subject_id": "u-100", "attrs": {"country": "RU"}},
        headers=auth_header(t),
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["source"] == "variant"

    r2 = client.post(
        "/api/decide",
        json={"flag_key": x["flag_key"], "subject_id": "u-100", "attrs": {"country": "RU"}},
        headers=auth_header(t),
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d1["variant_key"] == d2["variant_key"]

    r3 = client.post(
        "/api/decide",
        json={"flag_key": x["flag_key"], "subject_id": "u-101", "attrs": {"country": "US"}},
        headers=auth_header(t),
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["reason"] == "target_miss"

    e_id = f"ev-{uuid.uuid4().hex}"
    r = client.post(
        "/api/events",
        json={
            "event_id": e_id,
            "event_type": "exposure",
            "subject_id": "u-100",
            "decision_id": d1["decision_id"],
        },
        headers=auth_header(t),
    )
    assert r.status_code == 200, r.text

    r = client.post(
        "/api/events",
        json={
            "event_id": f"ev-{uuid.uuid4().hex}",
            "event_type": "conversion",
            "subject_id": "u-100",
            "decision_id": d1["decision_id"],
        },
        headers=auth_header(t),
    )
    assert r.status_code == 200, r.text

    r = client.get(f"/api/experiments/{x['exp_id']}/report", headers=auth_header(t))
    assert r.status_code == 200, r.text
    rep = r.json()
    assert len(rep["variants"]) == 2
    assert "conversion_rate" in rep["selected_metrics"]


def test_dup(client: TestClient):
    x = make_run(client, guardrail_threshold=10.0)
    t = x["ex_token"]

    d = client.post(
        "/api/decide",
        json={"flag_key": x["flag_key"], "subject_id": "u-200", "attrs": {"country": "RU"}},
        headers=auth_header(t),
    ).json()

    ev_id = f"ev-{uuid.uuid4().hex}"
    body = {
        "event_id": ev_id,
        "event_type": "exposure",
        "subject_id": "u-200",
        "decision_id": d["decision_id"],
    }
    r1 = client.post("/api/events", json=body, headers=auth_header(t))
    r2 = client.post("/api/events", json=body, headers=auth_header(t))

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r2.json()["status"] == "duplicate"


def test_pause(client: TestClient):
    x = make_run(client, guardrail_threshold=0.2)
    t = x["ex_token"]

    d = client.post(
        "/api/decide",
        json={"flag_key": x["flag_key"], "subject_id": "u-300", "attrs": {"country": "RU"}},
        headers=auth_header(t),
    ).json()

    client.post(
        "/api/events",
        json={
            "event_id": f"ev-{uuid.uuid4().hex}",
            "event_type": "exposure",
            "subject_id": "u-300",
            "decision_id": d["decision_id"],
        },
        headers=auth_header(t),
    )
    client.post(
        "/api/events",
        json={
            "event_id": f"ev-{uuid.uuid4().hex}",
            "event_type": "error",
            "subject_id": "u-300",
            "decision_id": d["decision_id"],
        },
        headers=auth_header(t),
    )

    r = client.get(f"/api/experiments/{x['exp_id']}", headers=auth_header(t))
    assert r.status_code == 200
    assert r.json()["status"] == "paused"

    r = client.get(f"/api/experiments/{x['exp_id']}/audit", headers=auth_header(t))
    assert r.status_code == 200
    kinds = [i["kind"] for i in r.json()["items"]]
    assert "guardrail_fired" in kinds
    assert "guardrail_action" in kinds


def test_default(client: TestClient):
    t = login(client, "admin@test.ru", "Admin_12345")
    flag_key = f"flag_{uuid.uuid4().hex[:8]}"

    r = client.post(
        "/api/flags",
        json={"key": flag_key, "value_type": "str", "default_value": "green"},
        headers=auth_header(t),
    )
    assert r.status_code == 200, r.text

    r = client.post(
        "/api/decide",
        json={"flag_key": flag_key, "subject_id": "u-no-exp", "attrs": {"country": "RU"}},
        headers=auth_header(t),
    )
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["source"] == "default"
    assert row["reason"] == "no_active_experiment"
    assert row["value"] == "green"


def test_start(client: TestClient):
    x = make_sub(client)
    r = client.post(
        f"/api/experiments/{x['exp_id']}/start",
        headers=auth_header(x["ex_token"]),
    )
    assert r.status_code == 409
    assert "не одобрен" in r.text


def test_no_show(client: TestClient):
    x = make_run(client, guardrail_threshold=10.0)
    t = x["ex_token"]

    d = client.post(
        "/api/decide",
        json={"flag_key": x["flag_key"], "subject_id": "u-401", "attrs": {"country": "RU"}},
        headers=auth_header(t),
    ).json()

    r = client.post(
        "/api/events",
        json={
            "event_id": f"ev-{uuid.uuid4().hex}",
            "event_type": "conversion",
            "subject_id": "u-401",
            "decision_id": d["decision_id"],
        },
        headers=auth_header(t),
    )
    assert r.status_code == 200, r.text

    r = client.get(f"/api/experiments/{x['exp_id']}/report", headers=auth_header(t))
    assert r.status_code == 200, r.text
    rep = r.json()
    total_conv = sum(v["conversions"] for v in rep["variants"])
    assert total_conv == 0


def test_weights(client: TestClient):
    x = make_run(client, guardrail_threshold=10.0)
    t = x["ex_token"]

    cnt = {"A": 0, "B": 0}
    total = 400
    for i in range(total):
        r = client.post(
            "/api/decide",
            json={
                "flag_key": x["flag_key"],
                "subject_id": f"user-{i}",
                "attrs": {"country": "RU"},
            },
            headers=auth_header(t),
        )
        assert r.status_code == 200, r.text
        key = r.json()["variant_key"]
        cnt[key] += 1

    rate_a = cnt["A"] / total
    rate_b = cnt["B"] / total
    assert 0.60 <= rate_a <= 0.80
    assert 0.20 <= rate_b <= 0.40


def test_system(client: TestClient):
    r = client.get("/ping")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["ready"] is True

    r = client.get("/metrics")
    assert r.status_code == 200
    assert "http_requests_total" in r.text


def test_users(client: TestClient):
    admin_t = login(client, "admin@test.ru", "Admin_12345")
    email = rnd_email("reg")
    pwd = "Pass_12345A"

    r = client.post("/api/auth/register", json={"email": email, "password": pwd})
    assert r.status_code == 200, r.text
    user_id = r.json()["user"]["id"]

    r = client.post("/api/auth/register", json={"email": email, "password": pwd})
    assert r.status_code == 409

    user_t = login(client, email, pwd)
    r = client.get("/api/users/me", headers=auth_header(user_t))
    assert r.status_code == 200
    assert r.json()["email"] == email.lower()
    assert r.json()["role"] == "EXPERIMENTER"

    r = client.post("/api/auth/login", json={"email": email, "password": "Bad_12345"})
    assert r.status_code == 401

    r = client.get("/api/users", headers=auth_header(user_t))
    assert r.status_code == 403

    r = client.get("/api/users?limit=10&offset=0", headers=auth_header(admin_t))
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 1

    r = client.patch(f"/api/users/{user_id}/role?role=BAD_ROLE", headers=auth_header(admin_t))
    assert r.status_code == 422

    r = client.patch(f"/api/users/{user_id}/role?role=VIEWER", headers=auth_header(admin_t))
    assert r.status_code == 200
    assert r.json()["role"] == "VIEWER"

    r = client.patch(f"/api/users/{user_id}/active?is_active=false", headers=auth_header(admin_t))
    assert r.status_code == 200
    assert r.json()["is_active"] is False

    r = client.post("/api/auth/login", json={"email": email, "password": pwd})
    assert r.status_code == 423

    r = client.patch("/api/users/no-such-user/active?is_active=true", headers=auth_header(admin_t))
    assert r.status_code == 404


def test_flags(client: TestClient):
    admin_t = login(client, "admin@test.ru", "Admin_12345")
    pwd = "Pass_12345A"

    ap_email = rnd_email("ap")
    ex_email = rnd_email("ex")
    vw_email = rnd_email("vw")

    r = client.post(
        "/api/users",
        json={"email": ap_email, "password": pwd, "role": "APPROVER"},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 200, r.text
    ap_id = r.json()["id"]

    r = client.post(
        "/api/users",
        json={"email": ex_email, "password": pwd, "role": "EXPERIMENTER"},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 200, r.text
    ex_id = r.json()["id"]

    r = client.post(
        "/api/users",
        json={"email": vw_email, "password": pwd, "role": "VIEWER"},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 200, r.text
    vw_id = r.json()["id"]

    r = client.put(
        "/api/review-policy/no-such-user",
        json={"approver_ids": [ap_id], "min_approvals": 1},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 404

    r = client.put(
        f"/api/review-policy/{ex_id}",
        json={"approver_ids": [vw_id], "min_approvals": 1},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 422

    r = client.put(
        f"/api/review-policy/{ex_id}",
        json={"approver_ids": [ap_id], "min_approvals": 1},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 200
    assert r.json()["min_approvals"] == 1

    r = client.put(
        f"/api/review-policy/{ex_id}",
        json={"approver_ids": [ap_id], "min_approvals": 2},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 200
    assert r.json()["min_approvals"] == 2

    ex_t = login(client, ex_email, pwd)
    r = client.get(f"/api/review-policy/{ex_id}", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["min_approvals"] == 2

    flag_key = f"flag_{uuid.uuid4().hex[:8]}"
    r = client.post(
        "/api/flags",
        json={"key": flag_key, "value_type": "bad", "default_value": "x"},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 422

    r = client.post(
        "/api/flags",
        json={"key": flag_key, "value_type": "int", "default_value": "x"},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 422

    r = client.post(
        "/api/flags",
        json={
            "key": flag_key,
            "value_type": "int",
            "default_value": 1,
            "description": "тестовый флаг",
        },
        headers=auth_header(ex_t),
    )
    assert r.status_code == 200, r.text

    r = client.post(
        "/api/flags",
        json={"key": flag_key, "value_type": "int", "default_value": 1},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 409

    r = client.get("/api/flags?limit=10&offset=0", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 1

    r = client.get(f"/api/flags/{flag_key}", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["default_value"] == 1

    r = client.get("/api/flags/no-such-flag", headers=auth_header(ex_t))
    assert r.status_code == 404

    r = client.patch(
        "/api/flags/no-such-flag",
        json={"default_value": 2, "description": "новое"},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 404

    r = client.patch(
        f"/api/flags/{flag_key}",
        json={"default_value": 2, "description": "новое"},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 200
    assert r.json()["default_value"] == 2


def test_experiments(client: TestClient):
    x = make_run(client, guardrail_threshold=10.0)
    ex_t = x["ex_token"]
    ap_t = x["ap_token"]
    admin_t = x["admin_token"]
    exp_id = x["exp_id"]

    r = client.get("/api/experiments?status=running&limit=10&offset=0", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 1

    r = client.post(f"/api/experiments/{exp_id}/pause", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["status"] == "paused"

    r = client.post(f"/api/experiments/{exp_id}/pause", headers=auth_header(ex_t))
    assert r.status_code == 409

    r = client.post(f"/api/experiments/{exp_id}/resume", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["status"] == "running"

    exp_body = {
        "name": "Второй тест",
        "flag_key": x["flag_key"],
        "targeting": {"all": [{"field": "country", "op": "eq", "value": "RU"}]},
        "variants": [
            {"key": "A", "value": "blue", "weight": 50, "is_control": True},
            {"key": "B", "value": "red", "weight": 50, "is_control": False},
        ],
        "metrics": ["conversion_rate"],
        "guardrails": [],
        "domain": "checkout_2",
    }
    r = client.post("/api/experiments", json=exp_body, headers=auth_header(ex_t))
    assert r.status_code == 200, r.text
    exp2_id = r.json()["id"]

    r = client.post(f"/api/experiments/{exp2_id}/submit", headers=auth_header(ex_t))
    assert r.status_code == 200
    r = client.post(
        f"/api/experiments/{exp2_id}/review",
        json={"decision": "approve", "comment": "ок"},
        headers=auth_header(ap_t),
    )
    assert r.status_code == 200
    r = client.post(f"/api/experiments/{exp2_id}/start", headers=auth_header(ex_t))
    assert r.status_code == 409
    assert "уже запущен" in r.text

    r = client.post(f"/api/experiments/{exp_id}/finish", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["status"] == "finished"

    r = client.post(
        f"/api/experiments/{exp_id}/outcome",
        json={"result": "rollout", "reason": "выглядит хорошо"},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 200
    assert r.json()["result"] == "rollout"

    r = client.get(
        f"/api/experiments/{exp_id}/report?from_ts=2030-01-01T00:00:00Z&to_ts=2029-01-01T00:00:00Z",
        headers=auth_header(ex_t),
    )
    assert r.status_code == 422

    r = client.get(f"/api/experiments/{exp_id}/audit", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 1

    r = client.get("/api/settings/participation", headers=auth_header(admin_t))
    assert r.status_code == 200
    assert r.json()["max_variant_per_day"] >= 1

    r = client.put(
        "/api/settings/participation",
        json={"max_variant_per_day": 2},
        headers=auth_header(admin_t),
    )
    assert r.status_code == 200
    assert r.json()["max_variant_per_day"] == 2

    r = client.get("/api/settings/participation", headers=auth_header(ex_t))
    assert r.status_code == 403

    r = client.get("/api/experiments/no-such-exp", headers=auth_header(ex_t))
    assert r.status_code == 404


def test_learn(client: TestClient):
    x = make_run(client, guardrail_threshold=10.0)
    ex_t = x["ex_token"]
    ap_t = x["ap_token"]
    exp1_id = x["exp_id"]

    r = client.get("/api/learnings/no-such-id", headers=auth_header(ex_t))
    assert r.status_code == 404

    body1 = {
        "experiment_id": exp1_id,
        "hypothesis": "Новый цвет кнопки может поднять конверсию",
        "main_metric": "conversion_rate",
        "summary": "Вариант A лучше на пользователях из RU",
        "result": "rollout",
        "notes": "Проверяли одну неделю",
        "tags": ["checkout", "button", "ru"],
        "links": ["https://demo.test/otchet/1"],
    }
    r = client.post("/api/learnings", json=body1, headers=auth_header(ex_t))
    assert r.status_code == 200, r.text
    learning_id = r.json()["id"]

    r = client.post("/api/learnings", json=body1, headers=auth_header(ex_t))
    assert r.status_code == 409

    r = client.get(f"/api/learnings/{learning_id}", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["experiment_id"] == exp1_id

    r = client.patch(
        f"/api/learnings/{learning_id}",
        json={"summary": "обновили"},
        headers=auth_header(ap_t),
    )
    assert r.status_code == 403

    r = client.patch(
        f"/api/learnings/{learning_id}",
        json={"summary": "Результат обновили", "tags": ["checkout", "лучшее"]},
        headers=auth_header(ex_t),
    )
    assert r.status_code == 200
    assert "лучшее" in r.json()["tags"]

    r = client.get("/api/learnings?tag=лучшее", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    r = client.get("/api/learnings?q=конверсию", headers=auth_header(ex_t))
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    exp_body = {
        "name": "Второй вывод",
        "flag_key": x["flag_key"],
        "targeting": {"all": [{"field": "country", "op": "eq", "value": "RU"}]},
        "variants": [
            {"key": "A", "value": "blue", "weight": 50, "is_control": True},
            {"key": "B", "value": "red", "weight": 50, "is_control": False},
        ],
        "metrics": ["conversion_rate"],
        "guardrails": [],
        "domain": "checkout-learn",
    }
    r = client.post("/api/experiments", json=exp_body, headers=auth_header(ex_t))
    assert r.status_code == 200, r.text
    exp2_id = r.json()["id"]

    body2 = {
        "experiment_id": exp2_id,
        "hypothesis": "Размер кнопки может влиять на конверсию",
        "main_metric": "conversion_rate",
        "summary": "Похожий эксперимент в той же зоне",
        "result": "no_effect",
        "tags": ["checkout", "size"],
        "links": [],
    }
    r = client.post("/api/learnings", json=body2, headers=auth_header(ex_t))
    assert r.status_code == 200, r.text

    r = client.get(f"/api/learnings/similar/{exp1_id}", headers=auth_header(ex_t))
    assert r.status_code == 200, r.text
    rows = r.json()["items"]
    assert len(rows) >= 1
    assert any(item["experiment_id"] == exp2_id for item in rows)

    r = client.post(
        "/api/learnings",
        json={
            "experiment_id": "no-exp",
            "hypothesis": "x1x",
            "main_metric": "conversion_rate",
            "summary": "x2x",
        },
        headers=auth_header(ex_t),
    )
    assert r.status_code == 404

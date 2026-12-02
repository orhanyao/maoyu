"""Regression checks for origin, timestamp and concurrent state transitions.

Concurrency checks stop one request after its state read with an Event, then
attempt the competing request. A zero SQLite busy timeout makes lock contention
observable without sleeps; after releasing the first request the operation is
retried. Each test uses its own database and never alters the demo data.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import importlib
import sqlite3
import threading

from fastapi.testclient import TestClient
import pytest


@pytest.fixture
def isolated_app(tmp_path, monkeypatch):
    monkeypatch.setenv("MAOYU_DATA_DIR", str(tmp_path / "import-state"))
    monkeypatch.setenv("MAOYU_SEED_DEMO", "0")
    monkeypatch.setenv("MAOYU_MODEL_MODE", "lightweight")
    module = importlib.import_module("app.main")
    app = module.create_app(tmp_path / "database", model_mode="lightweight", seed=False)
    return module, app


@pytest.mark.parametrize("origin", [
    "https://testserver",       # Same host, different protocol.
    "http://testserver:8001",   # Same host, different port.
    "http://[",                # URL parser must not cause a server error.
    "http://testserver:broken",
    "http://user@testserver",  # Credentials are not part of a browser origin.
    "null",
])
def test_invalid_or_cross_origin_request_does_not_mutate(isolated_app, origin):
    _, app = isolated_app
    with TestClient(app) as client:
        response = client.post("/api/cats", json={"name": "不应创建"}, headers={"Origin": origin})
        assert response.status_code == 403
        assert client.get("/api/cats").json() == []


def test_default_http_port_is_equivalent_to_omitted_port(isolated_app):
    _, app = isolated_app
    with TestClient(app) as client:
        response = client.post("/api/cats", json={"name": "同源创建"}, headers={"Origin": "http://testserver:80"})
        assert response.status_code == 201


def test_utc_underflow_is_validation_error_without_sighting_write(isolated_app):
    _, app = isolated_app
    with TestClient(app) as client:
        cat = client.post("/api/cats", json={"name": "日期边界测试"}).json()
        response = client.post("/api/sightings", json={
            "cat_id": cat["id"], "latitude": 31, "longitude": 121,
            "location": "虚构测试点", "observed_at": "0001-01-01T00:00:00+23:59",
        })
        assert response.status_code == 422
        assert client.get("/api/sightings").json() == []
        assert client.get("/api/dashboard").status_code == 200


def pause_first_state_read(module, monkeypatch):
    """Expose the former read/write race while allowing either serial order."""
    state_read = threading.Event()
    release_request = threading.Event()
    original_require_cat = module.require_cat
    original_connect = module.connect
    state_lock = threading.Lock()
    first_read = True

    def paused_require_cat(conn, cat_id):
        nonlocal first_read
        result = original_require_cat(conn, cat_id)
        with state_lock:
            should_pause = first_read
            first_read = False
        if should_pause:
            state_read.set()
            assert release_request.wait(timeout=10), "Test did not release the paused request"
        return result

    @contextmanager
    def fail_fast_connection(path):
        with original_connect(path) as conn:
            # Production waits for the lock. Tests observe and retry it so no
            # arbitrary sleep or scheduler-dependent timeout is needed.
            conn.execute("PRAGMA busy_timeout=0")
            yield conn

    monkeypatch.setattr(module, "require_cat", paused_require_cat)
    monkeypatch.setattr(module, "connect", fail_fast_connection)
    return state_read, release_request


def attempt_competing_request(operation):
    try:
        return operation()
    except sqlite3.OperationalError as error:
        assert "locked" in str(error).lower()
        return None


def test_concurrent_application_cannot_survive_approval_as_pending(isolated_app, monkeypatch):
    module, app = isolated_app
    with TestClient(app) as submitter, TestClient(app) as reviewer:
        cat = submitter.post("/api/cats", json={"name": "并发领养测试", "adoption_status": "available"}).json()
        payload = {"cat_id": cat["id"], "applicant": "演示申请人", "contact": "demo@example.invalid",
                   "home": "演示稳定住所", "experience": "演示", "commitment": True}
        first = submitter.post("/api/adoptions", json=payload).json()
        state_read, release_request = pause_first_state_read(module, monkeypatch)

        def approve():
            return reviewer.patch(f"/api/adoptions/{first['id']}", json={"status": "approved"})

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(submitter.post, "/api/adoptions", json={**payload, "applicant": "另一位申请人"})
            try:
                assert state_read.wait(timeout=10), "Application did not reach availability check"
                approved = attempt_competing_request(approve)
            finally:
                release_request.set()
            submitted = pending.result(timeout=10)
        if approved is None:
            approved = approve()

        assert approved.status_code == 200
        assert submitted.status_code in (201, 409)
        assert reviewer.get(f"/api/cats/{cat['id']}").json()["adoption_status"] == "adopted"
        rows = reviewer.get("/api/adoptions").json()
        assert sum(row["status"] == "approved" for row in rows) == 1
        assert all(row["status"] != "pending" for row in rows)


def test_rescue_cannot_invalidate_an_inflight_tnr_health_check(isolated_app, monkeypatch):
    module, app = isolated_app
    with TestClient(app) as carer, TestClient(app) as reporter:
        cat = carer.post("/api/cats", json={"name": "并发照护测试", "health": "healthy"}).json()
        state_read, release_request = pause_first_state_read(module, monkeypatch)

        def report_rescue():
            return reporter.post("/api/posts", json={"cat_id": cat["id"], "author": "演示观察员",
                                  "category": "rescue", "content": "需先进行专业评估"})

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(carer.post, f"/api/cats/{cat['id']}/care",
                                  json={"kind": "tnr", "notes": "演示已完成绝育记录"})
            try:
                assert state_read.wait(timeout=10), "TNR did not reach health check"
                rescue = attempt_competing_request(report_rescue)
            finally:
                release_request.set()
            tnr = pending.result(timeout=10)

        if rescue is None:
            # TNR was serialized before the newly reported rescue.
            assert tnr.status_code == 201
            rescue = report_rescue()
        else:
            # If a rescue committed first, the later TNR must reject it.
            assert rescue.status_code == 201
            assert tnr.status_code == 409
        assert rescue.status_code == 201
        assert reporter.get(f"/api/cats/{cat['id']}").json()["health"] == "urgent"

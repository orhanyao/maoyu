"""Business API acceptance tests; every test uses an isolated local database.

Image tests deliberately use a generated pattern rather than a real animal.
They verify the offline pipeline and state transitions, not cat-ID accuracy.
"""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import importlib

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Import-time app creation must also stay out of the user's demo database.
    monkeypatch.setenv("MAOYU_DATA_DIR", str(tmp_path / "import-state"))
    monkeypatch.setenv("MAOYU_SEED_DEMO", "0")
    monkeypatch.setenv("MAOYU_MODEL_MODE", "lightweight")
    module = importlib.import_module("app.main")
    app = module.create_app(tmp_path / "database", model_mode="lightweight", seed=False)
    with TestClient(app) as session:
        yield session


def new_cat(client, **updates):
    payload = {
        "name": "测试猫",
        "sex": "female",
        "color": "橘白",
        "community": "测试社区",
        "adoption_status": "available",
    }
    response = client.post("/api/cats", json={**payload, **updates})
    assert response.status_code == 201, response.text
    return response.json()


def pattern_png():
    image = Image.new("RGB", (96, 80), "#d69c51")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 40, 96, 80), fill="#fcf1d6")
    draw.ellipse((18, 10, 70, 62), fill="#4f4b46")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def sighting(cat_id, **updates):
    return {
        "cat_id": cat_id,
        "latitude": 31.2200,
        "longitude": 121.4500,
        "location": "虚构测试点",
        "observed_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        **updates,
    }


def adoption(cat_id, **updates):
    return {
        "cat_id": cat_id,
        "applicant": "演示申请人",
        "contact": "test@example.invalid",
        "home": "演示信息：封窗并提供稳定住所",
        "experience": "测试流程，无真实申请",
        "commitment": True,
        **updates,
    }


def test_empty_database_health_and_cat_crud(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["model_mode"] == "lightweight"
    assert health.json()["model_ready"] is True
    assert client.get("/api/cats").json() == []

    cat = new_cat(client)
    assert isinstance(cat["id"], int)
    assert cat["neutered"] is False
    response = client.patch(f"/api/cats/{cat['id']}", json={"name": "小橘", "vaccinated": True})
    assert response.status_code == 200
    assert response.json()["vaccinated"] is True
    assert client.get("/api/cats", params={"q": "小橘", "community": "测试社区"}).json()[0]["id"] == cat["id"]
    assert client.get("/api/cats", params={"community": "另一个社区"}).json() == []
    detail = client.get(f"/api/cats/{cat['id']}").json()
    assert detail["name"] == "小橘"
    assert detail["photos"] == detail["care"] == detail["sightings"] == []
    assert client.get("/api/cats/99999").status_code == 404
    assert client.patch(f"/api/cats/{cat['id']}", json={"name": None}).status_code == 422
    assert client.post("/api/cats", json={"name": "   "}).status_code == 422


def test_gallery_recognition_requires_human_confirmed_sighting(client):
    cat = new_cat(client)
    picture = pattern_png()
    empty = client.post("/api/recognize", files={"file": ("query.png", picture, "image/png")})
    assert empty.status_code == 200
    assert empty.json()["results"][0]["decision"] == "unknown"
    assert empty.json()["results"][0]["reason"] == "empty_gallery"

    registered = client.post(f"/api/cats/{cat['id']}/photos", files={"file": ("../../image.png", picture, "image/png")})
    assert registered.status_code == 201
    assert registered.json()["feature_version"].startswith("lightweight-")
    image_url = registered.json()["image_url"]
    assert image_url.startswith("/uploads/")
    assert ".." not in image_url
    assert client.get(image_url).status_code == 200

    result = client.post("/api/recognize", files={"file": ("query.png", picture, "image/png")})
    assert result.status_code == 200
    assert result.json()["mode"] == "lightweight"
    first = result.json()["results"][0]
    assert first["decision"] == "matched"
    assert first["suggested_cat_id"] == cat["id"]
    assert first["candidates"][0]["score"] == pytest.approx(1.0)
    assert client.get("/api/sightings").json() == []  # No automatic identity write.

    saved = client.post("/api/sightings", json=sighting(cat["id"], image_url=result.json()["image_url"]))
    assert saved.status_code == 201
    assert saved.json()["cat_id"] == cat["id"]
    assert len(client.get(f"/api/cats/{cat['id']}").json()["photos"]) == 1


@pytest.mark.parametrize("payload,filename", [(b"not an image", "bad.jpg"), (b"", "empty.png")])
def test_bad_uploads_are_rejected_without_gallery_writes(client, payload, filename):
    cat = new_cat(client)
    for endpoint in ["/api/recognize", f"/api/cats/{cat['id']}/photos"]:
        response = client.post(endpoint, files={"file": (filename, payload, "image/png")})
        assert response.status_code == 422
        assert response.json()["detail"]
    assert client.get(f"/api/cats/{cat['id']}").json()["photos"] == []


def test_sightings_are_chronological_and_utc_normalized(client):
    cat = new_cat(client)
    later = datetime.now(timezone.utc) - timedelta(hours=1)
    earlier = later - timedelta(hours=2)
    for observed in [later, earlier]:
        response = client.post("/api/sightings", json=sighting(cat["id"], observed_at=observed.isoformat()))
        assert response.status_code == 201
    rows = client.get("/api/sightings", params={"cat_id": cat["id"]}).json()
    assert [datetime.fromisoformat(row["observed_at"]) for row in rows] == [earlier, later]

    offset_time = earlier.astimezone(timezone(timedelta(hours=8))).isoformat()
    response = client.post("/api/sightings", json=sighting(cat["id"], observed_at=offset_time))
    assert response.status_code == 201
    assert response.json()["observed_at"].endswith("+00:00")


@pytest.mark.parametrize("change", [
    {"latitude": 91}, {"latitude": -91}, {"longitude": 181}, {"longitude": -181},
    {"observed_at": "2020-01-01T12:00:00"},
    {"observed_at": "not-a-date"},
    {"observed_at": "2999-01-01T12:00:00+00:00"},
    {"image_url": "/uploads/../../README.md"},
    {"image_url": "/uploads/" + "a" * 32 + ".jpg"},
])
def test_invalid_sighting_data_is_rejected(client, change):
    cat = new_cat(client)
    response = client.post("/api/sightings", json=sighting(cat["id"], **change))
    assert response.status_code == 422
    assert client.get("/api/sightings").json() == []


def test_missing_cat_references_are_rejected(client):
    assert client.post("/api/sightings", json=sighting(99999)).status_code == 404
    assert client.post("/api/cats/99999/care", json={"kind": "tnr", "notes": "测试"}).status_code == 404
    assert client.post("/api/adoptions", json=adoption(99999)).status_code == 404
    assert client.post("/api/posts", json={"cat_id": 99999, "author": "测试", "content": "测试"}).status_code == 404
    assert client.post("/api/cats/99999/photos", files={"file": ("query.png", pattern_png(), "image/png")}).status_code == 404


def test_rescue_care_and_tnr_update_dashboard(client):
    cat = new_cat(client)
    client.post("/api/sightings", json=sighting(cat["id"]))
    before = client.get("/api/dashboard").json()
    assert before["counts"]["neutered"] == 0
    assert before["tnr"][0]["score"] == 72

    post = client.post("/api/posts", json={"cat_id": cat["id"], "author": "演示志愿者", "category": "rescue", "content": "需要专业人员评估"})
    assert post.status_code == 201
    assert client.get(f"/api/cats/{cat['id']}").json()["health"] == "urgent"
    dashboard = client.get("/api/dashboard").json()
    assert dashboard["counts"]["open_rescues"] == 1
    assert dashboard["tnr"][0]["defer"] is True
    assert any(alert["type"] == "rescue" for alert in dashboard["alerts"])
    blocked = client.post(f"/api/cats/{cat['id']}/care", json={"kind": "tnr", "notes": "不应在紧急状态直接绝育"})
    assert blocked.status_code == 409

    rescued = client.post(f"/api/cats/{cat['id']}/care", json={"kind": "rescue", "notes": "已由专业人员处理，继续观察"})
    assert rescued.status_code == 201
    assert rescued.json()["cat"]["health"] == "observe"
    assert client.get("/api/dashboard").json()["counts"]["open_rescues"] == 0
    client.patch(f"/api/cats/{cat['id']}", json={"health": "healthy"})
    for kind, field in [("vaccine", "vaccinated"), ("tnr", "neutered")]:
        response = client.post(f"/api/cats/{cat['id']}/care", json={"kind": kind, "notes": "演示记录"})
        assert response.status_code == 201
        assert response.json()["cat"][field] is True
    dashboard = client.get("/api/dashboard").json()
    assert dashboard["counts"]["neutered"] == 1
    assert dashboard["tnr"] == []
    assert len(client.get(f"/api/cats/{cat['id']}").json()["care"]) == 3


def test_approval_closes_competing_applications_and_prevents_re_review(client):
    cat = new_cat(client)
    first = client.post("/api/adoptions", json=adoption(cat["id"]))
    second = client.post("/api/adoptions", json=adoption(cat["id"], applicant="另一位演示申请人"))
    assert first.status_code == second.status_code == 201
    assert client.get("/api/dashboard").json()["counts"]["adoptions"] == 2
    approved = client.patch(f"/api/adoptions/{first.json()['id']}", json={"status": "approved"})
    assert approved.status_code == 200
    statuses = {row["id"]: row["status"] for row in client.get("/api/adoptions").json()}
    assert statuses == {first.json()["id"]: "approved", second.json()["id"]: "rejected"}
    assert client.get(f"/api/cats/{cat['id']}").json()["adoption_status"] == "adopted"
    assert client.get("/api/dashboard").json()["counts"]["adoptions"] == 0
    assert client.post("/api/adoptions", json=adoption(cat["id"])).status_code == 409
    assert client.patch(f"/api/adoptions/{first.json()['id']}", json={"status": "rejected"}).status_code == 409
    assert client.patch(f"/api/adoptions/{second.json()['id']}", json={"status": "approved"}).status_code == 409
    assert client.patch("/api/adoptions/99999", json={"status": "approved"}).status_code == 404


def test_adoption_review_rechecks_current_availability(client):
    cat = new_cat(client)
    application = client.post("/api/adoptions", json=adoption(cat["id"])).json()
    client.patch(f"/api/cats/{cat['id']}", json={"adoption_status": "unavailable"})
    assert client.patch(f"/api/adoptions/{application['id']}", json={"status": "approved"}).status_code == 409
    assert client.get("/api/adoptions").json()[0]["status"] == "pending"
    assert client.patch(f"/api/adoptions/{application['id']}", json={"status": "rejected"}).status_code == 200
    assert client.post("/api/adoptions", json=adoption(cat["id"], commitment=False)).status_code == 422


def test_records_persist_across_application_restart(client):
    cat = new_cat(client)
    client.post("/api/sightings", json=sighting(cat["id"]))
    client.post("/api/posts", json={"cat_id": cat["id"], "author": "演示", "content": "重启测试"})
    client.post("/api/adoptions", json=adoption(cat["id"]))
    client.post(f"/api/cats/{cat['id']}/care", json={"kind": "vaccine", "notes": "重启测试"})
    from app.main import create_app
    with TestClient(create_app(client.app.state.db_path.parent, model_mode="lightweight", seed=False)) as restarted:
        detail = restarted.get(f"/api/cats/{cat['id']}").json()
        assert detail["vaccinated"] is True
        assert len(detail["sightings"]) == len(detail["care"]) == 1
        assert len(restarted.get("/api/posts").json()) == 1
        assert len(restarted.get("/api/adoptions").json()) == 1
        assert len(restarted.get("/api/cats").json()) == 1


def test_reenabling_seed_does_not_pollute_existing_database(client):
    """A non-demo first run must not acquire fictional data on later startup."""
    cat = new_cat(client, name="用户已有档案")
    client.post("/api/sightings", json=sighting(cat["id"]))
    from app.main import create_app
    with TestClient(create_app(client.app.state.db_path.parent, model_mode="lightweight", seed=True)) as restarted:
        assert [row["name"] for row in restarted.get("/api/cats").json()] == ["用户已有档案"]
        assert len(restarted.get("/api/sightings").json()) == 1
        assert restarted.get("/api/posts").json() == []


def test_demo_seed_initializes_once_without_duplicate_records(client, tmp_path):
    from app.main import create_app
    directory = tmp_path / "seeded-demo"
    for _ in range(2):
        with TestClient(create_app(directory, model_mode="lightweight", seed=True)) as seeded:
            assert len(seeded.get("/api/cats").json()) == 4
            assert len(seeded.get("/api/sightings").json()) == 12
            assert len(seeded.get("/api/posts").json()) == 2
            assert all("演示" in cat["description"] for cat in seeded.get("/api/cats").json())


def test_report_uses_current_counts_and_safe_table_values(client):
    cat = new_cat(client, name="测试|猫\n新行")
    client.post("/api/sightings", json=sighting(cat["id"]))
    response = client.get("/api/report")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "attachment" in response.headers["content-disposition"]
    assert "猫咪档案：1" in response.text
    assert "目击记录：1" in response.text
    assert "测试／猫 新行" in response.text
    assert "不调用大模型" in response.text


def test_cross_origin_writes_are_blocked_but_same_origin_works(client):
    denied = client.post("/api/cats", json={"name": "不应写入"}, headers={"Origin": "https://example.invalid"})
    assert denied.status_code == 403
    assert client.get("/api/cats").json() == []
    accepted = client.post("/api/cats", json={"name": "本地写入"}, headers={"Origin": "http://testserver"})
    assert accepted.status_code == 201


def test_dashboard_community_grid_stats_and_report(client):
    c1 = new_cat(client, name="梧桐一号", community="梧桐社区", neutered=True)
    c2 = new_cat(client, name="梧桐二号", community="梧桐社区", neutered=False, health="urgent")
    c3 = new_cat(client, name="银杏一号", community="银杏社区", neutered=False)
    client.post("/api/sightings", json=sighting(c1["id"]))
    client.post("/api/sightings", json=sighting(c2["id"]))
    client.post("/api/sightings", json=sighting(c3["id"]))

    stats = client.get("/api/dashboard").json()["community_stats"]
    assert [row["community"] for row in stats] == ["梧桐社区", "银杏社区"]
    wutong, yinxing = stats
    assert wutong == {
        "community": "梧桐社区",
        "total": 2,
        "neutered": 1,
        "unneutered": 1,
        "neuter_rate": 50.0,
        "urgent": 1,
        "sightings": 2,
    }
    assert yinxing == {
        "community": "银杏社区",
        "total": 1,
        "neutered": 0,
        "unneutered": 1,
        "neuter_rate": 0.0,
        "urgent": 0,
        "sightings": 1,
    }
    report_text = client.get("/api/report").text
    assert "## 社区网格统计" in report_text
    assert "| 梧桐社区 | 2 | 1 | 50.0% | 1 | 2 |" in report_text
    assert "| 银杏社区 | 1 | 0 | 0.0% | 0 | 1 |" in report_text


def test_feature_version_isolation_ignores_other_mode_photos(client):
    from app.db import connect

    cat = new_cat(client, name="模式隔离猫")
    with connect(client.app.state.db_path) as conn:
        conn.execute(
            "INSERT INTO photos(cat_id,image_url,features,feature_version) VALUES(?,?,?,?)",
            (cat["id"], "/static/cat-1.svg", "[1.0, 0.0]", "yolo11n-densenet121-imagenet-v1"),
        )
    detail = client.get(f"/api/cats/{cat['id']}").json()
    assert len(detail["photos"]) == 1
    assert detail["photos"][0]["feature_version"] == "yolo11n-densenet121-imagenet-v1"

    result = client.post("/api/recognize", files={"file": ("query.png", pattern_png(), "image/png")})
    assert result.status_code == 200
    assert result.json()["results"][0]["reason"] == "empty_gallery"
    assert result.json()["results"][0]["suggested_cat_id"] is None


def test_missing_cat_7day_alert_skips_adopted_cats(client):
    active_cat = new_cat(client, name="久未现身猫", adoption_status="available")
    adopted_cat = new_cat(client, name="已被领养猫", adoption_status="adopted")
    old_time = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()
    client.post("/api/sightings", json=sighting(active_cat["id"], observed_at=old_time))
    client.post("/api/sightings", json=sighting(adopted_cat["id"], observed_at=old_time))

    alerts = client.get("/api/dashboard").json()["alerts"]
    missing_ids = [a["cat_id"] for a in alerts if a["type"] == "missing"]
    assert missing_ids == [active_cat["id"]]

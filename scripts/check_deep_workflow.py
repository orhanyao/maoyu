"""Opt-in HTTP API acceptance test using real deep models and isolated data."""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from PIL import Image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True, help="Local single-cat photo")
    parser.add_argument("--multi-image", type=Path, required=True, help="Local two-cat photo")
    parser.add_argument("--model-dir", type=Path, default=Path(__file__).resolve().parents[1] / "models")
    args = parser.parse_args()
    single = args.image.read_bytes()
    multiple = args.multi_image.read_bytes()
    blank = io.BytesIO()
    Image.new("RGB", (640, 480), "white").save(blank, format="PNG")
    steps = []

    def expect(response, status, action):
        if response.status_code != status:
            raise AssertionError(f"{action}: expected HTTP {status}, got {response.status_code}: {response.text}")
        steps.append({"action": action, "status": response.status_code, "passed": True})
        return response.json()

    def upload(client, endpoint, data, name="photo.png"):
        return client.post(endpoint, files={"file": (name, data, "image/png")})

    # main.py creates its ASGI app on import. Configure that instance before
    # importing, too, so even import-time initialization stays out of data/.
    keys = ["MAOYU_DATA_DIR", "MAOYU_MODEL_MODE", "MAOYU_MODEL_DIR", "MAOYU_SEED_DEMO"]
    original = {key: os.environ.get(key) for key in keys}
    try:
        with tempfile.TemporaryDirectory(prefix="maoyu-deep-check-") as temporary:
            folder = Path(temporary)
            os.environ.update({
                "MAOYU_DATA_DIR": str(folder / "import-state"),
                "MAOYU_MODEL_MODE": "deep", "MAOYU_SEED_DEMO": "0",
                "MAOYU_MODEL_DIR": str(args.model_dir.resolve()),
            })
            from app.main import create_app

            app = create_app(folder / "test-state", model_mode="deep", seed=False)
            with TestClient(app) as client:
                health = client.get("/api/health").json()
                assert health["model_mode"] == "deep" and health["model_ready"], health
                assert client.get("/api/cats").json() == []
                cat = expect(client.post("/api/cats", json={
                    "name": "深度流程测试猫", "community": "虚构测试社区",
                }), 201, "create_cat")
                cat_id = cat["id"]
                photo_endpoint = f"/api/cats/{cat_id}/photos"
                photo = expect(upload(client, photo_endpoint, single), 201, "register_single_cat_photo")
                assert photo["feature_version"] == "yolo11n-densenet121-imagenet-v1"
                query = expect(upload(client, "/api/recognize", single), 200, "recognize_registered_cat")
                assert len(query["results"]) == 1
                result = query["results"][0]
                assert result["suggested_cat_id"] == cat_id and result["decision"] == "matched", result
                assert result["candidates"][0]["score"] >= 0.99, result
                assert client.get("/api/sightings").json() == [], "Recognition must not auto-save sightings"
                sighting = expect(client.post("/api/sightings", json={
                    "cat_id": cat_id, "latitude": 31.22, "longitude": 121.45,
                    "location": "虚构测试点", "source": "user",
                    "observed_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
                    "image_url": query["image_url"], "notes": "测试脚本模拟人工核实后提交",
                }), 201, "save_human_confirmed_sighting")
                assert sighting["cat_id"] == cat_id
                assert len(client.get("/api/sightings").json()) == 1

                multi = expect(upload(client, "/api/recognize", multiple), 200, "recognize_two_cats")
                assert len(multi["results"]) == 2, multi
                assert all(item["detector"] == "yolo11n-coco-cat" for item in multi["results"])
                expect(upload(client, photo_endpoint, multiple), 422, "reject_multi_cat_enrollment")
                empty = expect(upload(client, "/api/recognize", blank.getvalue()), 200, "recognize_blank_image")
                assert empty["results"] == [], empty
                expect(upload(client, "/api/recognize", b"not an image"), 422, "reject_bad_recognition_file")
                expect(upload(client, photo_endpoint, b"not an image"), 422, "reject_bad_enrollment_file")
                detail = client.get(f"/api/cats/{cat_id}").json()
                assert len(detail["photos"]) == 1 and len(detail["sightings"]) == 1, detail
            report = {
                "mode": "deep", "transport": "FastAPI TestClient HTTP requests",
                "isolated_database": True, "checks_passed": len(steps), "checks": steps,
                "same_image_similarity": result["candidates"][0]["score"],
                "multi_cat_detections": len(multi["results"]), "blank_image_detections": 0,
                "final_registered_photos": 1, "final_confirmed_sightings": 1,
                "note": "Functional integration check; this is not an independent accuracy evaluation.",
            }
        report["temporary_data_removed"] = not folder.exists()
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == "__main__":
    main()

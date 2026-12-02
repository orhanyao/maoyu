"""Run an opt-in real CPU inference check against an explicitly supplied photo."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from PIL import Image

from app.recognition import Recognizer, decode_image, match_features


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True, help="Local cat photo; no image is downloaded")
    parser.add_argument("--expect-cats", type=int, default=None, help="Optional expected detection count")
    parser.add_argument("--model-dir", type=Path, default=Path(__file__).resolve().parents[1] / "models")
    args = parser.parse_args()
    image = decode_image(args.image.read_bytes())
    model = Recognizer("deep", args.model_dir)
    start = time.perf_counter()
    detections = model.extract(image)
    cold_seconds = time.perf_counter() - start
    assert detections, "No cats detected in the supplied photo"
    if args.expect_cats is not None:
        assert len(detections) == args.expect_cats, (len(detections), args.expect_cats)
    for item in detections:
        assert len(item["features"]) == 1024
        assert np.isfinite(item["features"]).all()
        assert abs(float(np.linalg.norm(item["features"])) - 1) < 1e-5
    start = time.perf_counter()
    repeated = model.extract(image)
    warm_seconds = time.perf_counter() - start
    assert len(repeated) == len(detections)
    for first, second in zip(detections, repeated):
        assert first["bbox"] == second["bbox"]
        assert np.allclose(first["features"], second["features"], atol=1e-5)
    assert model.extract(Image.new("RGB", (640, 480), "white")) == [], "Blank image produced cat detections"
    gallery = [{"cat_id": index + 1, "features": item["features"]}
               for index, item in enumerate(detections)]
    report = {
        "mode": "deep", "feature_version": model.feature_version,
        "detected_cats": len(detections), "feature_dimensions": 1024,
        "cold_seconds": round(cold_seconds, 3), "warm_seconds": round(warm_seconds, 3),
        "blank_image_cats": 0, "repeated_inference_consistent": True,
        "detections": [{"bbox": item["bbox"], "confidence": round(item["confidence"], 6),
                        "same_image_gallery_match": match_features(item["features"], gallery)}
                       for item in detections],
        "note": "Functional smoke check only; same-image retrieval is not an independent accuracy evaluation.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

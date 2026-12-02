import io

import numpy as np
import pytest
from PIL import Image

from app.recognition import ModelUnavailableError, Recognizer, decode_image, match_features


def test_decode_rejects_corrupt_and_unsupported_images():
    with pytest.raises(ValueError):
        decode_image(b"this is not a photograph")
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buffer, format="GIF")
    with pytest.raises(ValueError):
        decode_image(buffer.getvalue())


def test_decode_rgb_and_minimum_dimensions():
    buffer = io.BytesIO()
    Image.new("RGBA", (32, 24), "orange").save(buffer, format="PNG")
    image = decode_image(buffer.getvalue())
    assert image.mode == "RGB" and image.size == (32, 24)
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, format="PNG")
    with pytest.raises(ValueError):
        decode_image(buffer.getvalue())


def test_lightweight_is_explicit_manual_crop_and_unit_vector():
    result = Recognizer().extract(Image.new("RGB", (80, 60), "orange"))
    assert len(result) == 1
    assert result[0]["bbox"] == [0, 0, 80, 60]
    assert result[0]["detector"] == "manual-crop"
    assert result[0]["confidence"] is None
    assert np.linalg.norm(result[0]["features"]) == pytest.approx(1)


def test_gallery_unknown_and_ambiguous_results():
    assert match_features([1, 0], [])["reason"] == "empty_gallery"
    assert match_features([1, 0], [{"cat_id": 1, "features": [0, 1]}])["reason"] == "below_threshold"
    ambiguous = [{"cat_id": 1, "features": [1, 0]}, {"cat_id": 2, "features": [1, .01]}]
    assert match_features([1, 0], ambiguous)["matched_cat_id"] is None
    assert match_features([1, 0], ambiguous)["reason"] == "ambiguous"


def test_multiple_photos_of_same_cat_are_merged_and_incompatible_features_skipped():
    refs = [{"cat_id": 3, "features": [1, 0]}, {"cat_id": 3, "features": [.9, .1]},
            {"cat_id": 4, "features": [0, 1]}, {"cat_id": 5, "features": [1, 0, 0]}]
    result = match_features([1, 0], refs)
    assert result["matched_cat_id"] == 3
    assert len(result["candidates"]) == 2
    assert result["candidates"][0]["score"] == pytest.approx(1)


def test_missing_deep_models_raise_actionable_error(tmp_path):
    with pytest.raises(ModelUnavailableError, match="权重缺失"):
        Recognizer("deep", tmp_path).extract(Image.new("RGB", (100, 100)))


def test_invalid_vectors_and_modes():
    with pytest.raises(ValueError):
        Recognizer("random")
    with pytest.raises(ValueError):
        match_features([float("nan"), 1], [])
    with pytest.raises(ValueError):
        match_features([0, 0], [])

"""Cat detection and gallery retrieval with explicit, reproducible model modes.

The deep pipeline uses a COCO cat *body* detector and an ImageNet feature
extractor. It is a baseline, not a trained cat-face identity classifier.
"""

from __future__ import annotations

import io
import importlib.util
import re
import threading
import warnings
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
LIGHTWEIGHT_VERSION = "lightweight-rgb-spatial-v1"
DEEP_VERSION = "yolo11n-densenet121-imagenet-v1"


class ModelUnavailableError(RuntimeError):
    """Required optional libraries or local model weights are unavailable."""


def decode_image(data: bytes) -> Image.Image:
    """Decode a bounded JPEG/PNG/WebP image and apply its EXIF orientation."""
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("图片不能为空，文件大小不能超过 10 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("仅支持 JPEG、PNG 和 WebP 图片")
                if source.width * source.height > MAX_IMAGE_PIXELS:
                    raise ValueError("图片像素不能超过 1600 万")
                if source.width < 16 or source.height < 16:
                    raise ValueError("图片宽高至少需要 16 像素")
                source.load()
                return ImageOps.exif_transpose(source).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError("图片文件损坏或格式不受支持") from exc


def _unit(vector: np.ndarray) -> np.ndarray:
    vector = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(vector).all() or norm < 1e-10:
        raise ValueError("特征向量必须为有限的非零向量")
    return vector / norm


def _lightweight_features(image: Image.Image) -> list[float]:
    # This intentionally simple offline baseline compares cropped photographs,
    # not cat identities. Spatial RGB carries coat colour and coarse markings.
    small = np.asarray(image.resize((16, 16)), dtype=np.float32) / 255.0
    spatial = (small - 0.5).reshape(-1)
    hist = np.concatenate([
        np.histogram(small[:, :, channel], bins=16, range=(0, 1))[0]
        for channel in range(3)
    ]).astype(np.float32)
    hist /= max(float(np.linalg.norm(hist)), 1e-8)
    spatial /= max(float(np.linalg.norm(spatial)), 1e-8)
    return _unit(np.concatenate([spatial, hist * 0.35])).tolist()


class Recognizer:
    def __init__(self, model_mode: str = "lightweight", model_dir: str | Path = "models"):
        if model_mode not in {"lightweight", "deep"}:
            raise ValueError("MAOYU_MODEL_MODE 必须为 lightweight 或 deep")
        self.model_mode = model_mode
        self.model_dir = Path(model_dir)
        self.feature_version = DEEP_VERSION if model_mode == "deep" else LIGHTWEIGHT_VERSION
        self._lock = threading.Lock()
        self._detector = None
        self._extractor = None

    def status(self) -> dict[str, Any]:
        weights_present = all((self.model_dir / name).is_file() for name in
                              ("yolo11n.pt", "densenet121-a639ec97.pth"))
        dependencies_present = all(importlib.util.find_spec(name) is not None
                                   for name in ("torch", "torchvision", "ultralytics"))
        return {
            "mode": self.model_mode,
            "feature_version": self.feature_version,
            "description": (
                "YOLO11 猫全身检测 + DenseNet121 预训练特征检索；需要人工确认"
                if self.model_mode == "deep"
                else "离线颜色与纹理演示；不检测猫，请上传已裁剪的单猫图片"
            ),
            "weights_present": weights_present,
            "dependencies_present": dependencies_present,
            "ready": self.model_mode == "lightweight" or (weights_present and dependencies_present),
        }

    def _load_deep(self) -> None:
        if self._detector is not None:
            return
        detector_path = self.model_dir / "yolo11n.pt"
        feature_path = self.model_dir / "densenet121-a639ec97.pth"
        if not detector_path.is_file() or not feature_path.is_file():
            raise ModelUnavailableError(
                "本地模型权重缺失。请先运行 python scripts/prepare_models.py，"
                "或设置 MAOYU_MODEL_MODE=lightweight。"
            )
        try:
            import torch
            import torch.nn.functional as functional
            from torchvision.models import DenseNet121_Weights, densenet121
            from ultralytics import YOLO
        except (ImportError, OSError, RuntimeError) as exc:
            raise ModelUnavailableError(
                "深度学习依赖不可用。请安装 requirements-ml.txt 中的依赖。"
            ) from exc

        try:
            torch.set_num_threads(min(4, torch.get_num_threads()))
            model = densenet121(weights=None)
            state = torch.load(feature_path, map_location="cpu", weights_only=True)
            # Torchvision's official older checkpoint uses dotted DenseLayer keys.
            pattern = re.compile(r"^(.*denselayer\d+\.(?:norm|relu|conv))\.((?:[12])\.(?:weight|bias|running_mean|running_var))$")
            for key in list(state):
                match = pattern.match(key)
                if match:
                    state[match.group(1) + match.group(2)] = state.pop(key)
            model.load_state_dict(state)
            self._extractor = model.eval().cpu()
            self._transform = DenseNet121_Weights.IMAGENET1K_V1.transforms()
            self._torch = torch
            self._functional = functional
            self._detector = YOLO(str(detector_path), task="detect")
        except Exception as exc:
            self._detector = None
            self._extractor = None
            raise ModelUnavailableError("模型加载失败，请重新运行模型准备脚本并检查依赖版本") from exc

    def extract(self, image: Image.Image) -> list[dict[str, Any]]:
        if not isinstance(image, Image.Image):
            raise ValueError("识别输入必须是 PIL 图片")
        if image.width < 16 or image.height < 16 or image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("图片尺寸不符合要求")
        image = ImageOps.exif_transpose(image).convert("RGB")
        if self.model_mode == "lightweight":
            return [{
                "bbox": [0, 0, image.width, image.height],
                "features": _lightweight_features(image),
                "detector": "manual-crop", "confidence": None,
                "feature_version": self.feature_version,
            }]

        with self._lock:
            self._load_deep()
            results = self._detector.predict(
                source=image, classes=[15], conf=0.25, imgsz=640,
                device="cpu", verbose=False, max_det=20,
            )
            detections = []
            for box in results[0].boxes:
                x1, y1, x2, y2 = box.xyxy[0].cpu().tolist()
                bbox = [max(0, int(x1)), max(0, int(y1)),
                        min(image.width, int(x2)), min(image.height, int(y2))]
                if bbox[2] - bbox[0] < 16 or bbox[3] - bbox[1] < 16:
                    continue
                crop = image.crop(tuple(bbox))
                tensor = self._transform(crop).unsqueeze(0)
                with self._torch.inference_mode():
                    features = self._extractor.features(tensor)
                    features = self._functional.relu(features, inplace=False)
                    features = self._functional.adaptive_avg_pool2d(features, (1, 1)).flatten(1)
                vector = _unit(features[0].cpu().numpy()).tolist()
                detections.append({
                    "bbox": bbox, "features": vector,
                    "detector": "yolo11n-coco-cat", "confidence": float(box.conf[0]),
                    "feature_version": self.feature_version,
                })
            return detections


def match_features(
    query: list[float], references: list[dict[str, Any]],
    threshold: float = 0.83, margin: float = 0.03,
) -> dict[str, Any]:
    """Retrieve best per-cat cosine score; reject weak or ambiguous matches.

    Callers must filter references to the same feature_version beforehand.
    Multiple reference photographs for one cat do not compete with each other.
    Scores are similarities, not probabilities or measured recognition accuracy.
    """
    if not -1 <= threshold <= 1 or not 0 <= margin <= 2:
        raise ValueError("匹配阈值或候选差值不合法")
    query_vector = _unit(np.asarray(query))
    best: dict[Any, float] = {}
    for reference in references:
        vector = np.asarray(reference["features"], dtype=np.float32).reshape(-1)
        if vector.shape != query_vector.shape:
            continue
        try:
            score = float(np.clip(np.dot(query_vector, _unit(vector)), -1, 1))
        except ValueError:
            continue
        cat_id = reference["cat_id"]
        best[cat_id] = max(score, best.get(cat_id, -1.0))
    candidates = sorted(
        ({"cat_id": cat_id, "score": round(score, 6)} for cat_id, score in best.items()),
        key=lambda item: (-item["score"], str(item["cat_id"])),
    )
    reason = "matched"
    if not candidates:
        reason = "empty_gallery"
    elif candidates[0]["score"] < threshold:
        reason = "below_threshold"
    elif len(candidates) > 1 and candidates[0]["score"] - candidates[1]["score"] < margin:
        reason = "ambiguous"
    return {
        "matched_cat_id": candidates[0]["cat_id"] if reason == "matched" else None,
        "reason": reason,
        "candidates": candidates[:3],
        "threshold": threshold, "margin": margin,
    }

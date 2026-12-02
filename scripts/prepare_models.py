"""Explicitly download public baseline weights; requests never auto-download them."""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

MODELS = [
    ("yolo11n.pt", "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt", None),
    ("densenet121-a639ec97.pth", "https://download.pytorch.org/models/densenet121-a639ec97.pth", "a639ec97"),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path(__file__).resolve().parents[1] / "models")
    parser.add_argument("--force", action="store_true", help="Re-download existing weights")
    args = parser.parse_args()
    args.model_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for filename, url, prefix in MODELS:
        target = args.model_dir / filename
        if args.force or not target.is_file():
            print(f"Downloading {filename} ...", flush=True)
            temporary = target.with_suffix(target.suffix + ".part")
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "Maoyu-Research-Baseline/1.0"})
                with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as output:
                    while block := response.read(1024 * 1024):
                        output.write(block)
                digest = sha256(temporary)
                if prefix and not digest.startswith(prefix):
                    raise RuntimeError(f"Checksum mismatch for {filename}")
                if temporary.stat().st_size < 1024 * 1024:
                    raise RuntimeError(f"Unexpectedly small model: {filename}")
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        digest = sha256(target)
        if prefix and not digest.startswith(prefix):
            raise RuntimeError(f"Existing {filename} checksum mismatch; rerun with --force")
        manifest.append({"file": filename, "source": url, "sha256": digest, "bytes": target.stat().st_size})
        print(f"Ready: {filename} ({target.stat().st_size:,} bytes)", flush=True)
    (args.model_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Models ready. Set MAOYU_MODEL_MODE=deep before starting the app.")


if __name__ == "__main__":
    main()

"""Face enrollment for Sentinel.

Captures N photos of the owner's face, computes an SFace embedding for each,
and saves them locally under ~/.local/share/sentinel/enroll/.

No network, no uploads. Everything stays on disk.

CLI:
  python -m sentinel.enroll            -> capture 8 photos (default)
  python -m sentinel.enroll --count 5  -> capture 5 photos
  python -m sentinel.enroll --reset    -> delete existing enrollment and start over
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from sentinel.camera import Camera, CameraError
from sentinel.config import load_config, resolve_model_path
from sentinel.detect import Detector


def enroll_dir() -> Path:
    return Path.home() / ".local" / "share" / "sentinel" / "enroll"


def embedding_path() -> Path:
    return enroll_dir() / "embedding.npy"


def sface_model_path() -> Path:
    return resolve_model_path({"detection": {"model_path": None}}).parent / "face_recognition_sface_2021dec.onnx"


def _capture_embeddings(count: int) -> int:
    cfg = load_config()
    sface_path = sface_model_path()
    if not sface_path.is_file():
        print(f"error: SFace model not found at {sface_path}", file=sys.stderr)
        return 1

    recognizer = cv2.FaceRecognizerSF_create(str(sface_path), "")
    out_dir = enroll_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"enrolling {count} photos. Look at the camera, stay centered, vary slightly.")
    print("press Ctrl+C to abort.")
    print()

    collected: list[np.ndarray] = []

    try:
        with Camera(device=cfg["camera"]["device"], fps=int(cfg["camera"]["fps"])) as cam:
            warm = cam.read()
            h, w = warm.shape[:2]
            detector = Detector(cfg, input_size=(w, h))

            last_capture = 0.0
            attempts = 0
            while len(collected) < count and attempts < count * 30:
                attempts += 1
                frame = cam.read()
                detections = detector.detect(frame)
                if not detections:
                    time.sleep(0.05)
                    continue

                # largest face in frame = most likely the owner
                best = max(detections, key=lambda d: d.w * d.h)
                x, y, bw, bh = best.x, best.y, best.w, best.h
                # SFace needs 112x112 aligned face crop
                face_box = np.array([[x, y, bw, bh]], dtype=np.float32)
                aligned = recognizer.alignCrop(frame, face_box)
                if aligned is None or aligned.size == 0:
                    continue
                embedding = recognizer.feature(aligned).flatten()

                now = time.monotonic()
                if now - last_capture >= 0.6:  # ~1.5 photos/sec max
                    collected.append(embedding)
                    last_capture = now
                    print(f"  captured {len(collected)}/{count}  (score={best.score:.2f}, box={bw}x{bh})")

    except CameraError as exc:
        print(f"camera error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\naborted.")
        return 130

    if len(collected) < count:
        print(f"error: only captured {len(collected)}/{count} photos", file=sys.stderr)
        return 1

    # average embeddings -> one stable reference vector
    matrix = np.vstack(collected)  # shape (N, 128)
    ref = matrix.mean(axis=0, keepdims=True).astype(np.float32)
    out = embedding_path()
    np.save(out, ref)

    # also save individual embeddings for debugging / future multi-sample use
    np.save(out_dir / "embedding_samples.npy", matrix)

    print()
    print(f"saved reference embedding to {out}  (shape={ref.shape}, dtype={ref.dtype})")
    print(f"saved {len(collected)} samples to {out_dir / 'embedding_samples.npy'}")
    return 0


def _reset() -> int:
    out = enroll_dir()
    if out.exists():
        for f in out.glob("*.npy"):
            f.unlink()
            print(f"deleted {f}")
    print("enrollment reset.")
    return 0


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.enroll")
    parser.add_argument("--count", type=int, default=8,
                        help="number of photos to capture (default 8)")
    parser.add_argument("--reset", action="store_true",
                        help="delete existing enrollment")
    args = parser.parse_args(argv)

    if args.reset:
        return _reset()
    if args.count < 3:
        print("error: need at least 3 photos", file=sys.stderr)
        return 2
    return _capture_embeddings(args.count)


if __name__ == "__main__":
    raise SystemExit(_main())

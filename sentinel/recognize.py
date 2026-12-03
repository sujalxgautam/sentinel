"""Face recognition for Sentinel.

Compares a live face (from camera frames) against the owner's enrolled
embedding. Returns one of three verdicts:

  Owner     — match (cosine similarity >= match_threshold)
  Stranger  — confident non-match (similarity <= stranger_threshold)
  Uncertain — in between; caller decides how to handle

Uses OpenCV SFace (cosine similarity on 128-d embeddings).

CLI:
  python -m sentinel.recognize --test 10
      Live 10-second test: prints owner/stranger/uncertain per frame.
"""

from __future__ import annotations

import argparse
import sys
import time
from enum import Enum
from pathlib import Path

import cv2
import numpy as np

from sentinel.camera import Camera, CameraError
from sentinel.config import load_config, resolve_model_path
from sentinel.detect import Detector
from sentinel.enroll import embedding_path, sface_model_path


class Verdict(Enum):
    OWNER = "owner"
    STRANGER = "stranger"
    UNCERTAIN = "uncertain"
    NO_FACE = "no_face"


def _load_embedding() -> np.ndarray:
    p = embedding_path()
    if not p.is_file():
        raise FileNotFoundError(
            f"no enrollment found at {p}. Run: python -m sentinel.enroll"
        )
    return np.load(p).astype(np.float32)


class Recognizer:
    """Compares faces to the enrolled owner embedding."""

    def __init__(self, config: dict) -> None:
        rec_cfg = config["recognition"] if "recognition" in config else {}
        # defaults match DESIGN.md; will be overridable via config in Phase 3
        self.match_threshold = float(rec_cfg.get("match_threshold", 0.60))
        self.stranger_threshold = float(rec_cfg.get("stranger_threshold", 0.45))
        self.ref = _load_embedding()
        sface_path = sface_model_path()
        if not sface_path.is_file():
            raise FileNotFoundError(f"SFace model not found at {sface_path}")
        self._recognizer = cv2.FaceRecognizerSF_create(str(sface_path), "")

    def classify(self, frame, detection) -> tuple[Verdict, float]:
        """Return (verdict, similarity) for one detected face in a frame."""
        box = np.array([[detection.x, detection.y, detection.w, detection.h]],
                       dtype=np.float32)
        aligned = self._recognizer.alignCrop(frame, box)
        if aligned is None or aligned.size == 0:
            return Verdict.UNCERTAIN, 0.0
        emb = self._recognizer.feature(aligned).reshape(1, -1).astype(np.float32)
        # SFace cosine similarity is exposed through match(); we implement it
        # ourselves for a numeric score instead of a boolean.
        a = self.ref / np.linalg.norm(self.ref)
        b = emb / np.linalg.norm(emb)
        sim = float(np.dot(a.flatten(), b.flatten()))

        if sim >= self.match_threshold:
            return Verdict.OWNER, sim
        if sim <= self.stranger_threshold:
            return Verdict.STRANGER, sim
        return Verdict.UNCERTAIN, sim

    def classify_frame(self, frame, detector: Detector) -> tuple[Verdict, float, int]:
        """Return (verdict, best_similarity, face_count)."""
        detections = detector.detect(frame)
        if not detections:
            return Verdict.NO_FACE, 0.0, 0
        best = max(detections, key=lambda d: d.w * d.h)
        verdict, sim = self.classify(frame, best)
        return verdict, sim, len(detections)


# ---------------------------------------------------------------------------
# CLI: python -m sentinel.recognize --test 10
# ---------------------------------------------------------------------------
def _test(seconds: float) -> int:
    cfg = load_config()
    try:
        with Camera(device=cfg["camera"]["device"], fps=int(cfg["camera"]["fps"])) as cam:
            warm = cam.read()
            h, w = warm.shape[:2]
            detector = Detector(cfg, input_size=(w, h))
            try:
                recognizer = Recognizer(cfg)
            except FileNotFoundError as exc:
                print(f"recognizer error: {exc}", file=sys.stderr)
                return 1

            print(f"live recognition test for {seconds:.0f}s")
            print(f"  match_threshold={recognizer.match_threshold}  stranger_threshold={recognizer.stranger_threshold}")
            print()
            deadline = time.monotonic() + seconds
            counts: dict[Verdict, int] = {v: 0 for v in Verdict}
            while time.monotonic() < deadline:
                frame = cam.read()
                verdict, sim, n = recognizer.classify_frame(frame, detector)
                counts[verdict] += 1
                print(f"  {verdict.value:10s}  sim={sim:.3f}  faces={n}")
            print()
            for v, c in counts.items():
                if c:
                    print(f"  {v.value:10s}: {c} frames")
        return 0
    except CameraError as exc:
        print(f"camera error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.recognize")
    parser.add_argument("--test", type=float, metavar="SECONDS",
                        help="live recognition test for N seconds")
    args = parser.parse_args(argv)
    if not args.test:
        parser.print_help()
        return 2
    return _test(args.test)


if __name__ == "__main__":
    raise SystemExit(_main())

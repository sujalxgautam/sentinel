"""YuNet face detection for Sentinel.

Uses OpenCV's built-in FaceDetectorYN (YuNet) with the vendored ~230KB model.

IMPORTANT (OpenCV 4.13 quirk):
  The FaceDetectorYN constructor's `input_size` sets the network's true input
  resolution. `setInputSize()` after construction does NOT rebuild the network
  the way you'd expect — it only adjusts letterboxing. So we must construct
  the detector with the ACTUAL frame dimensions, which we learn by reading
  one frame first. Constructing with (320, 320) causes mediocre scores,
  spurious multi-detections, and slower inference.

Public API:
  Detector(config, input_size)   -> loads the model at the given input size
  Detector.detect(frame)         -> list[Detection]
  Detector.has_face(frame)       -> bool

CLI:
  python -m sentinel.detect --test [--seconds 10]
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from sentinel.camera import Camera, CameraError
from sentinel.config import load_config, resolve_model_path


@dataclass(frozen=True)
class Detection:
    """One detected face in a frame, in pixel coordinates."""
    x: int
    y: int
    w: int
    h: int
    score: float


class Detector:
    """YuNet face detector wrapper. Construct once with real frame size."""

    def __init__(
        self,
        config: dict[str, Any],
        input_size: tuple[int, int] = (640, 480),
    ) -> None:
        det_cfg = config["detection"]
        model_path = resolve_model_path(config)
        if not model_path.is_file():
            raise FileNotFoundError(
                f"YuNet model not found at {model_path}. "
                "It should be vendored at sentinel/models/face_detection_yunet_2023mar.onnx"
            )

        self._input_size = (int(input_size[0]), int(input_size[1]))
        self._detector = cv2.FaceDetectorYN_create(
            model=str(model_path),
            config="",
            input_size=self._input_size,
            score_threshold=float(det_cfg["score_threshold"]),
            nms_threshold=float(det_cfg["nms_threshold"]),
            top_k=int(det_cfg["top_k"]),
        )

    @property
    def input_size(self) -> tuple[int, int]:
        return self._input_size

    def detect(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        if (w, h) != self._input_size:
            # Camera changed resolution mid-session; rebuild the network.
            # Rare, but we handle it correctly rather than silently misdetecting.
            self._input_size = (w, h)
            self._detector.setInputSize(self._input_size)

        ok, faces = self._detector.detect(frame)
        if not ok or faces is None:
            return []

        results: list[Detection] = []
        for row in faces:
            x, y, bw, bh = row[0], row[1], row[2], row[3]
            score = float(row[-1])
            if score <= 0:
                continue
            results.append(
                Detection(
                    x=int(x), y=int(y), w=int(bw), h=int(bh), score=score
                )
            )
        return results

    def has_face(self, frame: np.ndarray) -> bool:
        return bool(self.detect(frame))


# ---------------------------------------------------------------------------
# CLI: python -m sentinel.detect --test [--seconds 10]
# ---------------------------------------------------------------------------
def _test(seconds: float) -> int:
    cfg = load_config()
    try:
        with Camera(
            device=cfg["camera"]["device"],
            fps=int(cfg["camera"]["fps"]),
        ) as cam:
            # Learn the real frame size BEFORE building the detector.
            warm = cam.read()
            h, w = warm.shape[:2]
            print(f"camera frame: {w}x{h}  — building YuNet at that size")
            try:
                detector = Detector(cfg, input_size=(w, h))
            except FileNotFoundError as exc:
                print(f"detector error: {exc}", file=sys.stderr)
                return 1

            print(f"running YuNet test for {seconds:.0f}s — press Ctrl+C to stop early")
            print("(face: yes/no per processed frame)")

            deadline = time.monotonic() + seconds
            frames = 0
            faces_seen = 0
            t0 = time.monotonic()
            while time.monotonic() < deadline:
                frame = cam.read()
                detections = detector.detect(frame)
                frames += 1
                if detections:
                    faces_seen += 1
                    best = max(d.score for d in detections)
                    print(f"face: yes  count={len(detections)}  best_score={best:.2f}")
                else:
                    print("face: no")
            elapsed = time.monotonic() - t0
            fps = frames / elapsed if elapsed > 0 else 0.0
            print(f"done. frames={frames}  with_face={faces_seen}  avg_fps={fps:.1f}")
        return 0
    except CameraError as exc:
        print(f"camera error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted.")
        return 130


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.detect")
    parser.add_argument("--test", action="store_true",
                        help="run a live face-detection test against the camera")
    parser.add_argument("--seconds", type=float, default=10.0)
    args = parser.parse_args(argv)
    if not args.test:
        parser.print_help()
        return 2
    return _test(args.seconds)


if __name__ == "__main__":
    raise SystemExit(_main())
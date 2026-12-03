"""Camera access for Sentinel.

Thin wrapper around OpenCV's VideoCapture tuned for V4L2 webcams.

Guarantees:
  - The camera is ALWAYS released, even on exceptions (so the LED goes off).
  - `python -m sentinel.camera --probe` opens, grabs ONE frame, prints
    resolution/fps, releases, and exits. Safe to run any time.

MJPG note:
  On USB2 webcams, the default YUYV (uncompressed) format is often capped
  at ~7 fps. We request MJPG before opening; most cameras support it and
  deliver full 30 fps. If the camera ignores the request, the probe reports
  whatever fps we actually get — never fail, never guess.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from types import TracebackType

import cv2


@dataclass(frozen=True)
class FrameInfo:
    width: int
    height: int
    fps: float
    backend: str
    fourcc: str = ""


class CameraError(RuntimeError):
    """Raised when the camera cannot be opened or read."""


class Camera:
    """Context manager around cv2.VideoCapture that always releases."""

    def __init__(self, device: str = "/dev/video0", fps: int = 10) -> None:
        self.device = device
        self.fps = fps
        self._cap: cv2.VideoCapture | None = None

    # -- context manager ---------------------------------------------------
    def __enter__(self) -> "Camera":
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()

    # -- lifecycle ---------------------------------------------------------
    def open(self) -> None:
        if self._cap is not None:
            return
        cap = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap.release()
            raise CameraError(
                f"cannot open camera {self.device!r}. "
                "Check the device exists and is not in use: `ls -l /dev/video0`"
            )
        # Ask for MJPG (compressed) — YUYV is often capped at ~7fps on USB2.
        # Best-effort: some cameras ignore this; the probe reports what we got.
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        # Request configured fps; camera may ignore and give its native rate.
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        self._cap = cap

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    # -- info / reads ------------------------------------------------------
    def info(self) -> FrameInfo:
        self._ensure_open()
        assert self._cap is not None
        fourcc_int = int(self._cap.get(cv2.CAP_PROP_FOURCC))
        # fourcc is a packed 4-char int; decode it for human output.
        chars = "".join(chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4))
        return FrameInfo(
            width=int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            height=int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            fps=float(self._cap.get(cv2.CAP_PROP_FPS) or 0.0),
            backend=str(self._cap.getBackendName()),
            fourcc=chars,
        )

    def read(self):
        """Grab one frame. Returns the BGR ndarray. Raises CameraError on failure."""
        self._ensure_open()
        assert self._cap is not None
        ok, frame = self._cap.read()
        if not ok or frame is None:
            raise CameraError(
                f"camera {self.device!r} opened but returned no frame. "
                "Is another process using it? (`fuser -v /dev/video0`)"
            )
        return frame

    # -- internals ---------------------------------------------------------
    def _ensure_open(self) -> None:
        if self._cap is None:
            raise CameraError("camera is not open; call open() or use as context manager")


# ---------------------------------------------------------------------------
# CLI probe: python -m sentinel.camera --probe
# ---------------------------------------------------------------------------
def _probe(device: str, fps: int) -> int:
    try:
        with Camera(device=device, fps=fps) as cam:
            info = cam.info()
            frame = cam.read()
            h, w = frame.shape[:2]
            print(
                f"camera OK: {info.width}x{info.height} @ {info.fps:.0f}fps "
                f"(backend={info.backend}, fourcc={info.fourcc!r}, frame={w}x{h})"
            )
        print("camera released (LED should be off)")
        return 0
    except CameraError as exc:
        print(f"camera error: {exc}", file=sys.stderr)
        return 1


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sentinel.camera")
    parser.add_argument("--probe", action="store_true",
                        help="open the camera, grab one frame, print info, release")
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--fps", type=int, default=10)
    args = parser.parse_args(argv)
    if not args.probe:
        parser.print_help()
        return 2
    return _probe(args.device, args.fps)


if __name__ == "__main__":
    raise SystemExit(_main())

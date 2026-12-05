"""Streaming video decoder and metadata inspector built on OpenCV."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


class VideoReaderError(RuntimeError):
    """Raised when a video file cannot be opened, decoded, or inspected."""


@dataclass(frozen=True)
class VideoMetadata:
    """Immutable stream properties for an opened video file."""

    path: Path
    filename: str
    width: int
    height: int
    fps: float
    frame_count: int
    duration_seconds: float
    codec: str

    @property
    def aspect_ratio(self) -> float:
        return self.width / max(self.height, 1)


def _decode_fourcc(fourcc_int: int) -> str:
    if fourcc_int <= 0:
        return "UNKNOWN"
    chars = [chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4)]
    cleaned = "".join(c if 32 <= ord(c) < 127 else "?" for c in chars).strip()
    return cleaned or "UNKNOWN"


class VideoReader:
    """Memory-safe, frame-by-frame video decoder with seeking and fast frame-skip."""

    SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".wmv", ".flv"}

    def __init__(self, video_path: str | Path) -> None:
        self._path = Path(video_path)
        if not self._path.exists():
            raise VideoReaderError(f"Video file does not exist: {self._path}")
        if not self._path.is_file():
            raise VideoReaderError(f"Path is not a regular file: {self._path}")

        self._cap = cv2.VideoCapture(str(self._path))
        if not self._cap.isOpened():
            self._cap.release()
            raise VideoReaderError(
                f"Failed to open video file (unsupported codec or corrupted file): {self._path}"
            )

        width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(self._cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fourcc = int(self._cap.get(cv2.CAP_PROP_FOURCC) or 0)

        if width <= 0 or height <= 0:
            self._cap.release()
            raise VideoReaderError(f"Video stream has invalid dimensions ({width}x{height}): {self._path}")

        if fps <= 0.0 or fps > 240.0 or np.isnan(fps):
            fps = 30.0

        duration = (frame_count / fps) if frame_count > 0 else 0.0
        self._metadata = VideoMetadata(
            path=self._path.resolve(),
            filename=self._path.name,
            width=width,
            height=height,
            fps=fps,
            frame_count=max(frame_count, 0),
            duration_seconds=max(duration, 0.0),
            codec=_decode_fourcc(fourcc),
        )
        self._current_frame_index = 0
        self._closed = False

    @property
    def metadata(self) -> VideoMetadata:
        return self._metadata

    @property
    def current_frame_index(self) -> int:
        return self._current_frame_index

    @property
    def current_time_seconds(self) -> float:
        return self._current_frame_index / self._metadata.fps

    @property
    def is_open(self) -> bool:
        return not self._closed and self._cap.isOpened()

    def read_frame(self) -> Optional[np.ndarray]:
        """Decode and return the next BGR frame, or None at EOF."""
        if not self.is_open:
            return None
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return None
        self._current_frame_index += 1
        return frame

    def skip_frames(self, count: int) -> int:
        """Fast-forward `count` frames using grab() without full color decode."""
        if not self.is_open or count <= 0:
            return 0
        skipped = 0
        for _ in range(count):
            if not self._cap.grab():
                break
            skipped += 1
            self._current_frame_index += 1
        return skipped

    def seek_frame(self, frame_index: int) -> int:
        """Seek to a clamped 0-based frame index and return the resulting index."""
        if not self.is_open:
            return self._current_frame_index
        max_idx = max(self._metadata.frame_count - 1, 0)
        target = max(0, min(int(frame_index), max_idx)) if max_idx > 0 else max(0, int(frame_index))
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        actual = int(self._cap.get(cv2.CAP_PROP_POS_FRAMES) or target)
        self._current_frame_index = max(0, actual)
        return self._current_frame_index

    def seek_seconds(self, seconds: float) -> int:
        """Seek to an absolute timestamp in seconds."""
        target_frame = int(round(seconds * self._metadata.fps))
        return self.seek_frame(target_frame)

    def seek_relative_seconds(self, delta_seconds: float) -> int:
        """Seek forward or backward relative to the current playback position."""
        target_time = max(0.0, self.current_time_seconds + delta_seconds)
        if self._metadata.duration_seconds > 0:
            target_time = min(target_time, self._metadata.duration_seconds)
        return self.seek_seconds(target_time)

    def close(self) -> None:
        if not self._closed:
            self._cap.release()
            self._closed = True

    def __enter__(self) -> "VideoReader":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

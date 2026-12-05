"""Shared pytest fixtures generating realistic synthetic test videos for all scene profiles."""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

# Ensure project root is importable regardless of pytest invocation directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def write_synthetic_video(path: Path, frames: list[np.ndarray], fps: float = 24.0) -> Path:
    h, w = frames[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (w, h))
    assert writer.isOpened(), f"Failed to initialize VideoWriter for {path}"
    for frame in frames:
        writer.write(frame)
    writer.release()
    return path


def make_face_frame(w: int = 320, h: int = 240, shift_x: int = 0) -> np.ndarray:
    """Synthetic human portrait silhouette with distinct face, eyes, nose, mouth, and hair."""
    img = np.full((h, w, 3), (38, 34, 30), dtype=np.uint8)
    cx = w // 2 + shift_x
    cy = h // 2
    # Shoulders
    cv2.ellipse(img, (cx, h - 10), (95, 55), 0, 180, 360, (70, 95, 130), -1)
    # Head / face (warm skin tone in BGR)
    cv2.ellipse(img, (cx, cy), (52, 68), 0, 0, 360, (120, 165, 215), -1)
    # Hair cap
    cv2.ellipse(img, (cx, cy - 42), (54, 32), 0, 180, 360, (22, 24, 28), -1)
    # Eyes (dark pupils + sclera)
    cv2.circle(img, (cx - 20, cy - 12), 7, (240, 240, 240), -1)
    cv2.circle(img, (cx + 20, cy - 12), 7, (240, 240, 240), -1)
    cv2.circle(img, (cx - 20, cy - 12), 3, (15, 15, 15), -1)
    cv2.circle(img, (cx + 20, cy - 12), 3, (15, 15, 15), -1)
    # Mouth
    cv2.ellipse(img, (cx, cy + 26), (18, 8), 0, 0, 180, (55, 50, 150), 3)
    return img


def make_landscape_frame(w: int = 320, h: int = 180) -> np.ndarray:
    """Synthetic landscape with sky gradient, sun, mountains, and green valley."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    # Sky gradient (BGR)
    for y in range(h // 2):
        t = y / max(h // 2 - 1, 1)
        img[y, :] = (int(220 - 60 * t), int(150 + 50 * t), int(60 + 140 * t))
    # Sun
    cv2.circle(img, (w - 60, 42), 20, (120, 230, 255), -1)
    # Mountains
    pts = np.array([[0, h // 2 + 20], [85, 55], [165, h // 2 + 10], [245, 45], [w, h // 2 + 15], [w, h], [0, h]])
    cv2.fillPoly(img, [pts], (65, 78, 52))
    # Foreground meadow
    img[int(h * 0.72) :, :] = (40, 125, 45)
    return img


def make_dark_scene_frame(w: int = 320, h: int = 180) -> np.ndarray:
    """Underexposed night scene with subtle structure in shadows (luma 10..42)."""
    img = np.full((h, w, 3), (12, 14, 18), dtype=np.uint8)
    cv2.rectangle(img, (40, 35), (150, 145), (28, 32, 40), -1)
    cv2.circle(img, (235, 90), 36, (38, 42, 46), -1)
    return img


def make_fast_motion_frames(count: int = 18, w: int = 320, h: int = 180) -> list[np.ndarray]:
    """High-speed sweeping object across a dark background."""
    frames = []
    for i in range(count):
        img = np.full((h, w, 3), (18, 22, 28), dtype=np.uint8)
        x = int((i / max(count - 1, 1)) * (w - 60))
        cv2.rectangle(img, (x, 30), (x + 50, h - 30), (60, 220, 255), -1)
        cv2.circle(img, (w - x - 25, h // 2), 22, (230, 90, 240), -1)
        frames.append(img)
    return frames


def make_high_detail_frame(w: int = 320, h: int = 180) -> np.ndarray:
    """High-frequency geometric texture & fine grid."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(0, h, 8):
        cv2.line(img, (0, y), (w, y), (180, 200, 220), 1)
    for x in range(0, w, 8):
        cv2.line(img, (x, 0), (x, h), (120, 190, 255), 1)
    cv2.circle(img, (w // 2, h // 2), 55, (255, 255, 255), 2)
    cv2.circle(img, (w // 2, h // 2), 30, (80, 240, 160), 2)
    return img


@pytest.fixture
def sample_video_path(tmp_path: Path) -> Path:
    frames = [make_face_frame(shift_x=(i - 12) * 2) for i in range(24)]
    return write_synthetic_video(tmp_path / "sample_face.mp4", frames, fps=24.0)

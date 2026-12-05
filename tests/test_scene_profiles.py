"""End-to-end visual fidelity tests across diverse video scene profiles."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from config import AppConfig, ColorMode, PaletteName
from engine.character_mapper import CharacterMapper
from engine.color_engine import ColorEngine
from engine.frame_processor import FrameProcessor
from tests.conftest import (
    make_dark_scene_frame,
    make_face_frame,
    make_fast_motion_frames,
    make_high_detail_frame,
    make_landscape_frame,
    write_synthetic_video,
)


def _render_stats(bgr_frame: np.ndarray, palette: str = PaletteName.STANDARD.value) -> tuple[np.ndarray, np.ndarray]:
    proc = FrameProcessor()
    mapper = CharacterMapper(palette_name=palette)
    res = proc.process(bgr_frame, cols=80, rows=32, compute_edges=True)
    grid = mapper.map_frame(res.luma, res.edge_mag, res.edge_angle)
    return grid, res.luma


def test_human_face_preserves_subject_contrast() -> None:
    face = make_face_frame()
    grid, luma = _render_stats(face)
    # Center (face) must have distinctly higher brightness & denser characters than outer background
    center_luma = float(np.mean(luma[10:22, 30:50]))
    bg_luma = float(np.mean(luma[:, :12]))
    assert center_luma > bg_luma + 35.0
    assert len(set(grid.flatten().tolist())) >= 8


def test_landscape_preserves_sky_to_ground_gradient() -> None:
    landscape = make_landscape_frame()
    grid, luma = _render_stats(landscape, palette=PaletteName.DETAILED.value)
    sky_luma = float(np.mean(luma[:8, :]))
    meadow_luma = float(np.mean(luma[24:, :]))
    assert sky_luma > meadow_luma + 20.0
    assert len(set(grid.flatten().tolist())) >= 10


def test_fast_movement_tracks_position_across_frames(tmp_path: Path) -> None:
    frames = make_fast_motion_frames(count=12)
    vid = write_synthetic_video(tmp_path / "fast_motion.mp4", frames, fps=30.0)
    proc = FrameProcessor()
    mapper = CharacterMapper()

    x_centroids: list[float] = []
    for f in (frames[0], frames[-1]):
        res = proc.process(f, cols=80, rows=30)
        _ = mapper.map_frame(res.luma)
        # Compute brightness centroid of top half (moving cyan bar)
        top = res.luma[:10, :].astype(np.float32)
        xs = np.arange(top.shape[1], dtype=np.float32)
        cx = float(np.sum(top * xs[None, :]) / max(float(np.sum(top)), 1.0))
        x_centroids.append(cx)

    # Bar sweeps from left to right across the frame
    assert x_centroids[1] - x_centroids[0] > 20.0
    assert vid.is_file()


def test_dark_scene_remains_legible() -> None:
    dark = make_dark_scene_frame()
    proc = FrameProcessor()
    mapper = CharacterMapper()
    for _ in range(6):
        res = proc.process(dark, cols=80, rows=30)
    grid = mapper.map_frame(res.luma)
    # Must contain visible non-space characters representing the dark-scene objects
    non_space = int(np.sum(grid != " "))
    assert non_space > 300


def test_high_detail_footage_retains_fine_structure() -> None:
    detail = make_high_detail_frame()
    grid, luma = _render_stats(detail, palette=PaletteName.DETAILED.value)
    # High spatial gradient variance confirms fine grid/circles were not blurred away
    dx = np.abs(np.diff(luma.astype(np.int32), axis=1))
    assert float(np.mean(dx)) > 12.0
    assert len(set(grid.flatten().tolist())) >= 8


def test_config_json_roundtrip(tmp_path: Path) -> None:
    cfg = AppConfig()
    cfg.renderer.color_mode = ColorMode.MONO_AMBER
    cfg.renderer.palette = PaletteName.MATH.value
    out_json = tmp_path / "custom_config.json"
    cfg.to_json(out_json)

    loaded = AppConfig.from_json(out_json)
    assert loaded.renderer.color_mode == ColorMode.MONO_AMBER
    assert loaded.renderer.palette == PaletteName.MATH.value

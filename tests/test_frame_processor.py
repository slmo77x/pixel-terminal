"""Tests for FrameProcessor and aspect ratio geometry correction."""

from __future__ import annotations

import numpy as np
import pytest

from config import ImageProcessingConfig
from engine.frame_processor import FrameProcessor, compute_viewport_geometry
from tests.conftest import make_dark_scene_frame, make_face_frame


def test_aspect_ratio_correction_landscape() -> None:
    geom = compute_viewport_geometry(
        source_width=1920,
        source_height=1080,
        max_cols=160,
        max_rows=50,
        char_aspect_ratio=0.48,
    )
    target_aspect = 1920 / 1080
    assert geom.cols <= 160
    assert geom.rows <= 50
    assert geom.rendered_aspect_ratio == pytest.approx(target_aspect, rel=0.06)


def test_aspect_ratio_correction_portrait() -> None:
    geom = compute_viewport_geometry(
        source_width=720,
        source_height=1280,
        max_cols=160,
        max_rows=60,
        char_aspect_ratio=0.48,
    )
    target_aspect = 720 / 1280
    assert geom.cols <= 160
    assert geom.rows <= 60
    assert geom.rendered_aspect_ratio == pytest.approx(target_aspect, rel=0.06)


def test_frame_processor_output_shapes_and_edges() -> None:
    proc = FrameProcessor(ImageProcessingConfig(denoise_strength=0.2))
    frame = make_face_frame()
    res = proc.process(frame, cols=80, rows=30, compute_edges=True)
    assert res.rgb.shape == (30, 80, 3)
    assert res.rgb.dtype == np.uint8
    assert res.luma.shape == (30, 80)
    assert res.luma.dtype == np.uint8
    assert res.edge_mag is not None and res.edge_mag.shape == (30, 80)
    assert res.edge_angle is not None and res.edge_angle.shape == (30, 80)
    assert float(np.max(res.edge_mag)) > 0.2


def test_adaptive_brightness_lifts_dark_scene() -> None:
    dark = make_dark_scene_frame()
    proc_adaptive = FrameProcessor(ImageProcessingConfig(enable_adaptive_brightness=True, enable_clahe=True))
    proc_plain = FrameProcessor(
        ImageProcessingConfig(
            enable_adaptive_brightness=False,
            enable_clahe=False,
            contrast=1.0,
            sharpen_strength=0.0,
            edge_boost=0.0,
        )
    )
    # Run several frames so EMA gamma settles
    for _ in range(8):
        out_adapt = proc_adaptive.process(dark, cols=80, rows=30)
    out_plain = proc_plain.process(dark, cols=80, rows=30)

    assert out_adapt.applied_gamma > 1.05
    assert float(np.mean(out_adapt.luma)) > float(np.mean(out_plain.luma)) + 10.0

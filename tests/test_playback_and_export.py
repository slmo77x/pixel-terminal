"""Tests for PlaybackController timing/controls and MODE B VideoExporter."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest

from config import AppConfig, ColorMode
from engine.color_engine import TerminalCapabilities
from engine.input_handler import InputEvent, InputHandler
from engine.playback_controller import PlaybackController
from engine.terminal_renderer import TerminalRenderer
from engine.video_exporter import VideoExporter
from engine.video_reader import VideoReader


class _ScriptedInputHandler(InputHandler):
    """Deterministic fake input handler for automated keyboard control tests."""

    def __init__(self, script: dict[int, list[InputEvent]]) -> None:
        super().__init__(enabled=False)
        self._script = script
        self._tick = 0

    def start(self) -> None:
        self._active = True

    def stop(self) -> None:
        self._active = False

    def poll_events(self) -> list[InputEvent]:
        self._tick += 1
        return list(self._script.get(self._tick, []))


def test_playback_controls_and_state_updates(sample_video_path: Path) -> None:
    cfg = AppConfig()
    cfg.playback.target_fps = 30.0
    cfg.renderer.width = 60
    cfg.renderer.height = 22

    caps = TerminalCapabilities(True, True, True, True, True, True, "TestTerm", ColorMode.TRUECOLOR)
    buf = io.StringIO()
    renderer = TerminalRenderer(config=cfg.renderer, capabilities=caps, stream=buf)
    fake_input = _ScriptedInputHandler(
        {
            2: [InputEvent.CYCLE_COLOR, InputEvent.CYCLE_PALETTE, InputEvent.RES_UP],
            4: [InputEvent.TOGGLE_FPS],
            8: [InputEvent.QUIT],
        }
    )

    with VideoReader(sample_video_path) as reader:
        controller = PlaybackController(
            reader=reader,
            config=cfg,
            capabilities=caps,
            renderer=renderer,
            input_handler=fake_input,
        )
        stats = controller.run(max_frames=12)

    assert stats.frames_rendered >= 2
    assert controller.color_engine.color_mode != ColorMode.TRUECOLOR
    assert controller.mapper.palette_name != "standard"
    assert buf.getvalue().count("PIXEL//TERMINAL") >= 2


def test_playback_fps_pacing_accuracy(sample_video_path: Path) -> None:
    cfg = AppConfig()
    cfg.playback.target_fps = 24.0
    cfg.renderer.width = 50
    cfg.renderer.height = 18

    caps = TerminalCapabilities(True, True, True, True, True, True, "TestTerm", ColorMode.TRUECOLOR)
    buf = io.StringIO()
    renderer = TerminalRenderer(config=cfg.renderer, capabilities=caps, stream=buf)
    noop_input = InputHandler(enabled=False)

    with VideoReader(sample_video_path) as reader:
        controller = PlaybackController(
            reader=reader,
            config=cfg,
            capabilities=caps,
            renderer=renderer,
            input_handler=noop_input,
        )
        stats = controller.run(max_frames=8)

    assert stats.frames_rendered == 8
    # 8 frames at 24 FPS should pace near ~0.28-0.45s (not unthrottled 0.02s!)
    assert 0.20 <= stats.elapsed_seconds <= 0.80


def test_video_exporter_produces_valid_ascii_mp4(sample_video_path: Path, tmp_path: Path) -> None:
    cfg = AppConfig()
    cfg.export.cols = 64
    cfg.export.font_size = 12
    cfg.export.include_hud = True
    cfg.export.include_audio = False
    cfg.export.max_duration_seconds = 0.5  # 12 frames at 24fps

    out_mp4 = tmp_path / "exported_ascii.mp4"
    exporter = VideoExporter(cfg)
    result = exporter.export(sample_video_path, output_path=out_mp4)

    assert result.output_path.is_file()
    assert result.output_path.stat().st_size > 2000
    assert result.frames_exported >= 10
    assert result.width % 2 == 0 and result.height % 2 == 0
    assert result.fps == pytest.approx(24.0, abs=1.0)

    # Verify exported video opens cleanly and contains non-blank rendered character frames
    with VideoReader(result.output_path) as exported_reader:
        f0 = exported_reader.read_frame()
        assert f0 is not None
        assert f0.shape[1] == result.width
        assert f0.shape[0] == result.height
        # Frame should have rich variance (bright characters on dark background)
        assert float(np.std(f0)) > 15.0

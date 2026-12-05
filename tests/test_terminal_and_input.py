"""Tests for keyboard control parsing, HUD composition, and terminal viewport budget."""

from __future__ import annotations

import io

from config import ColorMode, RendererConfig
from engine.color_engine import TerminalCapabilities
from engine.input_handler import InputEvent, parse_key_sequence
from engine.terminal_renderer import HudState, TerminalRenderer, format_timestamp


def test_keyboard_controls_windows_and_posix() -> None:
    assert parse_key_sequence(" ") == InputEvent.PAUSE_TOGGLE
    assert parse_key_sequence("q") == InputEvent.QUIT
    assert parse_key_sequence("Q") == InputEvent.QUIT
    assert parse_key_sequence("+") == InputEvent.RES_UP
    assert parse_key_sequence("=") == InputEvent.RES_UP
    assert parse_key_sequence("-") == InputEvent.RES_DOWN
    assert parse_key_sequence("c") == InputEvent.CYCLE_COLOR
    assert parse_key_sequence("m") == InputEvent.CYCLE_PALETTE
    assert parse_key_sequence("f") == InputEvent.TOGGLE_FPS
    assert parse_key_sequence("e") == InputEvent.TOGGLE_EDGES

    # Windows msvcrt arrow codes
    assert parse_key_sequence("\xe0K") == InputEvent.REWIND
    assert parse_key_sequence("\x00K") == InputEvent.REWIND
    assert parse_key_sequence("\xe0M") == InputEvent.FAST_FORWARD
    assert parse_key_sequence("\x00M") == InputEvent.FAST_FORWARD

    # POSIX ANSI arrow codes
    assert parse_key_sequence("\x1b[D") == InputEvent.REWIND
    assert parse_key_sequence("\x1b[C") == InputEvent.FAST_FORWARD


def test_terminal_renderer_hud_and_viewport_majority() -> None:
    caps = TerminalCapabilities(True, True, True, True, True, True, "Windows Terminal", ColorMode.TRUECOLOR)
    buf = io.StringIO()
    renderer = TerminalRenderer(config=RendererConfig(), capabilities=caps, stream=buf)

    # Viewport must occupy the clear majority (>80%) of a 140x45 terminal
    v_cols, v_rows = renderer.get_viewport_budget(140, 45)
    assert v_cols >= 130
    assert v_rows >= 38

    hud = HudState(
        version="1.0",
        source_name="sample_video.mp4",
        render_mode="TRUECOLOR 24-BIT",
        palette_name="standard",
        frame_index=482,
        total_frames=4620,
        fps=30.0,
        target_fps=30.0,
        cols=120,
        rows=38,
        current_time=16.0,
        duration=154.0,
        status="RENDERING",
    )
    frame_str = renderer.compose_frame(["@#" * 40] * 10, hud, term_cols=140, term_rows=45)
    assert "PIXEL//TERMINAL v1.0" in frame_str
    assert "sample_video.mp4" in frame_str
    assert "00:16 / 02:34" in frame_str
    assert "\x1b[?2026h" in frame_str  # Synchronized Output Mode start
    assert "\x1b[H" in frame_str       # Cursor home overwrite (no screen-clearing flicker)


def test_format_timestamp() -> None:
    assert format_timestamp(0) == "00:00"
    assert format_timestamp(16.2) == "00:16"
    assert format_timestamp(154.0) == "02:34"
    assert format_timestamp(3665.0) == "01:01:05"

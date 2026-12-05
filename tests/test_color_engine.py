"""Tests for ColorEngine: RGB-to-ANSI conversion, RLE compression, monochrome modes, and capability detection."""

from __future__ import annotations

import numpy as np

from config import ColorMode
from engine.color_engine import (
    ColorEngine,
    TerminalCapabilities,
    detect_terminal_capabilities,
    rgb_to_ansi16_code,
    rgb_to_ansi256,
)


def test_rgb_to_ansi256_extremes() -> None:
    assert rgb_to_ansi256(0, 0, 0) == 16
    assert rgb_to_ansi256(255, 255, 255) == 231
    red_code = rgb_to_ansi256(255, 0, 0)
    assert red_code == 196  # Pure red in xterm 6x6x6 cube


def test_rgb_to_ansi16_primary_colors() -> None:
    assert rgb_to_ansi16_code(230, 30, 30) in (31, 91)
    assert rgb_to_ansi16_code(20, 210, 20) in (32, 92)
    assert rgb_to_ansi16_code(240, 240, 240) in (37, 97)


def test_truecolor_rle_compression_reduces_escape_codes() -> None:
    caps = TerminalCapabilities(True, True, True, True, True, True, "Windows Terminal", ColorMode.TRUECOLOR)
    engine = ColorEngine(color_mode=ColorMode.TRUECOLOR, quantization=8, capabilities=caps)
    # 20 identical colored characters in a row should emit ONLY ONE ANSI color escape code!
    chars = np.array([list("@" * 20)], dtype="<U1")
    rgb = np.full((1, 20, 3), (120, 180, 240), dtype=np.uint8)
    luma = np.full((1, 20), 170, dtype=np.uint8)

    rows = engine.encode_rows_ansi(chars, rgb, luma)
    assert len(rows) == 1
    assert rows[0].count("\x1b[38;2;") == 1
    assert "@@@@@@@@@@@@@@@@@@@@" in rows[0]


def test_monochrome_modes_tint_properly() -> None:
    rgb = np.full((2, 2, 3), (200, 150, 100), dtype=np.uint8)
    luma = np.full((2, 2), 200, dtype=np.uint8)

    green = ColorEngine(color_mode=ColorMode.MONO_GREEN, quantization=1).compute_display_rgb(rgb, luma)
    assert int(green[0, 0, 1]) > int(green[0, 0, 0]) * 3  # Green dominates

    amber = ColorEngine(color_mode=ColorMode.MONO_AMBER, quantization=1).compute_display_rgb(rgb, luma)
    assert int(amber[0, 0, 0]) > int(amber[0, 0, 1]) > int(amber[0, 0, 2])


def test_terminal_capability_detection_profiles() -> None:
    wt = detect_terminal_capabilities(env={"WT_SESSION": "abc-123"}, platform="win32")
    assert wt.is_windows_terminal is True
    assert wt.supports_truecolor is True
    assert wt.recommended_color_mode == ColorMode.TRUECOLOR

    dumb = detect_terminal_capabilities(env={"TERM": "dumb"}, platform="linux")
    assert dumb.supports_ansi is False
    assert dumb.recommended_color_mode == ColorMode.MONO_WHITE

    xterm256 = detect_terminal_capabilities(env={"TERM": "xterm-256color"}, platform="linux")
    assert xterm256.supports_256color is True
    assert xterm256.supports_truecolor is False
    assert xterm256.recommended_color_mode == ColorMode.ANSI256

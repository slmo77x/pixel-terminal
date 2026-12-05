"""Tests for CharacterMapper palettes, luminance monotonicity, and directional edges."""

from __future__ import annotations

import numpy as np

from config import BUILT_IN_PALETTES, PaletteName
from engine.character_mapper import CharacterMapper


def test_luminance_gradient_monotonicity() -> None:
    mapper = CharacterMapper(palette_name=PaletteName.STANDARD.value)
    ramp = np.linspace(0, 255, 256, dtype=np.uint8).reshape(1, 256)
    indices = mapper.map_indices(ramp)[0]
    assert indices[0] == 0
    assert indices[-1] == len(mapper.palette_chars) - 1
    assert np.all(np.diff(indices) >= 0)


def test_all_builtin_palettes_and_cycling() -> None:
    mapper = CharacterMapper(palette_name=PaletteName.STANDARD.value)
    seen = [mapper.palette_name]
    for _ in range(len(BUILT_IN_PALETTES) - 1):
        seen.append(mapper.cycle_palette())
    assert set(seen) == set(BUILT_IN_PALETTES.keys())


def test_ascii_only_fallback_strips_unicode() -> None:
    mapper = CharacterMapper(palette_name=PaletteName.MATH.value, ascii_only=True)
    assert all(ord(c) < 128 for c in mapper.palette_chars)
    assert len(mapper.palette_chars) >= 2


def test_edge_aware_glyph_overlay() -> None:
    mapper = CharacterMapper(palette_name=PaletteName.STANDARD.value, edge_aware=True, edge_threshold=0.4)
    luma = np.full((4, 4), 160, dtype=np.uint8)
    edge_mag = np.zeros((4, 4), dtype=np.float32)
    edge_angle = np.zeros((4, 4), dtype=np.float32)

    edge_mag[0, 0] = 0.9
    edge_angle[0, 0] = 0.0     # Horizontal gradient -> vertical edge '|'
    edge_mag[0, 1] = 0.9
    edge_angle[0, 1] = 90.0    # Vertical gradient -> horizontal edge '-'
    edge_mag[0, 2] = 0.9
    edge_angle[0, 2] = 45.0    # Diagonal '\'
    edge_mag[0, 3] = 0.9
    edge_angle[0, 3] = 135.0   # Diagonal '/'

    grid = mapper.map_frame(luma, edge_mag=edge_mag, edge_angle=edge_angle)
    assert grid[0, 0] == "|"
    assert grid[0, 1] == "-"
    assert grid[0, 2] == "\\"
    assert grid[0, 3] == "/"

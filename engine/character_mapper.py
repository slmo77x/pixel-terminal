"""Vectorized luminance- and edge-aware character density mapping engine."""

from __future__ import annotations

from typing import Optional

import numpy as np

from config import BUILT_IN_PALETTES, PaletteName


class CharacterMapper:
    """Maps 2D luminance arrays (and optional edge maps) into crisp ASCII/Unicode grids."""

    def __init__(
        self,
        palette_name: str = PaletteName.STANDARD.value,
        custom_palette: Optional[str] = None,
        invert: bool = False,
        edge_aware: bool = False,
        edge_threshold: float = 0.42,
        ascii_only: bool = False,
    ) -> None:
        self._palette_name = palette_name
        self._custom_palette = custom_palette
        self._invert = invert
        self._edge_aware = edge_aware
        self._edge_threshold = edge_threshold
        self._ascii_only = ascii_only

        self._palette_chars: str = ""
        self._lut_chars: np.ndarray = np.empty(256, dtype="<U1")
        self._lut_indices: np.ndarray = np.empty(256, dtype=np.int32)
        self._rebuild_lut()

    @property
    def palette_name(self) -> str:
        return "custom" if self._custom_palette else self._palette_name

    @property
    def palette_chars(self) -> str:
        return self._palette_chars

    @property
    def edge_aware(self) -> bool:
        return self._edge_aware

    @edge_aware.setter
    def edge_aware(self, value: bool) -> None:
        self._edge_aware = bool(value)

    def set_palette(self, palette_name: str, custom_palette: Optional[str] = None) -> None:
        self._palette_name = palette_name
        self._custom_palette = custom_palette
        self._rebuild_lut()

    def cycle_palette(self) -> str:
        """Advance to the next built-in palette and return its name."""
        self._custom_palette = None
        try:
            current = PaletteName(self._palette_name)
        except ValueError:
            current = PaletteName.STANDARD
        nxt = current.next_palette()
        self._palette_name = nxt.value
        self._rebuild_lut()
        return self._palette_name

    def _rebuild_lut(self) -> None:
        if self._custom_palette and len(self._custom_palette) >= 2:
            chars = self._custom_palette
        else:
            chars = BUILT_IN_PALETTES.get(
                self._palette_name,
                BUILT_IN_PALETTES[PaletteName.STANDARD.value],
            )

        if self._ascii_only:
            # Strip non-ASCII glyphs on legacy codepage terminals
            ascii_chars = "".join(c for c in chars if ord(c) < 128)
            chars = ascii_chars if len(ascii_chars) >= 2 else BUILT_IN_PALETTES[PaletteName.STANDARD.value]

        if self._invert:
            chars = chars[::-1]

        self._palette_chars = chars
        n = len(chars)
        # Mild contrast-aware S-curve remapping on the 256-entry LUT so midtones carry rich detail
        x = np.linspace(0.0, 1.0, 256, dtype=np.float32)
        # Blend 85% linear + 15% smoothstep for balanced tonal separation
        smooth = x * x * (3.0 - 2.0 * x)
        blended = 0.85 * x + 0.15 * smooth
        indices = np.clip(np.round(blended * (n - 1)), 0, n - 1).astype(np.int32)

        self._lut_indices = indices
        char_arr = np.array(list(chars), dtype="<U1")
        self._lut_chars = char_arr[indices]

    def map_indices(self, luma: np.ndarray) -> np.ndarray:
        """Return palette index array matching shape of `luma` (uint8)."""
        return self._lut_indices[luma]

    def map_frame(
        self,
        luma: np.ndarray,
        edge_mag: Optional[np.ndarray] = None,
        edge_angle: Optional[np.ndarray] = None,
    ) -> np.ndarray:
        """Map a 2D uint8 luminance array to a 2D `<U1` character grid."""
        if luma.ndim != 2:
            raise ValueError(f"Expected 2D luma array, got shape {luma.shape}")

        chars = self._lut_chars[luma].copy() if (self._edge_aware and edge_mag is not None) else self._lut_chars[luma]

        if self._edge_aware and edge_mag is not None and edge_angle is not None:
            strong = (edge_mag >= self._edge_threshold) & (luma >= 28)
            if np.any(strong):
                # Gradient angle is perpendicular to the edge tangent
                # Wrap angle into [0, 180)
                ang = np.mod(edge_angle + 180.0, 180.0)
                # Edge tangent is vertical when gradient is horizontal (0 or 180 deg)
                vert = strong & ((ang < 22.5) | (ang >= 157.5))
                diag_slash = strong & (ang >= 22.5) & (ang < 67.5)
                horiz = strong & (ang >= 67.5) & (ang < 112.5)
                diag_bslash = strong & (ang >= 112.5) & (ang < 157.5)

                chars[vert] = "|"
                chars[horiz] = "-"
                chars[diag_slash] = "\\"
                chars[diag_bslash] = "/"

        return chars

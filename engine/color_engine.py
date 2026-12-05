"""24-bit TrueColor, 256-color, 16-color, and CRT monochrome ANSI color engine."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Optional

import numpy as np

from config import ColorMode


@dataclass(frozen=True)
class TerminalCapabilities:
    """Detected capabilities of the active terminal environment."""

    supports_truecolor: bool
    supports_256color: bool
    supports_ansi: bool
    supports_utf8: bool
    supports_sync_output: bool
    is_windows_terminal: bool
    terminal_name: str
    recommended_color_mode: ColorMode


def enable_windows_vt_mode() -> bool:
    """Enable Virtual Terminal Processing on Windows 10/11 CMD & PowerShell."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        STD_OUTPUT_HANDLE = -11
        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        handle = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
        if handle in (0, -1):
            return False
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING))
    except Exception:
        return False


def detect_terminal_capabilities(env: Optional[dict[str, str]] = None, platform: Optional[str] = None) -> TerminalCapabilities:
    """Detect terminal color depth, ANSI support, and UTF-8 support with safe fallbacks."""
    environ = env if env is not None else dict(os.environ)
    plat = platform if platform is not None else sys.platform

    colorterm = environ.get("COLORTERM", "").lower()
    term = environ.get("TERM", "").lower()
    term_program = environ.get("TERM_PROGRAM", "")
    wt_session = bool(environ.get("WT_SESSION"))
    conemu = environ.get("ConEmuANSI", "").upper() == "ON"
    ansicon = bool(environ.get("ANSICON"))

    encoding = (getattr(sys.stdout, "encoding", None) or "utf-8").lower()
    supports_utf8 = "utf" in encoding or wt_session or plat != "win32"

    if plat == "win32":
        vt_ok = enable_windows_vt_mode() if env is None else (wt_session or conemu or ansicon or "xterm" in term)
        is_modern_win = wt_session or conemu or colorterm in ("truecolor", "24bit") or term_program in ("vscode", "WezTerm")
        supports_truecolor = is_modern_win or vt_ok
        supports_256color = supports_truecolor or vt_ok
        supports_ansi = vt_ok or is_modern_win or ansicon
        supports_sync = wt_session or term_program in ("WezTerm", "vscode")
        terminal_name = "Windows Terminal" if wt_session else (term_program or "Windows Console (CMD/PowerShell)")
    else:
        supports_truecolor = (
            colorterm in ("truecolor", "24bit")
            or "truecolor" in term
            or "24bit" in term
            or "kitty" in term
            or term_program in ("iTerm.app", "WezTerm", "vscode", "Apple_Terminal", "Hyper")
        )
        supports_256color = supports_truecolor or "256color" in term or "xterm" in term or "screen" in term or "tmux" in term
        supports_ansi = term != "dumb"
        supports_sync = "kitty" in term or term_program in ("iTerm.app", "WezTerm", "vscode")
        terminal_name = term_program or term or "POSIX Terminal"

    if not supports_ansi:
        recommended = ColorMode.MONO_WHITE
    elif supports_truecolor:
        recommended = ColorMode.TRUECOLOR
    elif supports_256color:
        recommended = ColorMode.ANSI256
    else:
        recommended = ColorMode.ANSI16

    return TerminalCapabilities(
        supports_truecolor=supports_truecolor,
        supports_256color=supports_256color,
        supports_ansi=supports_ansi,
        supports_utf8=supports_utf8,
        supports_sync_output=supports_sync,
        is_windows_terminal=wt_session,
        terminal_name=terminal_name,
        recommended_color_mode=recommended,
    )


# Precomputed xterm-256 6x6x6 color cube levels
_CUBE_LEVELS = np.array([0, 95, 135, 175, 215, 255], dtype=np.int32)

# Monochrome phosphor tint vectors (R, G, B multipliers)
_MONO_TINTS: dict[ColorMode, tuple[float, float, float]] = {
    ColorMode.MONO_GREEN: (0.14, 1.00, 0.36),  # Classic P31 phosphor green
    ColorMode.MONO_AMBER: (1.00, 0.72, 0.14),  # Classic P3 warm amber
    ColorMode.MONO_WHITE: (0.94, 0.96, 1.00),  # Crisp studio neutral white
}

# Standard 16-color ANSI foreground SGR codes (dark & bright)
_ANSI16_PALETTE = np.array(
    [
        [12, 12, 12],       # 30 black
        [197, 15, 31],      # 31 red
        [19, 161, 14],      # 32 green
        [193, 156, 0],      # 33 yellow
        [0, 55, 218],       # 34 blue
        [136, 23, 152],     # 35 magenta
        [58, 150, 221],     # 36 cyan
        [204, 204, 204],    # 37 white
        [118, 118, 118],    # 90 bright black
        [231, 72, 86],      # 91 bright red
        [22, 198, 12],      # 92 bright green
        [249, 241, 165],    # 93 bright yellow
        [59, 120, 255],     # 94 bright blue
        [180, 0, 158],      # 95 bright magenta
        [97, 214, 214],     # 96 bright cyan
        [242, 242, 242],    # 97 bright white
    ],
    dtype=np.int32,
)
_ANSI16_CODES = [30, 31, 32, 33, 34, 35, 36, 37, 90, 91, 92, 93, 94, 95, 96, 97]


def rgb_to_ansi256(r: int, g: int, b: int) -> int:
    """Convert an RGB triplet (0-255) to the nearest xterm-256 color index (16-255)."""
    # Check grayscale ramp (232..255) if nearly achromatic
    if abs(r - g) < 10 and abs(g - b) < 10 and abs(r - b) < 10:
        avg = (r + g + b) // 3
        if avg < 8:
            return 16
        if avg > 248:
            return 231
        return 232 + int(round(((avg - 8) / 247.0) * 23.0))

    ri = int(round((r / 255.0) * 5.0))
    gi = int(round((g / 255.0) * 5.0))
    bi = int(round((b / 255.0) * 5.0))
    return 16 + 36 * ri + 6 * gi + bi


def rgb_to_ansi16_code(r: int, g: int, b: int) -> int:
    """Convert an RGB triplet to the nearest 16-color SGR foreground code (30-37, 90-97)."""
    diff = _ANSI16_PALETTE - np.array([r, g, b], dtype=np.int32)
    idx = int(np.argmin(np.sum(diff * diff, axis=1)))
    return _ANSI16_CODES[idx]


class ColorEngine:
    """Converts (char_grid, rgb_frame, luma) into optimized RLE-compressed ANSI rows or RGB colors."""

    def __init__(
        self,
        color_mode: ColorMode = ColorMode.TRUECOLOR,
        quantization: int = 8,
        dark_luma_floor: int = 14,
        capabilities: Optional[TerminalCapabilities] = None,
    ) -> None:
        self.capabilities = capabilities or detect_terminal_capabilities()
        self._color_mode = color_mode
        self._quantization = max(1, min(int(quantization), 64))
        self._dark_luma_floor = max(0, min(int(dark_luma_floor), 64))

    @property
    def color_mode(self) -> ColorMode:
        return self._color_mode

    @color_mode.setter
    def color_mode(self, mode: ColorMode) -> None:
        self._color_mode = mode

    @property
    def effective_color_mode(self) -> ColorMode:
        """Return the active mode downgraded cleanly if the terminal cannot display it."""
        mode = self._color_mode
        if not self.capabilities.supports_ansi:
            return ColorMode.MONO_WHITE
        if mode == ColorMode.TRUECOLOR and not self.capabilities.supports_truecolor:
            return ColorMode.ANSI256 if self.capabilities.supports_256color else ColorMode.ANSI16
        if mode == ColorMode.ANSI256 and not self.capabilities.supports_256color:
            return ColorMode.ANSI16
        return mode

    def cycle_color_mode(self) -> ColorMode:
        self._color_mode = self._color_mode.next_mode()
        return self._color_mode

    def compute_display_rgb(self, rgb: np.ndarray, luma: np.ndarray) -> np.ndarray:
        """Return the final uint8 (H, W, 3) RGB color array after tinting and quantization.

        Used by both the live terminal renderer and the MODE B video exporter so both look identical.
        """
        mode = self._color_mode
        if mode in _MONO_TINTS:
            tr, tg, tb = _MONO_TINTS[mode]
            # Lift dark shadows slightly so phosphor trails stay readable
            lifted = np.clip(
                luma.astype(np.float32) * (1.0 - self._dark_luma_floor / 255.0) + self._dark_luma_floor,
                0,
                255,
            )
            out = np.empty_like(rgb)
            out[:, :, 0] = np.clip(lifted * tr, 0, 255).astype(np.uint8)
            out[:, :, 1] = np.clip(lifted * tg, 0, 255).astype(np.uint8)
            out[:, :, 2] = np.clip(lifted * tb, 0, 255).astype(np.uint8)
        else:
            out = rgb.copy()
            if self._dark_luma_floor > 0:
                out = np.maximum(out, self._dark_luma_floor)

        q = self._quantization
        if q > 1:
            # Quantize to bucket centers to suppress micro color noise & maximize ANSI RLE runs
            out = np.clip((out // q) * q + (q // 2), 0, 255).astype(np.uint8)
        return out

    def encode_rows_ansi(
        self,
        char_grid: np.ndarray,
        rgb: np.ndarray,
        luma: np.ndarray,
        left_pad: int = 0,
    ) -> list[str]:
        """Encode a 2D character grid + RGB array into RLE-optimized ANSI strings (one per row).

        Only emits a new ANSI foreground escape code when the quantized color changes across
        adjacent characters, dramatically reducing stdout traffic and eliminating flicker.
        """
        mode = self.effective_color_mode
        rows, cols = char_grid.shape
        pad_str = " " * left_pad if left_pad > 0 else ""

        if not self.capabilities.supports_ansi:
            return [pad_str + "".join(char_grid[y].tolist()) for y in range(rows)]

        display_rgb = self.compute_display_rgb(rgb, luma)

        # Fast path for monochrome on non-truecolor terminals
        if mode in _MONO_TINTS and not self.capabilities.supports_truecolor:
            mono_code = {
                ColorMode.MONO_GREEN: "\x1b[92m",
                ColorMode.MONO_AMBER: "\x1b[93m",
                ColorMode.MONO_WHITE: "\x1b[97m",
            }[mode]
            return [f"{pad_str}{mono_code}{''.join(char_grid[y].tolist())}\x1b[39m" for y in range(rows)]

        if mode in (ColorMode.TRUECOLOR, ColorMode.MONO_GREEN, ColorMode.MONO_AMBER, ColorMode.MONO_WHITE):
            # Pack RGB into a single int32 key per pixel for ultra-fast run-length detection
            packed = (
                (display_rgb[:, :, 0].astype(np.int32) << 16)
                | (display_rgb[:, :, 1].astype(np.int32) << 8)
                | display_rgb[:, :, 2].astype(np.int32)
            )
            encoded_rows: list[str] = []
            for y in range(rows):
                row_chars = char_grid[y].tolist()
                row_keys = packed[y]
                # Vectorized change-point indices
                changes = np.flatnonzero(row_keys[1:] != row_keys[:-1]) + 1
                starts = np.empty(len(changes) + 1, dtype=np.int32)
                starts[0] = 0
                starts[1:] = changes
                ends = np.empty(len(changes) + 1, dtype=np.int32)
                ends[:-1] = changes
                ends[-1] = cols

                parts: list[str] = [pad_str] if pad_str else []
                for s, e in zip(starts.tolist(), ends.tolist()):
                    seg = "".join(row_chars[s:e])
                    if seg.isspace():
                        parts.append(seg)
                        continue
                    key = int(row_keys[s])
                    r = (key >> 16) & 0xFF
                    g = (key >> 8) & 0xFF
                    b = key & 0xFF
                    parts.append(f"\x1b[38;2;{r};{g};{b}m{seg}")
                parts.append("\x1b[39m")
                encoded_rows.append("".join(parts))
            return encoded_rows

        if mode == ColorMode.ANSI256:
            # Vectorized xterm-256 index calculation
            r_idx = np.round((display_rgb[:, :, 0].astype(np.float32) / 255.0) * 5.0).astype(np.int32)
            g_idx = np.round((display_rgb[:, :, 1].astype(np.float32) / 255.0) * 5.0).astype(np.int32)
            b_idx = np.round((display_rgb[:, :, 2].astype(np.float32) / 255.0) * 5.0).astype(np.int32)
            codes = 16 + 36 * r_idx + 6 * g_idx + b_idx

            encoded_rows = []
            for y in range(rows):
                row_chars = char_grid[y].tolist()
                row_codes = codes[y]
                changes = np.flatnonzero(row_codes[1:] != row_codes[:-1]) + 1
                starts = np.concatenate(([0], changes))
                ends = np.concatenate((changes, [cols]))
                parts = [pad_str] if pad_str else []
                for s, e in zip(starts.tolist(), ends.tolist()):
                    seg = "".join(row_chars[s:e])
                    if seg.isspace():
                        parts.append(seg)
                        continue
                    parts.append(f"\x1b[38;5;{int(row_codes[s])}m{seg}")
                parts.append("\x1b[39m")
                encoded_rows.append("".join(parts))
            return encoded_rows

        # Legacy 16-color fallback
        flat_rgb = display_rgb.reshape(-1, 1, 3).astype(np.int32)
        dists = np.sum((flat_rgb - _ANSI16_PALETTE[None, :, :]) ** 2, axis=2)
        nearest_idx = np.argmin(dists, axis=1).reshape(rows, cols)
        code_lut = np.array(_ANSI16_CODES, dtype=np.int32)
        sgr_grid = code_lut[nearest_idx]

        encoded_rows = []
        for y in range(rows):
            row_chars = char_grid[y].tolist()
            row_codes = sgr_grid[y]
            changes = np.flatnonzero(row_codes[1:] != row_codes[:-1]) + 1
            starts = np.concatenate(([0], changes))
            ends = np.concatenate((changes, [cols]))
            parts = [pad_str] if pad_str else []
            for s, e in zip(starts.tolist(), ends.tolist()):
                seg = "".join(row_chars[s:e])
                if seg.isspace():
                    parts.append(seg)
                    continue
                parts.append(f"\x1b[{int(row_codes[s])}m{seg}")
            parts.append("\x1b[39m")
            encoded_rows.append("".join(parts))
        return encoded_rows

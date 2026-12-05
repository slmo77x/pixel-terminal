"""Flicker-free cinematic ANSI terminal renderer with synchronized atomic frame flushing."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from typing import Optional, TextIO

from config import RendererConfig
from engine.color_engine import TerminalCapabilities, detect_terminal_capabilities


def format_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS (or HH:MM:SS for videos >= 1 hour)."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


@dataclass
class HudState:
    """Live telemetry displayed in the PIXEL//TERMINAL header and status bar."""

    version: str
    source_name: str
    render_mode: str
    palette_name: str
    frame_index: int
    total_frames: int
    fps: float
    target_fps: float
    cols: int
    rows: int
    current_time: float
    duration: float
    status: str  # "RENDERING", "PAUSED", "SEEKING", "COMPLETE"
    process_ms: float = 0.0
    frame_kb: float = 0.0
    dropped_frames: int = 0
    show_fps: bool = True
    edge_mode: bool = False


class TerminalRenderer:
    """Renders the PIXEL//TERMINAL HUD + centered ASCII viewport in a single atomic flush."""

    # Compact HUD reserves only 4 rows total (2 header + 1 divider + 1 status bar)
    # so the video viewport occupies ~90% of a typical terminal window.
    HUD_HEADER_ROWS = 3
    HUD_FOOTER_ROWS = 2

    def __init__(
        self,
        config: Optional[RendererConfig] = None,
        capabilities: Optional[TerminalCapabilities] = None,
        stream: Optional[TextIO] = None,
    ) -> None:
        self.config = config or RendererConfig()
        self.capabilities = capabilities or detect_terminal_capabilities()
        self._stream = stream or sys.stdout
        self._in_alt_screen = False
        self._last_term_size: tuple[int, int] = (0, 0)

    def get_terminal_size(self) -> tuple[int, int]:
        """Return (columns, lines) of the active terminal."""
        size = shutil.get_terminal_size(fallback=(140, 42))
        return max(size.columns, 40), max(size.lines, 16)

    def get_viewport_budget(self, term_cols: Optional[int] = None, term_rows: Optional[int] = None) -> tuple[int, int]:
        """Return maximum (cols, rows) available for the ASCII video viewport."""
        tc, tr = (term_cols, term_rows) if (term_cols and term_rows) else self.get_terminal_size()
        reserved_rows = (self.HUD_HEADER_ROWS + self.HUD_FOOTER_ROWS) if self.config.show_hud else 1
        max_cols = max(20, tc - 2)
        max_rows = max(8, tr - reserved_rows)
        return max_cols, max_rows

    def _bg_code(self) -> str:
        if not self.capabilities.supports_ansi:
            return ""
        if self.capabilities.supports_truecolor:
            r, g, b = self.config.background_rgb
            return f"\x1b[48;2;{r};{g};{b}m"
        return "\x1b[40m"

    def _accent(self, text: str, rgb: tuple[int, int, int], bold: bool = False) -> str:
        if not self.capabilities.supports_ansi:
            return text
        weight = "1;" if bold else ""
        if self.capabilities.supports_truecolor:
            r, g, b = rgb
            return f"\x1b[{weight}38;2;{r};{g};{b}m{text}\x1b[22;39m"
        return f"\x1b[{weight}96m{text}\x1b[22;39m"

    def _dim(self, text: str) -> str:
        if not self.capabilities.supports_ansi:
            return text
        if self.capabilities.supports_truecolor:
            return f"\x1b[38;2;125;138;156m{text}\x1b[39m"
        return f"\x1b[90m{text}\x1b[39m"

    def _fit_line(self, plain_left: str, plain_right: str, width: int) -> tuple[str, str, int]:
        """Compute spacing so left + gap + right fits strictly within `width` columns."""
        total = len(plain_left) + len(plain_right)
        if total + 1 <= width:
            return plain_left, plain_right, width - total
        # Truncate left if necessary
        keep = max(8, width - len(plain_right) - 2)
        return plain_left[: max(0, keep - 1)] + "…" if len(plain_left) > keep else plain_left, plain_right, 1

    def _build_header(self, hud: HudState, term_cols: int) -> list[str]:
        bg = self._bg_code()
        w = max(term_cols - 1, 40)

        # Row 1: Brand + Engine status + Active Mode + Resolution
        left_plain = f" PIXEL//TERMINAL v{hud.version}  │  VIDEO PROCESSING ENGINE :: ONLINE"
        fps_segment = f"  │  FPS: {hud.fps:04.1f}/{hud.target_fps:04.1f}" if hud.show_fps else ""
        right_plain = f"MODE: {hud.render_mode}  │  RES: {hud.cols}x{hud.rows}{fps_segment} "

        if len(left_plain) + len(right_plain) > w:
            left_plain = f" PIXEL//TERMINAL v{hud.version}"
        gap1 = max(1, w - len(left_plain) - len(right_plain))

        row1 = (
            f"{bg}"
            f"{self._accent(f' PIXEL//TERMINAL v{hud.version}', (72, 232, 176), bold=True)}"
            + (
                f"{self._dim('  │  ')}{self._accent('VIDEO PROCESSING ENGINE :: ONLINE', (155, 220, 255))}"
                if "VIDEO PROCESSING" in left_plain
                else ""
            )
            + (" " * gap1)
            + f"{self._dim('MODE: ')}{self._accent(hud.render_mode, (235, 240, 248), bold=True)}"
            + f"{self._dim('  │  RES: ')}{self._accent(f'{hud.cols}x{hud.rows}', (235, 240, 248))}"
            + (
                f"{self._dim('  │  FPS: ')}{self._accent(f'{hud.fps:04.1f}/{hud.target_fps:04.1f}', (120, 240, 170))}"
                if hud.show_fps
                else ""
            )
            + " \x1b[K"
        )

        # Row 2: Source + Frame counter + Palette + Perf + Status
        src_max = max(12, w // 3)
        src_display = hud.source_name if len(hud.source_name) <= src_max else hud.source_name[: src_max - 1] + "…"
        frame_str = f"{hud.frame_index:05d}" + (f"/{hud.total_frames:05d}" if hud.total_frames > 0 else "")
        perf_part = f"  │  {hud.process_ms:4.1f}ms  {hud.frame_kb:4.1f}KB" if hud.show_fps else ""
        edge_tag = " [EDGE]" if hud.edge_mode else ""

        l2_plain = f" SOURCE: {src_display}  │  PALETTE: {hud.palette_name.upper()}{edge_tag}"
        r2_plain = f"FRAME: {frame_str}{perf_part}  │  STATUS: {hud.status} "
        gap2 = max(1, w - len(l2_plain) - len(r2_plain))

        status_rgb = (72, 232, 176) if hud.status == "RENDERING" else (255, 198, 72)
        row2 = (
            f"{bg}"
            f"{self._dim(' SOURCE: ')}{self._accent(src_display, (220, 228, 240))}"
            f"{self._dim('  │  PALETTE: ')}{self._accent(hud.palette_name.upper() + edge_tag, (190, 208, 255))}"
            + (" " * gap2)
            + f"{self._dim('FRAME: ')}{self._accent(frame_str, (220, 228, 240))}"
            + (f"{self._dim(perf_part)}" if perf_part else "")
            + f"{self._dim('  │  STATUS: ')}{self._accent(hud.status, status_rgb, bold=True)}"
            + " \x1b[K"
        )

        # Row 3: Hairline separator
        sep_char = "─" if self.capabilities.supports_utf8 else "-"
        row3 = f"{bg}{self._dim(sep_char * w)}\x1b[K"
        return [row1, row2, row3]

    def _build_footer(self, hud: HudState, term_cols: int) -> list[str]:
        bg = self._bg_code()
        w = max(term_cols - 1, 40)
        sep_char = "─" if self.capabilities.supports_utf8 else "-"
        row_sep = f"{bg}{self._dim(sep_char * w)}\x1b[K"

        cur_ts = format_timestamp(hud.current_time)
        dur_ts = format_timestamp(hud.duration) if hud.duration > 0 else "--:--"
        ratio = min(max(hud.current_time / hud.duration, 0.0), 1.0) if hud.duration > 0 else 0.0

        left_txt = f" PLAYBACK: {cur_ts} / {dur_ts}  "
        right_txt = "  ENGINE: ACTIVE  │  [SPACE] Pause [←/→] Seek [+/-] Res [C] Color [M] Map [F] FPS [Q] Quit "
        if not self.capabilities.supports_utf8:
            right_txt = "  ENGINE: ACTIVE  |  [SPACE] Pause [</>] Seek [+/-] Res [C] Color [M] Map [F] FPS [Q] Quit "

        bar_space = w - len(left_txt) - len(right_txt)
        if bar_space >= 12:
            bar_len = min(bar_space - 2, 36)
            filled = int(round(bar_len * ratio))
            fill_ch = "█" if self.capabilities.supports_utf8 else "#"
            empty_ch = "░" if self.capabilities.supports_utf8 else "-"
            bar_str = f"[{fill_ch * filled}{empty_ch * (bar_len - filled)}]"
            bar_colored = self._accent(bar_str, (72, 232, 176))
            gap = max(1, w - len(left_txt) - len(bar_str) - len(right_txt))
        else:
            bar_colored = ""
            # Compact controls if terminal is narrow
            if len(left_txt) + len(right_txt) > w:
                right_txt = " ENGINE: ACTIVE | [SPACE] [+/-] [C] [M] [F] [Q] "
            gap = max(1, w - len(left_txt) - len(right_txt))

        row_status = (
            f"{bg}"
            f"{self._dim(' PLAYBACK: ')}{self._accent(f'{cur_ts} / {dur_ts}', (235, 240, 248), bold=True)}  "
            f"{bar_colored}"
            + (" " * gap)
            + f"{self._dim(right_txt)}\x1b[K"
        )
        return [row_sep, row_status]

    def enter_screen(self) -> None:
        """Switch to alternate screen buffer and hide cursor for clean full-screen playback."""
        if not self.capabilities.supports_ansi or self._in_alt_screen:
            return
        bg = self._bg_code()
        # Alt buffer + hide cursor + set bg + clear once
        self._write_raw(f"\x1b[?1049h\x1b[?25l{bg}\x1b[2J\x1b[H")
        self._in_alt_screen = True

    def exit_screen(self) -> None:
        """Restore original terminal buffer, colors, and cursor visibility."""
        if not self.capabilities.supports_ansi:
            return
        if self._in_alt_screen:
            self._write_raw("\x1b[0m\x1b[?25h\x1b[?1049l")
            self._in_alt_screen = False
        else:
            self._write_raw("\x1b[0m\x1b[?25h\n")

    def compose_frame(
        self,
        encoded_rows: list[str],
        hud: HudState,
        term_cols: Optional[int] = None,
        term_rows: Optional[int] = None,
    ) -> str:
        """Build the complete single-write ANSI frame buffer string."""
        tc, tr = (term_cols, term_rows) if (term_cols and term_rows) else self.get_terminal_size()
        bg = self._bg_code()

        lines: list[str] = []
        if self.config.show_hud:
            lines.extend(self._build_header(hud, tc))

        # Center the ASCII video vertically within the viewport area
        avail_rows = tr - (len(lines) + (self.HUD_FOOTER_ROWS if self.config.show_hud else 0))
        top_pad = max(0, (avail_rows - len(encoded_rows)) // 2)
        bottom_pad = max(0, avail_rows - len(encoded_rows) - top_pad)

        blank_row = f"{bg}\x1b[K"
        for _ in range(top_pad):
            lines.append(blank_row)
        for row in encoded_rows:
            lines.append(f"{bg}{row}\x1b[K")
        for _ in range(bottom_pad):
            lines.append(blank_row)

        if self.config.show_hud:
            lines.extend(self._build_footer(hud, tc))

        # Clip to terminal height so the terminal never scrolls
        lines = lines[:tr]

        body = "\r\n".join(lines)
        if not self.capabilities.supports_ansi:
            return body + "\n"

        # Wrap in Synchronized Output Mode (\x1b[?2026h ... \x1b[?2026l) + cursor home (\x1b[H)
        prefix = "\x1b[?2026h\x1b[H" if self.capabilities.supports_sync_output else "\x1b[H"
        suffix = "\x1b[0m\x1b[?2026l" if self.capabilities.supports_sync_output else "\x1b[0m"
        return f"{prefix}{body}{suffix}"

    def render_frame(
        self,
        encoded_rows: list[str],
        hud: HudState,
        term_cols: Optional[int] = None,
        term_rows: Optional[int] = None,
    ) -> int:
        """Compose and flush a frame atomically; returns byte size written."""
        tc, tr = (term_cols, term_rows) if (term_cols and term_rows) else self.get_terminal_size()
        if (tc, tr) != self._last_term_size and self.capabilities.supports_ansi:
            self._last_term_size = (tc, tr)
            # Clear once on resize to prevent stale trailing lines
            self._write_raw(f"{self._bg_code()}\x1b[2J")

        payload = self.compose_frame(encoded_rows, hud, term_cols=tc, term_rows=tr)
        return self._write_raw(payload)

    def _write_raw(self, text: str) -> int:
        data = text.encode("utf-8", errors="replace")
        buf = getattr(self._stream, "buffer", None)
        if buf is not None:
            buf.write(data)
            buf.flush()
        else:
            self._stream.write(text)
            self._stream.flush()
        return len(data)

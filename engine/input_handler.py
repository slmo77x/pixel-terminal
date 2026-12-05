"""Non-blocking cross-platform keyboard input handler (Windows msvcrt & POSIX termios)."""

from __future__ import annotations

import os
import sys
from enum import Enum
from typing import Optional


class InputEvent(str, Enum):
    """Normalized playback control events."""

    PAUSE_TOGGLE = "pause_toggle"
    QUIT = "quit"
    REWIND = "rewind"
    FAST_FORWARD = "fast_forward"
    RES_UP = "res_up"
    RES_DOWN = "res_down"
    CYCLE_COLOR = "cycle_color"
    CYCLE_PALETTE = "cycle_palette"
    TOGGLE_FPS = "toggle_fps"
    TOGGLE_EDGES = "toggle_edges"


def parse_key_sequence(seq: str) -> Optional[InputEvent]:
    """Map a raw single key or escape sequence (Windows or POSIX) to an InputEvent."""
    if not seq:
        return None

    # POSIX / VT100 arrow keys
    if seq in ("\x1b[D", "\x1bOD"):
        return InputEvent.REWIND
    if seq in ("\x1b[C", "\x1bOC"):
        return InputEvent.FAST_FORWARD

    # Windows msvcrt extended arrow keys (\x00K or \xe0K = Left, \x00M or \xe0M = Right)
    if seq in ("\x00K", "\xe0K"):
        return InputEvent.REWIND
    if seq in ("\x00M", "\xe0M"):
        return InputEvent.FAST_FORWARD

    ch = seq[0]
    if ch == " ":
        return InputEvent.PAUSE_TOGGLE
    if ch in ("q", "Q", "\x03"):  # Q or Ctrl+C
        return InputEvent.QUIT
    if ch in ("+", "="):
        return InputEvent.RES_UP
    if ch in ("-", "_"):
        return InputEvent.RES_DOWN
    if ch in ("c", "C"):
        return InputEvent.CYCLE_COLOR
    if ch in ("m", "M"):
        return InputEvent.CYCLE_PALETTE
    if ch in ("f", "F"):
        return InputEvent.TOGGLE_FPS
    if ch in ("e", "E"):
        return InputEvent.TOGGLE_EDGES

    return None


class InputHandler:
    """Context-managed non-blocking keyboard listener that never stalls video playback."""

    def __init__(self, enabled: bool = True) -> None:
        self._enabled = enabled and sys.stdin is not None and sys.stdin.isatty()
        self._posix_fd: Optional[int] = None
        self._posix_old_attrs = None
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> None:
        if not self._enabled or self._active:
            return
        if os.name == "nt":
            self._active = True
            return
        try:
            import termios
            import tty

            self._posix_fd = sys.stdin.fileno()
            self._posix_old_attrs = termios.tcgetattr(self._posix_fd)
            tty.setcbreak(self._posix_fd)
            self._active = True
        except Exception:
            self._active = False

    def stop(self) -> None:
        if not self._active:
            return
        if os.name != "nt" and self._posix_fd is not None and self._posix_old_attrs is not None:
            try:
                import termios

                termios.tcsetattr(self._posix_fd, termios.TCSADRAIN, self._posix_old_attrs)
            except Exception:
                pass
        self._active = False

    def poll_events(self) -> list[InputEvent]:
        """Drain all queued keystrokes immediately without blocking."""
        if not self._active:
            return []
        events: list[InputEvent] = []
        if os.name == "nt":
            import msvcrt

            while msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    if msvcrt.kbhit():
                        ch2 = msvcrt.getwch()
                        ev = parse_key_sequence(ch + ch2)
                        if ev is not None:
                            events.append(ev)
                else:
                    ev = parse_key_sequence(ch)
                    if ev is not None:
                        events.append(ev)
        else:
            import select

            assert self._posix_fd is not None
            while True:
                ready, _, _ = select.select([self._posix_fd], [], [], 0.0)
                if not ready:
                    break
                raw = os.read(self._posix_fd, 1)
                if not raw:
                    break
                ch = raw.decode("utf-8", errors="ignore")
                if ch == "\x1b":
                    # Read potential escape sequence ([D, [C, etc.)
                    seq = ch
                    for _ in range(2):
                        r2, _, _ = select.select([self._posix_fd], [], [], 0.002)
                        if not r2:
                            break
                        seq += os.read(self._posix_fd, 1).decode("utf-8", errors="ignore")
                    ev = parse_key_sequence(seq)
                else:
                    ev = parse_key_sequence(ch)
                if ev is not None:
                    events.append(ev)
        return events

    def __enter__(self) -> "InputHandler":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()

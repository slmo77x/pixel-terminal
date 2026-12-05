"""Real-time playback controller with drift-compensated FPS pacing and live keyboard control."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Optional

from config import AppConfig
from engine.character_mapper import CharacterMapper
from engine.color_engine import ColorEngine, TerminalCapabilities, detect_terminal_capabilities
from engine.frame_processor import FrameProcessor, ViewportGeometry, compute_viewport_geometry
from engine.input_handler import InputEvent, InputHandler
from engine.terminal_renderer import HudState, TerminalRenderer
from engine.video_reader import VideoReader


@dataclass
class PlaybackStats:
    """Summary metrics recorded over a live playback session."""

    frames_rendered: int = 0
    frames_dropped: int = 0
    avg_fps: float = 0.0
    avg_process_ms: float = 0.0
    elapsed_seconds: float = 0.0


class PlaybackController:
    """Orchestrates decoding, processing, mapping, timing, and live controls."""

    def __init__(
        self,
        reader: VideoReader,
        config: Optional[AppConfig] = None,
        capabilities: Optional[TerminalCapabilities] = None,
        renderer: Optional[TerminalRenderer] = None,
        input_handler: Optional[InputHandler] = None,
    ) -> None:
        self.reader = reader
        self.config = config or AppConfig()
        self.capabilities = capabilities or detect_terminal_capabilities()

        self.processor = FrameProcessor(self.config.processing)
        self.mapper = CharacterMapper(
            palette_name=self.config.renderer.palette,
            custom_palette=self.config.renderer.custom_palette,
            invert=self.config.renderer.invert_luminance,
            edge_aware=self.config.renderer.edge_aware_glyphs,
            edge_threshold=self.config.renderer.edge_threshold,
            ascii_only=not self.capabilities.supports_utf8,
        )
        self.color_engine = ColorEngine(
            color_mode=self.config.renderer.color_mode,
            quantization=self.config.renderer.color_quantization,
            dark_luma_floor=self.config.renderer.dark_luma_floor,
            capabilities=self.capabilities,
        )
        self.renderer = renderer or TerminalRenderer(
            config=self.config.renderer,
            capabilities=self.capabilities,
        )
        self.input_handler = input_handler or InputHandler(enabled=True)

        self._paused: bool = False
        self._running: bool = False
        self._resolution_offset: int = 0
        self._show_fps: bool = self.config.renderer.show_fps

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def target_fps(self) -> float:
        if self.config.playback.target_fps and self.config.playback.target_fps > 0:
            return float(self.config.playback.target_fps)
        return self.reader.metadata.fps

    def compute_current_geometry(self, term_cols: int, term_rows: int) -> ViewportGeometry:
        """Compute active ASCII grid dimensions applying user +/- resolution adjustments."""
        budget_cols, budget_rows = self.renderer.get_viewport_budget(term_cols, term_rows)
        base_cols = self.config.renderer.width if self.config.renderer.width is not None else budget_cols
        base_rows = self.config.renderer.height if self.config.renderer.height is not None else budget_rows

        desired_cols = max(
            self.config.renderer.min_width,
            min(base_cols + self._resolution_offset, min(budget_cols, self.config.renderer.max_width)),
        )
        desired_rows = max(
            self.config.renderer.min_height,
            min(base_rows, min(budget_rows, self.config.renderer.max_height)),
        )

        return compute_viewport_geometry(
            source_width=self.reader.metadata.width,
            source_height=self.reader.metadata.height,
            max_cols=desired_cols,
            max_rows=desired_rows,
            char_aspect_ratio=self.config.renderer.char_aspect_ratio,
            min_cols=min(self.config.renderer.min_width, budget_cols),
            min_rows=min(self.config.renderer.min_height, budget_rows),
        )

    def handle_event(self, event: InputEvent) -> bool:
        """Apply a keyboard event immediately. Returns True if a frame redraw is needed."""
        if event == InputEvent.QUIT:
            self._running = False
            return False
        if event == InputEvent.PAUSE_TOGGLE:
            self._paused = not self._paused
            return True
        if event == InputEvent.REWIND:
            self.reader.seek_relative_seconds(-self.config.playback.seek_step_seconds)
            self.processor.reset_temporal_state()
            return True
        if event == InputEvent.FAST_FORWARD:
            self.reader.seek_relative_seconds(self.config.playback.seek_step_seconds)
            self.processor.reset_temporal_state()
            return True
        if event == InputEvent.RES_UP:
            self._resolution_offset += self.config.renderer.resolution_step
            return True
        if event == InputEvent.RES_DOWN:
            self._resolution_offset -= self.config.renderer.resolution_step
            return True
        if event == InputEvent.CYCLE_COLOR:
            self.color_engine.cycle_color_mode()
            return True
        if event == InputEvent.CYCLE_PALETTE:
            self.mapper.cycle_palette()
            return True
        if event == InputEvent.TOGGLE_FPS:
            self._show_fps = not self._show_fps
            return True
        if event == InputEvent.TOGGLE_EDGES:
            self.mapper.edge_aware = not self.mapper.edge_aware
            return True
        return False

    def run(self, max_frames: Optional[int] = None) -> PlaybackStats:
        """Run the interactive real-time terminal playback loop until EOF or user quit."""
        self._running = True
        self._paused = False
        frame_interval = 1.0 / max(self.target_fps, 1.0)

        frames_rendered = 0
        frames_dropped = 0
        process_ms_samples: deque[float] = deque(maxlen=30)
        frame_timestamps: deque[float] = deque(maxlen=30)
        last_bgr = None

        session_start = time.perf_counter()
        next_frame_deadline = session_start

        self.renderer.enter_screen()
        try:
            with self.input_handler:
                while self._running:
                    if max_frames is not None and frames_rendered >= max_frames:
                        break

                    # 1. Poll keyboard controls non-blockingly
                    events = self.input_handler.poll_events()
                    force_redraw = False
                    seek_happened = False
                    for ev in events:
                        if ev in (InputEvent.REWIND, InputEvent.FAST_FORWARD):
                            seek_happened = True
                        if self.handle_event(ev):
                            force_redraw = True
                    if not self._running:
                        break

                    # 2. Handle paused state without burning CPU
                    if self._paused and not force_redraw and not seek_happened:
                        time.sleep(0.025)
                        next_frame_deadline = time.perf_counter()
                        continue

                    # 3. Decode next frame (or reuse cached frame if paused & user toggled mode)
                    t_proc_start = time.perf_counter()
                    if not self._paused or seek_happened or last_bgr is None:
                        frame = self.reader.read_frame()
                        if frame is None:
                            if self.config.playback.loop:
                                self.reader.seek_frame(0)
                                self.processor.reset_temporal_state()
                                frame = self.reader.read_frame()
                            if frame is None:
                                break
                        last_bgr = frame

                    # 4. Compute geometry & run visual pipeline
                    term_cols, term_rows = self.renderer.get_terminal_size()
                    geom = self.compute_current_geometry(term_cols, term_rows)
                    processed = self.processor.process(
                        last_bgr,
                        cols=geom.cols,
                        rows=geom.rows,
                        compute_edges=self.mapper.edge_aware,
                    )
                    char_grid = self.mapper.map_frame(
                        processed.luma,
                        edge_mag=processed.edge_mag,
                        edge_angle=processed.edge_angle,
                    )

                    left_pad = max(0, (term_cols - geom.cols) // 2)
                    encoded_rows = self.color_engine.encode_rows_ansi(
                        char_grid,
                        processed.rgb,
                        processed.luma,
                        left_pad=left_pad,
                    )

                    t_proc_end = time.perf_counter()
                    proc_ms = (t_proc_end - t_proc_start) * 1000.0
                    process_ms_samples.append(proc_ms)

                    # Rolling actual FPS calculation
                    frame_timestamps.append(t_proc_end)
                    if len(frame_timestamps) >= 2:
                        dt = frame_timestamps[-1] - frame_timestamps[0]
                        live_fps = (len(frame_timestamps) - 1) / max(dt, 1e-6)
                    else:
                        live_fps = self.target_fps

                    hud = HudState(
                        version=self.config.version,
                        source_name=self.reader.metadata.filename,
                        render_mode=self.color_engine.effective_color_mode.label,
                        palette_name=self.mapper.palette_name,
                        frame_index=self.reader.current_frame_index,
                        total_frames=self.reader.metadata.frame_count,
                        fps=live_fps,
                        target_fps=self.target_fps,
                        cols=geom.cols,
                        rows=geom.rows,
                        current_time=self.reader.current_time_seconds,
                        duration=self.reader.metadata.duration_seconds,
                        status="PAUSED" if self._paused else "RENDERING",
                        process_ms=sum(process_ms_samples) / len(process_ms_samples),
                        frame_kb=0.0,
                        dropped_frames=frames_dropped,
                        show_fps=self._show_fps,
                        edge_mode=self.mapper.edge_aware,
                    )

                    # Estimate bytes on first pass and update telemetry seamlessly
                    bytes_written = self.renderer.render_frame(
                        encoded_rows,
                        hud,
                        term_cols=term_cols,
                        term_rows=term_rows,
                    )
                    hud.frame_kb = bytes_written / 1024.0
                    frames_rendered += 1

                    if self._paused:
                        next_frame_deadline = time.perf_counter()
                        continue

                    # 5. Drift-compensated frame pacing & catch-up
                    next_frame_deadline += frame_interval
                    now = time.perf_counter()
                    sleep_for = next_frame_deadline - now
                    if sleep_for > 0.001:
                        # Sleep in short slices so keyboard inputs feel instant
                        while True:
                            rem = next_frame_deadline - time.perf_counter()
                            if rem <= 0.0005:
                                break
                            time.sleep(min(rem, 0.015))
                            if self.input_handler.active:
                                break_early = False
                                for ev in self.input_handler.poll_events():
                                    if self.handle_event(ev):
                                        break_early = True
                                    if not self._running:
                                        break_early = True
                                if break_early:
                                    break
                    elif self.config.playback.drop_late_frames and sleep_for < -frame_interval:
                        behind_frames = int(abs(sleep_for) / frame_interval)
                        skip_count = min(behind_frames, self.config.playback.max_frame_skip)
                        if skip_count > 0:
                            skipped = self.reader.skip_frames(skip_count)
                            frames_dropped += skipped
                            next_frame_deadline = time.perf_counter()
        finally:
            self.renderer.exit_screen()

        elapsed = max(time.perf_counter() - session_start, 1e-6)
        avg_ms = (sum(process_ms_samples) / len(process_ms_samples)) if process_ms_samples else 0.0
        return PlaybackStats(
            frames_rendered=frames_rendered,
            frames_dropped=frames_dropped,
            avg_fps=frames_rendered / elapsed,
            avg_process_ms=avg_ms,
            elapsed_seconds=elapsed,
        )

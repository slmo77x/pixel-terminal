"""MODE B high-speed ASCII video exporter using a vectorized NumPy glyph atlas + FFmpeg."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import AppConfig
from engine.character_mapper import CharacterMapper
from engine.color_engine import ColorEngine
from engine.frame_processor import FrameProcessor, compute_viewport_geometry
from engine.terminal_renderer import format_timestamp
from engine.video_reader import VideoReader


@dataclass(frozen=True)
class ExportResult:
    """Summary returned after exporting an ASCII-rendered video."""

    output_path: Path
    width: int
    height: int
    fps: float
    frames_exported: int
    cols: int
    rows: int
    encoder: str
    audio_muxed: bool
    elapsed_seconds: float


_WINDOWS_MONO_FONTS = [
    r"C:\Windows\Fonts\CascadiaMono.ttf",
    r"C:\Windows\Fonts\consolab.ttf",
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\lucon.ttf",
    r"C:\Windows\Fonts\courbd.ttf",
    r"C:\Windows\Fonts\cour.ttf",
]

_UNIX_MONO_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Monaco.ttf",
]


def resolve_monospace_font(font_path: Optional[str], font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Locate the sharpest available monospace TrueType font across Windows, Linux, and macOS."""
    candidates: list[str] = []
    if font_path:
        candidates.append(font_path)
    candidates.extend(_WINDOWS_MONO_FONTS if os.name == "nt" else _UNIX_MONO_FONTS)
    candidates.extend(_UNIX_MONO_FONTS if os.name == "nt" else _WINDOWS_MONO_FONTS)

    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, font_size)
            except Exception:
                continue
    return ImageFont.load_default()


class GlyphAtlas:
    """Pre-rasterizes every character into a NumPy alpha bitmap for blazing-fast frame blitting."""

    def __init__(self, chars: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> None:
        # Include directional edge glyphs + space so any character in char_grid is guaranteed present
        unique_chars = list(dict.fromkeys(list(chars) + [" ", "|", "-", "/", "\\"]))
        self.char_to_id: dict[str, int] = {ch: i for i, ch in enumerate(unique_chars)}

        # Measure consistent monospace cell dimensions
        bbox = font.getbbox("M")
        self.cell_w = max(6, int(round(font.getlength("M"))) if hasattr(font, "getlength") else (bbox[2] - bbox[0]))
        ascent, descent = font.getmetrics() if hasattr(font, "getmetrics") else (bbox[3] - bbox[1], 2)
        self.cell_h = max(10, int(ascent + descent))

        atlas = np.zeros((len(unique_chars), self.cell_h, self.cell_w), dtype=np.float32)
        for idx, ch in enumerate(unique_chars):
            if ch == " ":
                continue
            tile = Image.new("L", (self.cell_w, self.cell_h), 0)
            draw = ImageDraw.Draw(tile)
            draw.text((0, 0), ch, fill=255, font=font)
            atlas[idx] = np.asarray(tile, dtype=np.float32) / 255.0

        self.atlas = atlas  # shape: (num_glyphs, cell_h, cell_w), float32 in [0, 1]

    def blit_grid(
        self,
        char_grid: np.ndarray,
        rgb_grid: np.ndarray,
        bg_rgb: tuple[int, int, int] = (10, 12, 16),
    ) -> np.ndarray:
        """Render an entire (rows, cols) colored ASCII grid into a (rows*cell_h, cols*cell_w, 3) uint8 RGB image."""
        rows, cols = char_grid.shape
        # Map characters to integer glyph IDs
        id_grid = np.zeros((rows, cols), dtype=np.int32)
        mapping = self.char_to_id
        for y in range(rows):
            row_list = char_grid[y].tolist()
            id_grid[y] = [mapping.get(c, 0) for c in row_list]

        # Vectorized gather: (rows, cols, cell_h, cell_w)
        masks = self.atlas[id_grid]
        bg = np.array(bg_rgb, dtype=np.float32).reshape(1, 1, 1, 1, 3)
        fg = rgb_grid.astype(np.float32)[:, :, None, None, :]
        alpha = masks[:, :, :, :, None]

        blended = fg * alpha + bg * (1.0 - alpha)
        # Rearrange (rows, cols, cell_h, cell_w, 3) -> (rows*cell_h, cols*cell_w, 3)
        img = blended.transpose(0, 2, 1, 3, 4).reshape(rows * self.cell_h, cols * self.cell_w, 3)
        return np.clip(img, 0, 255).astype(np.uint8)


class VideoExporter:
    """Exports character-rendered ASCII frames as a crisp MP4 video with optional HUD & audio."""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        self.config = config or AppConfig()

    def _draw_hud(
        self,
        canvas: np.ndarray,
        header_h: int,
        footer_h: int,
        source_name: str,
        frame_idx: int,
        total_frames: int,
        fps: float,
        cols: int,
        rows: int,
        cur_time: float,
        duration: float,
        color_label: str,
        palette_name: str,
        hud_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ) -> np.ndarray:
        h, w = canvas.shape[:2]
        img = Image.fromarray(canvas, mode="RGB")
        draw = ImageDraw.Draw(img)

        # Header panel
        draw.rectangle([(0, 0), (w, header_h - 1)], fill=(14, 18, 24))
        draw.line([(0, header_h - 1), (w, header_h - 1)], fill=(45, 62, 82), width=1)

        pad_x = 16
        line1_y = 8
        line2_y = header_h // 2 + 2

        draw.text((pad_x, line1_y), f"PIXEL//TERMINAL v{self.config.version}", fill=(72, 232, 176), font=hud_font)
        right_top = f"MODE: {color_label}  |  RES: {cols}x{rows}  |  FPS: {fps:.1f}"
        rt_w = int(draw.textlength(right_top, font=hud_font))
        if w - rt_w - pad_x > 220:
            draw.text((w - rt_w - pad_x, line1_y), right_top, fill=(190, 215, 240), font=hud_font)

        src_short = source_name if len(source_name) <= 36 else source_name[:35] + "…"
        draw.text((pad_x, line2_y), f"SOURCE: {src_short}  |  PALETTE: {palette_name.upper()}", fill=(145, 162, 182), font=hud_font)
        frame_txt = f"FRAME: {frame_idx:05d}/{total_frames:05d}  |  STATUS: RENDERING"
        ft_w = int(draw.textlength(frame_txt, font=hud_font))
        if w - ft_w - pad_x > 260:
            draw.text((w - ft_w - pad_x, line2_y), frame_txt, fill=(115, 235, 175), font=hud_font)

        # Footer panel
        fy0 = h - footer_h
        draw.rectangle([(0, fy0), (w, h)], fill=(14, 18, 24))
        draw.line([(0, fy0), (w, fy0)], fill=(45, 62, 82), width=1)

        cur_ts = format_timestamp(cur_time)
        dur_ts = format_timestamp(duration) if duration > 0 else "--:--"
        play_txt = f"PLAYBACK: {cur_ts} / {dur_ts}"
        draw.text((pad_x, fy0 + (footer_h - 14) // 2), play_txt, fill=(225, 232, 242), font=hud_font)

        eng_txt = "ENGINE: ACTIVE"
        eng_w = int(draw.textlength(eng_txt, font=hud_font))
        draw.text((w - eng_w - pad_x, fy0 + (footer_h - 14) // 2), eng_txt, fill=(72, 232, 176), font=hud_font)

        # Progress bar in center of footer
        bar_x0 = pad_x + int(draw.textlength(play_txt, font=hud_font)) + 20
        bar_x1 = w - eng_w - pad_x - 20
        if bar_x1 - bar_x0 > 60:
            bar_y0 = fy0 + footer_h // 2 - 4
            bar_y1 = fy0 + footer_h // 2 + 4
            ratio = min(max(cur_time / duration, 0.0), 1.0) if duration > 0 else 0.0
            draw.rectangle([(bar_x0, bar_y0), (bar_x1, bar_y1)], fill=(30, 38, 50), outline=(58, 76, 98))
            fill_x = bar_x0 + int(round((bar_x1 - bar_x0) * ratio))
            if fill_x > bar_x0:
                draw.rectangle([(bar_x0, bar_y0), (fill_x, bar_y1)], fill=(72, 232, 176))

        return np.asarray(img, dtype=np.uint8)

    def render_single_frame(
        self,
        bgr_frame: np.ndarray,
        cols: int,
        rows: int,
        font_size: int = 14,
        font_path: Optional[str] = None,
        include_hud: bool = True,
        source_name: str = "preview.mp4",
        frame_idx: int = 1,
        total_frames: int = 1,
        fps: float = 30.0,
        cur_time: float = 0.0,
        duration: float = 1.0,
    ) -> np.ndarray:
        """Render a single BGR frame into a full RGB ASCII raster image (great for previews & tests)."""
        processor = FrameProcessor(self.config.processing)
        mapper = CharacterMapper(
            palette_name=self.config.renderer.palette,
            custom_palette=self.config.renderer.custom_palette,
            invert=self.config.renderer.invert_luminance,
            edge_aware=self.config.renderer.edge_aware_glyphs,
            edge_threshold=self.config.renderer.edge_threshold,
        )
        color_engine = ColorEngine(
            color_mode=self.config.renderer.color_mode,
            quantization=self.config.renderer.color_quantization,
            dark_luma_floor=self.config.renderer.dark_luma_floor,
        )

        font = resolve_monospace_font(font_path, font_size)
        hud_font = resolve_monospace_font(font_path, max(11, font_size - 1))
        atlas = GlyphAtlas(mapper.palette_chars, font)

        processed = processor.process(bgr_frame, cols=cols, rows=rows, compute_edges=mapper.edge_aware)
        char_grid = mapper.map_frame(processed.luma, processed.edge_mag, processed.edge_angle)
        rgb_grid = color_engine.compute_display_rgb(processed.rgb, processed.luma)
        viewport_img = atlas.blit_grid(char_grid, rgb_grid, bg_rgb=self.config.renderer.background_rgb)

        if not include_hud:
            return viewport_img

        header_h = 54
        footer_h = 38
        vh, vw = viewport_img.shape[:2]
        out_w = vw + (vw % 2)
        out_h = header_h + vh + footer_h
        out_h += out_h % 2

        canvas = np.full((out_h, out_w, 3), self.config.renderer.background_rgb, dtype=np.uint8)
        canvas[header_h : header_h + vh, :vw] = viewport_img
        return self._draw_hud(
            canvas=canvas,
            header_h=header_h,
            footer_h=footer_h,
            source_name=source_name,
            frame_idx=frame_idx,
            total_frames=total_frames,
            fps=fps,
            cols=cols,
            rows=rows,
            cur_time=cur_time,
            duration=duration,
            color_label=color_engine.color_mode.label,
            palette_name=mapper.palette_name,
            hud_font=hud_font,
        )

    def export(
        self,
        input_path: str | Path,
        output_path: Optional[str | Path] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> ExportResult:
        """Decode `input_path`, render every frame to ASCII graphics, and encode to MP4."""
        exp_cfg = self.config.export
        out_path = Path(output_path or exp_cfg.output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        t0 = time.perf_counter()
        with VideoReader(input_path) as reader:
            meta = reader.metadata
            fps = float(exp_cfg.target_fps) if exp_cfg.target_fps else meta.fps

            font = resolve_monospace_font(exp_cfg.font_path, exp_cfg.font_size)
            hud_font = resolve_monospace_font(exp_cfg.font_path, max(11, exp_cfg.font_size - 1))

            processor = FrameProcessor(self.config.processing)
            mapper = CharacterMapper(
                palette_name=self.config.renderer.palette,
                custom_palette=self.config.renderer.custom_palette,
                invert=self.config.renderer.invert_luminance,
                edge_aware=self.config.renderer.edge_aware_glyphs,
                edge_threshold=self.config.renderer.edge_threshold,
            )
            color_engine = ColorEngine(
                color_mode=self.config.renderer.color_mode,
                quantization=self.config.renderer.color_quantization,
                dark_luma_floor=self.config.renderer.dark_luma_floor,
            )
            atlas = GlyphAtlas(mapper.palette_chars, font)

            # Use the actual rendered glyph aspect ratio for zero geometric distortion in export
            glyph_aspect = atlas.cell_w / max(atlas.cell_h, 1)
            cols = max(32, int(exp_cfg.cols))
            if exp_cfg.rows is not None:
                rows = max(16, int(exp_cfg.rows))
            else:
                geom = compute_viewport_geometry(
                    source_width=meta.width,
                    source_height=meta.height,
                    max_cols=cols,
                    max_rows=500,
                    char_aspect_ratio=glyph_aspect,
                    min_cols=24,
                    min_rows=16,
                )
                cols, rows = geom.cols, geom.rows

            vw = cols * atlas.cell_w
            vh = rows * atlas.cell_h
            header_h = 54 if exp_cfg.include_hud else 0
            footer_h = 38 if exp_cfg.include_hud else 0

            # libx264 yuv420p requires even width & height
            out_w = vw + (vw % 2)
            out_h = header_h + vh + footer_h
            out_h += out_h % 2

            max_frames = None
            if exp_cfg.max_duration_seconds is not None and exp_cfg.max_duration_seconds > 0:
                max_frames = int(round(exp_cfg.max_duration_seconds * fps))

            total_expected = meta.frame_count
            if max_frames is not None and total_expected > 0:
                total_expected = min(total_expected, max_frames)

            ffmpeg_bin = shutil.which("ffmpeg")
            use_ffmpeg = ffmpeg_bin is not None
            audio_muxed = False
            proc: Optional[subprocess.Popen] = None
            cv_writer: Optional[cv2.VideoWriter] = None

            if use_ffmpeg:
                cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-loglevel",
                    "error",
                    "-f",
                    "rawvideo",
                    "-vcodec",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "-s",
                    f"{out_w}x{out_h}",
                    "-r",
                    f"{fps:.6f}",
                    "-i",
                    "-",
                ]
                if exp_cfg.include_audio:
                    cmd.extend(["-i", str(meta.path)])
                    if exp_cfg.max_duration_seconds is not None:
                        cmd.extend(["-t", f"{exp_cfg.max_duration_seconds:.3f}"])
                    cmd.extend(["-map", "0:v:0", "-map", "1:a?", "-c:a", "aac", "-b:a", "192k", "-shortest"])
                    audio_muxed = True

                cmd.extend(
                    [
                        "-c:v",
                        "libx264",
                        "-preset",
                        exp_cfg.preset,
                        "-crf",
                        str(exp_cfg.crf),
                        "-pix_fmt",
                        "yuv420p",
                        "-movflags",
                        "+faststart",
                        str(out_path),
                    ]
                )
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            else:
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                cv_writer = cv2.VideoWriter(str(out_path), fourcc, fps, (out_w, out_h))

            canvas = np.full((out_h, out_w, 3), self.config.renderer.background_rgb, dtype=np.uint8)
            frames_exported = 0

            try:
                while True:
                    if max_frames is not None and frames_exported >= max_frames:
                        break
                    bgr = reader.read_frame()
                    if bgr is None:
                        break

                    processed = processor.process(bgr, cols=cols, rows=rows, compute_edges=mapper.edge_aware)
                    char_grid = mapper.map_frame(processed.luma, processed.edge_mag, processed.edge_angle)
                    rgb_grid = color_engine.compute_display_rgb(processed.rgb, processed.luma)
                    viewport_img = atlas.blit_grid(char_grid, rgb_grid, bg_rgb=self.config.renderer.background_rgb)

                    canvas[:, :] = self.config.renderer.background_rgb
                    canvas[header_h : header_h + vh, :vw] = viewport_img

                    if exp_cfg.include_hud:
                        frame_rgb = self._draw_hud(
                            canvas=canvas,
                            header_h=header_h,
                            footer_h=footer_h,
                            source_name=meta.filename,
                            frame_idx=reader.current_frame_index,
                            total_frames=meta.frame_count,
                            fps=fps,
                            cols=cols,
                            rows=rows,
                            cur_time=reader.current_time_seconds,
                            duration=meta.duration_seconds,
                            color_label=color_engine.color_mode.label,
                            palette_name=mapper.palette_name,
                            hud_font=hud_font,
                        )
                    else:
                        frame_rgb = canvas

                    if proc is not None and proc.stdin is not None:
                        proc.stdin.write(frame_rgb.tobytes())
                    elif cv_writer is not None:
                        cv_writer.write(cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR))

                    frames_exported += 1
                    if progress_callback is not None:
                        progress_callback(frames_exported, total_expected)
            finally:
                if proc is not None:
                    if proc.stdin is not None:
                        proc.stdin.close()
                    ret = proc.wait()
                    if ret != 0:
                        raise RuntimeError(f"FFmpeg export exited with status {ret}")
                if cv_writer is not None:
                    cv_writer.release()

        return ExportResult(
            output_path=out_path.resolve(),
            width=out_w,
            height=out_h,
            fps=fps,
            frames_exported=frames_exported,
            cols=cols,
            rows=rows,
            encoder="ffmpeg/libx264" if use_ffmpeg else "opencv/mp4v",
            audio_muxed=audio_muxed,
            elapsed_seconds=time.perf_counter() - t0,
        )

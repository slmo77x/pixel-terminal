"""Aspect-ratio-corrected frame resizing and contrast/detail image processing pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from config import ImageProcessingConfig


@dataclass(frozen=True)
class ViewportGeometry:
    """Computed ASCII grid dimensions preserving original video aspect ratio."""

    cols: int
    rows: int
    source_width: int
    source_height: int
    char_aspect_ratio: float

    @property
    def rendered_aspect_ratio(self) -> float:
        """Effective visual width/height ratio on a terminal screen."""
        return (self.cols * self.char_aspect_ratio) / max(self.rows, 1)


@dataclass
class ProcessedFrame:
    """Output of the image processing pipeline ready for character & color mapping."""

    rgb: np.ndarray  # uint8 (rows, cols, 3) RGB
    luma: np.ndarray  # uint8 (rows, cols) BT.709 perceptual luminance
    edge_mag: Optional[np.ndarray] = None  # float32 (rows, cols) normalized [0, 1]
    edge_angle: Optional[np.ndarray] = None  # float32 (rows, cols) degrees [-180, 180]
    mean_luma: float = 0.0
    applied_gamma: float = 1.0


def compute_viewport_geometry(
    source_width: int,
    source_height: int,
    max_cols: int,
    max_rows: int,
    char_aspect_ratio: float = 0.48,
    min_cols: int = 20,
    min_rows: int = 8,
) -> ViewportGeometry:
    """Fit a video frame inside (max_cols, max_rows) while preserving exact visual aspect ratio.

    Terminal cells are roughly twice as tall as they are wide (`char_aspect_ratio ~= 0.48`).
    Therefore: visual_width / visual_height = (cols * char_aspect_ratio) / rows == src_w / src_h.
    """
    src_w = max(int(source_width), 1)
    src_h = max(int(source_height), 1)
    avail_cols = max(int(max_cols), min_cols)
    avail_rows = max(int(max_rows), min_rows)
    aspect = src_w / src_h
    car = max(0.25, min(float(char_aspect_ratio), 1.0))

    # Try filling width first
    cols = avail_cols
    rows = int(round((cols * car) / aspect))
    if rows > avail_rows:
        rows = avail_rows
        cols = int(round((rows * aspect) / car))

    cols = max(min_cols, min(cols, avail_cols))
    rows = max(min_rows, min(rows, avail_rows))
    return ViewportGeometry(
        cols=cols,
        rows=rows,
        source_width=src_w,
        source_height=src_h,
        char_aspect_ratio=car,
    )


class FrameProcessor:
    """High-clarity image enhancement pipeline optimized for real-time ASCII rendering."""

    def __init__(self, config: Optional[ImageProcessingConfig] = None) -> None:
        self.config = config or ImageProcessingConfig()
        self._clahe = cv2.createCLAHE(
            clipLimit=max(0.5, float(self.config.clahe_clip_limit)),
            tileGridSize=(
                max(2, int(self.config.clahe_grid_size)),
                max(2, int(self.config.clahe_grid_size)),
            ),
        )
        self._smoothed_gamma: float = 1.0
        self._gamma_lut_cache: dict[int, np.ndarray] = {}
        self._resized_buf: Optional[np.ndarray] = None

    def reset_temporal_state(self) -> None:
        """Reset adaptive exposure smoothing (call after seeking or loading a new video)."""
        self._smoothed_gamma = 1.0

    def _get_gamma_lut(self, gamma: float) -> np.ndarray:
        key = int(round(gamma * 100))
        lut = self._gamma_lut_cache.get(key)
        if lut is None:
            inv_gamma = 1.0 / max(gamma, 0.05)
            lut = np.clip(((np.arange(256, dtype=np.float32) / 255.0) ** inv_gamma) * 255.0, 0, 255).astype(
                np.uint8
            )
            if len(self._gamma_lut_cache) > 128:
                self._gamma_lut_cache.clear()
            self._gamma_lut_cache[key] = lut
        return lut

    def process(
        self,
        bgr_frame: np.ndarray,
        cols: int,
        rows: int,
        compute_edges: bool = False,
    ) -> ProcessedFrame:
        """Resize and enhance a BGR video frame for terminal character rendering."""
        if bgr_frame is None or bgr_frame.size == 0:
            raise ValueError("Input frame is empty.")

        cols = max(int(cols), 2)
        rows = max(int(rows), 2)

        # 1. High-quality downscale using INTER_AREA (minimizes aliasing & temporal flicker)
        src_h, src_w = bgr_frame.shape[:2]
        interp = cv2.INTER_AREA if (cols < src_w or rows < src_h) else cv2.INTER_CUBIC
        resized_bgr = cv2.resize(bgr_frame, (cols, rows), interpolation=interp)

        # 2. Optional noise reduction when requested (useful for grainy night footage)
        if self.config.denoise_strength > 0.0:
            strength = min(max(self.config.denoise_strength, 0.0), 1.0)
            sigma = 15.0 + 45.0 * strength
            resized_bgr = cv2.bilateralFilter(resized_bgr, d=5, sigmaColor=sigma, sigmaSpace=sigma)

        # 3. Convert to LAB for perceptually uniform luminance enhancement (preserves hue!)
        lab = cv2.cvtColor(resized_bgr, cv2.COLOR_BGR2LAB)
        l_chan, a_chan, b_chan = cv2.split(lab)

        mean_luma = float(np.mean(l_chan))
        applied_gamma = 1.0

        # 4. Adaptive brightness / gamma recovery for dark & bright scenes (EMA-smoothed)
        if self.config.enable_adaptive_brightness:
            if mean_luma < 75.0:
                desired_gamma = min(
                    self.config.max_gamma,
                    max(1.0, (self.config.target_mean_luma / max(mean_luma, 18.0)) ** 0.42),
                )
            elif mean_luma > 185.0:
                desired_gamma = max(
                    self.config.min_gamma,
                    min(1.0, (self.config.target_mean_luma / max(mean_luma, 1.0)) ** 0.45),
                )
            else:
                desired_gamma = 1.0

            self._smoothed_gamma = 0.80 * self._smoothed_gamma + 0.20 * desired_gamma
            applied_gamma = self._smoothed_gamma
            if abs(applied_gamma - 1.0) > 0.03:
                l_chan = cv2.LUT(l_chan, self._get_gamma_lut(applied_gamma))

        # 5. Local contrast enhancement via CLAHE (brings out faces, eyes, silhouettes)
        if self.config.enable_clahe:
            l_chan = self._clahe.apply(l_chan)

        # 6. Global contrast & brightness tuning on L channel
        if abs(self.config.contrast - 1.0) > 1e-3 or abs(self.config.brightness) > 1e-3:
            l_float = l_chan.astype(np.float32)
            l_float = (l_float - 127.5) * self.config.contrast + 127.5 + self.config.brightness
            l_chan = np.clip(l_float, 0, 255).astype(np.uint8)

        # 7. Unsharp mask sharpening on luminance channel for crisp edges & facial detail
        if self.config.sharpen_strength > 0.0:
            blur = cv2.GaussianBlur(l_chan, (0, 0), sigmaX=1.0)
            amount = min(max(self.config.sharpen_strength, 0.0), 2.0)
            l_chan = cv2.addWeighted(l_chan, 1.0 + amount, blur, -amount, 0)

        # 8. Optional saturation boost in LAB a/b channels
        if abs(self.config.saturation - 1.0) > 1e-3:
            sat = float(self.config.saturation)
            a_chan = np.clip((a_chan.astype(np.float32) - 128.0) * sat + 128.0, 0, 255).astype(np.uint8)
            b_chan = np.clip((b_chan.astype(np.float32) - 128.0) * sat + 128.0, 0, 255).astype(np.uint8)

        enhanced_bgr = cv2.cvtColor(cv2.merge((l_chan, a_chan, b_chan)), cv2.COLOR_LAB2BGR)
        rgb = cv2.cvtColor(enhanced_bgr, cv2.COLOR_BGR2RGB)

        # 9. BT.709 perceptual luminance for character density mapping
        luma_f = (
            0.2126 * rgb[:, :, 0].astype(np.float32)
            + 0.7152 * rgb[:, :, 1].astype(np.float32)
            + 0.0722 * rgb[:, :, 2].astype(np.float32)
        )

        # 10. Sobel edge analysis (for subtle contour reinforcement and/or directional glyphs)
        edge_mag: Optional[np.ndarray] = None
        edge_angle: Optional[np.ndarray] = None
        need_sobel = compute_edges or self.config.edge_boost > 0.0
        if need_sobel:
            gx = cv2.Sobel(luma_f, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(luma_f, cv2.CV_32F, 0, 1, ksize=3)
            mag = np.sqrt(gx * gx + gy * gy)
            max_mag = float(np.max(mag))
            if max_mag > 1e-5:
                norm_mag = np.clip(mag / max(max_mag, 180.0), 0.0, 1.0)
            else:
                norm_mag = np.zeros_like(mag)

            if self.config.edge_boost > 0.0:
                # Reinforce high-gradient contours slightly so silhouettes stay crisp
                luma_f = np.clip(luma_f + norm_mag * (self.config.edge_boost * 60.0), 0.0, 255.0)

            if compute_edges:
                edge_mag = norm_mag
                edge_angle = np.degrees(np.arctan2(gy, gx))

        luma = np.clip(luma_f, 0, 255).astype(np.uint8)
        return ProcessedFrame(
            rgb=rgb,
            luma=luma,
            edge_mag=edge_mag,
            edge_angle=edge_angle,
            mean_luma=mean_luma,
            applied_gamma=applied_gamma,
        )

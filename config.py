"""Configuration models, palettes, color modes, and JSON loader for PIXEL//TERMINAL."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, Optional


class ColorMode(str, Enum):
    """Supported terminal and export color rendering modes."""

    TRUECOLOR = "truecolor"
    ANSI256 = "ansi256"
    ANSI16 = "ansi16"
    MONO_GREEN = "mono_green"
    MONO_AMBER = "mono_amber"
    MONO_WHITE = "mono_white"

    @classmethod
    def cycle_order(cls) -> list["ColorMode"]:
        return [
            cls.TRUECOLOR,
            cls.MONO_GREEN,
            cls.MONO_AMBER,
            cls.MONO_WHITE,
            cls.ANSI256,
        ]

    def next_mode(self) -> "ColorMode":
        order = self.cycle_order()
        try:
            idx = order.index(self)
            return order[(idx + 1) % len(order)]
        except ValueError:
            return order[0]

    @property
    def label(self) -> str:
        labels = {
            ColorMode.TRUECOLOR: "TRUECOLOR 24-BIT",
            ColorMode.ANSI256: "ANSI 256-COLOR",
            ColorMode.ANSI16: "ANSI 16-COLOR",
            ColorMode.MONO_GREEN: "MONO GREEN (P31)",
            ColorMode.MONO_AMBER: "MONO AMBER (P3)",
            ColorMode.MONO_WHITE: "MONO WHITE",
        }
        return labels[self]


class PaletteName(str, Enum):
    """Built-in character density gradient palettes (ordered dark -> bright)."""

    STANDARD = "standard"
    DETAILED = "detailed"
    EXTENDED = "extended"
    MATH = "math"
    TECHNICAL = "technical"
    MATRIX = "matrix"

    @classmethod
    def cycle_order(cls) -> list["PaletteName"]:
        return [
            cls.STANDARD,
            cls.DETAILED,
            cls.EXTENDED,
            cls.MATH,
            cls.TECHNICAL,
            cls.MATRIX,
        ]

    def next_palette(self) -> "PaletteName":
        order = self.cycle_order()
        try:
            idx = order.index(self)
            return order[(idx + 1) % len(order)]
        except ValueError:
            return order[0]


# All palettes ordered strictly from lowest visual ink density (dark) to highest (bright).
BUILT_IN_PALETTES: Dict[str, str] = {
    PaletteName.STANDARD.value: " .,:;irsXA253hMHGS#9B&@",
    PaletteName.DETAILED.value: (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
    ),
    PaletteName.EXTENDED.value: " .·∙░▒▓█",
    PaletteName.MATH.value: " ·∘∶∴∵±×÷≈≡≠≤≥∑∏∫√∞Ω",
    PaletteName.TECHNICAL.value: " ._-~:=+<>^v/\\|()[]{}$%&*#@",
    PaletteName.MATRIX.value: " .,:;i1tfLCG08@",
}


@dataclass
class ImageProcessingConfig:
    """Controls frame pre-processing for maximum visual clarity."""

    enable_clahe: bool = True
    clahe_clip_limit: float = 2.0
    clahe_grid_size: int = 8
    enable_adaptive_brightness: bool = True
    target_mean_luma: float = 118.0
    min_gamma: float = 0.65
    max_gamma: float = 1.55
    contrast: float = 1.12
    brightness: float = 0.0
    saturation: float = 1.12
    sharpen_strength: float = 0.45
    denoise_strength: float = 0.0  # 0 disables denoising; 0.1-1.0 enables fast bilateral/median
    edge_boost: float = 0.18  # Subtle contour reinforcement for faces/silhouettes


@dataclass
class RendererConfig:
    """Controls terminal layout, character geometry, and color optimization."""

    width: Optional[int] = None  # None = auto-fit terminal width
    height: Optional[int] = None  # None = auto-fit terminal height
    min_width: int = 40
    max_width: int = 320
    min_height: int = 16
    max_height: int = 120
    resolution_step: int = 12
    char_aspect_ratio: float = 0.48  # Terminal character width / height ratio
    palette: str = PaletteName.STANDARD.value
    custom_palette: Optional[str] = None
    invert_luminance: bool = False
    edge_aware_glyphs: bool = False  # Optional directional edge glyph overlay (/ \ | -)
    edge_threshold: float = 0.42
    color_mode: ColorMode = ColorMode.TRUECOLOR
    color_quantization: int = 8  # RGB bucket size (1 = lossless, 8 = visually identical & 50% less I/O)
    dark_luma_floor: int = 14  # Prevents deep shadows from disappearing completely
    show_fps: bool = True
    show_hud: bool = True
    background_rgb: tuple[int, int, int] = (10, 12, 16)


@dataclass
class PlaybackConfig:
    """Controls real-time timing, seeking, and looping."""

    target_fps: Optional[float] = None  # None = use source video's native FPS
    seek_step_seconds: float = 5.0
    loop: bool = False
    drop_late_frames: bool = True
    max_frame_skip: int = 3


@dataclass
class ExportConfig:
    """Controls MODE B video export rendering and encoding."""

    output_path: str = "output/pixel_terminal_export.mp4"
    cols: int = 140
    rows: Optional[int] = None  # Auto-calculated from video aspect ratio if None
    font_size: int = 14
    font_path: Optional[str] = None
    include_hud: bool = True
    include_audio: bool = True
    crf: int = 18
    preset: str = "medium"
    max_duration_seconds: Optional[float] = None  # None = export full video
    target_fps: Optional[float] = None


@dataclass
class AppConfig:
    """Top-level configuration container for PIXEL//TERMINAL."""

    version: str = "1.0"
    processing: ImageProcessingConfig = field(default_factory=ImageProcessingConfig)
    renderer: RendererConfig = field(default_factory=RendererConfig)
    playback: PlaybackConfig = field(default_factory=PlaybackConfig)
    export: ExportConfig = field(default_factory=ExportConfig)

    @classmethod
    def from_json(cls, path: str | Path) -> "AppConfig":
        """Load configuration overrides from a JSON file."""
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {file_path}")
        raw = json.loads(file_path.read_text(encoding="utf-8"))

        processing = ImageProcessingConfig(**raw.get("processing", {}))

        renderer_dict = dict(raw.get("renderer", {}))
        if "color_mode" in renderer_dict and isinstance(renderer_dict["color_mode"], str):
            renderer_dict["color_mode"] = ColorMode(renderer_dict["color_mode"].lower())
        if "background_rgb" in renderer_dict:
            renderer_dict["background_rgb"] = tuple(renderer_dict["background_rgb"])
        renderer = RendererConfig(**renderer_dict)

        playback = PlaybackConfig(**raw.get("playback", {}))
        export = ExportConfig(**raw.get("export", {}))
        return cls(
            version=raw.get("version", "1.0"),
            processing=processing,
            renderer=renderer,
            playback=playback,
            export=export,
        )

    def to_json(self, path: str | Path) -> None:
        """Persist configuration to a JSON file."""
        data = asdict(self)
        data["renderer"]["color_mode"] = self.renderer.color_mode.value
        data["renderer"]["background_rgb"] = list(self.renderer.background_rgb)
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

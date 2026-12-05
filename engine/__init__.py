"""PIXEL//TERMINAL rendering engine package."""

from engine.character_mapper import CharacterMapper
from engine.color_engine import ColorEngine, TerminalCapabilities, detect_terminal_capabilities
from engine.frame_processor import FrameProcessor, ViewportGeometry, compute_viewport_geometry
from engine.input_handler import InputEvent, InputHandler
from engine.playback_controller import PlaybackController, PlaybackStats
from engine.terminal_renderer import TerminalRenderer
from engine.video_exporter import ExportResult, VideoExporter
from engine.video_reader import VideoMetadata, VideoReader, VideoReaderError

__all__ = [
    "CharacterMapper",
    "ColorEngine",
    "ExportResult",
    "FrameProcessor",
    "InputEvent",
    "InputHandler",
    "PlaybackController",
    "PlaybackStats",
    "TerminalCapabilities",
    "TerminalRenderer",
    "VideoExporter",
    "VideoMetadata",
    "VideoReader",
    "VideoReaderError",
    "compute_viewport_geometry",
    "detect_terminal_capabilities",
]

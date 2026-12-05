"""PIXEL//TERMINAL v1.0 — Real-Time Video-to-ASCII Terminal Renderer CLI & Interactive Launcher."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

from config import BUILT_IN_PALETTES, AppConfig, ColorMode, PaletteName
from engine.color_engine import detect_terminal_capabilities
from engine.playback_controller import PlaybackController
from engine.video_exporter import VideoExporter
from engine.video_reader import VideoReader, VideoReaderError


def _discover_local_videos(search_dirs: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for item in sorted(directory.iterdir()):
            if item.is_file() and item.suffix.lower() in VideoReader.SUPPORTED_EXTENSIONS:
                resolved = item.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    found.append(resolved)
    return found


def _open_native_file_dialog() -> Optional[Path]:
    """Open a native Windows/macOS/Linux file picker if tkinter is available."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title="PIXEL//TERMINAL — Select Video File",
            filetypes=[
                ("Video Files", "*.mp4 *.mov *.avi *.mkv *.webm *.m4v *.wmv"),
                ("All Files", "*.*"),
            ],
        )
        root.destroy()
        return Path(selected) if selected else None
    except Exception:
        return None


def _interactive_launcher(config: AppConfig) -> tuple[Optional[Path], str]:
    """First-launch interactive selector so the user can pick a video immediately."""
    caps = detect_terminal_capabilities()
    root_dir = Path(__file__).resolve().parent
    videos = _discover_local_videos([root_dir / "assets", Path.cwd()])

    print()
    print("=" * 72)
    print(f"  PIXEL//TERMINAL v{config.version}  ::  VIDEO PROCESSING ENGINE ONLINE")
    print("=" * 72)
    print(
        f"  Terminal : {caps.terminal_name} "
        f"(TrueColor={'YES' if caps.supports_truecolor else 'NO'}, "
        f"UTF-8={'YES' if caps.supports_utf8 else 'NO'})"
    )
    print(f"  Default  : {config.renderer.color_mode.label} | Palette: {config.renderer.palette.upper()}")
    print("-" * 72)

    if videos:
        print("  Detected local videos:")
        for idx, vp in enumerate(videos, start=1):
            print(f"    [{idx}] {vp.name}  ({vp.parent.name}/)")
        print("    [B] Browse with file picker")
        print("    [Q] Quit")
    else:
        print("  No videos found in ./assets/ yet.")
        print("    [B] Browse with file picker")
        print("    [Q] Quit")
        print("  Or paste/drag-and-drop any video file path below.")

    print("-" * 72)
    video_path: Optional[Path] = None
    while video_path is None:
        raw = input("  Select video [number / B / path / Q]: ").strip().strip('"').strip("'")
        if not raw:
            continue
        if raw.lower() == "q":
            return None, "live"
        if raw.lower() == "b":
            picked = _open_native_file_dialog()
            if picked and picked.is_file():
                video_path = picked
            else:
                print("  No file selected. Enter a path or try again.")
            continue
        if raw.isdigit() and 1 <= int(raw) <= len(videos):
            video_path = videos[int(raw) - 1]
            continue
        candidate = Path(raw).expanduser()
        if candidate.is_file():
            video_path = candidate.resolve()
        else:
            print(f"  File not found: {candidate}")

    mode_raw = input("  Mode — [1] Live Terminal (default)  [2] Export MP4: ").strip()
    mode = "export" if mode_raw == "2" else "live"
    return video_path, mode


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pixel_terminal",
        description="PIXEL//TERMINAL — Real-Time Video-to-ASCII/ANSI Terminal Rendering Engine",
    )
    parser.add_argument("input", nargs="?", help="Path to input video file (MP4, MOV, AVI, MKV, etc.)")
    parser.add_argument("-i", "--input-file", dest="input_flag", help="Alternative flag for input video path")
    parser.add_argument(
        "-m",
        "--mode",
        choices=["live", "export"],
        default="live",
        help="Execution mode: 'live' (MODE A terminal) or 'export' (MODE B MP4 render)",
    )
    parser.add_argument("-o", "--output", help="Output MP4 path for MODE B export")
    parser.add_argument("-c", "--config", help="Path to JSON configuration file")
    parser.add_argument(
        "-p",
        "--palette",
        choices=list(BUILT_IN_PALETTES.keys()),
        help="Character density palette",
    )
    parser.add_argument("--custom-palette", help="Custom character gradient ordered dark -> bright")
    parser.add_argument(
        "--color",
        choices=[m.value for m in ColorMode],
        help="Color rendering mode (truecolor, ansi256, ansi16, mono_green, mono_amber, mono_white)",
    )
    parser.add_argument("--width", type=int, help="Override ASCII viewport columns (live mode)")
    parser.add_argument("--height", type=int, help="Override ASCII viewport rows (live mode)")
    parser.add_argument("--fps", type=float, help="Target FPS override (defaults to source video FPS)")
    parser.add_argument("--edges", action="store_true", help="Enable directional Sobel edge-aware glyphs (/ \\ | -)")
    parser.add_argument("--invert", action="store_true", help="Invert luminance-to-character mapping")
    parser.add_argument("--loop", action="store_true", help="Loop playback automatically at EOF")
    parser.add_argument("--no-hud", action="store_true", help="Hide header and status bar HUD")
    parser.add_argument("--no-fps", action="store_true", help="Hide FPS telemetry in header")
    parser.add_argument("--export-cols", type=int, help="ASCII grid width in columns for MODE B export (default: 140)")
    parser.add_argument("--font-size", type=int, help="Monospace font size in pixels for MODE B export (default: 14)")
    parser.add_argument("--no-audio", action="store_true", help="Disable audio muxing during MODE B export")
    parser.add_argument("--max-duration", type=float, help="Optional export duration cap in seconds")
    parser.add_argument(
        "--check-capabilities",
        action="store_true",
        help="Print detected terminal capabilities and exit",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    # Ensure UTF-8 stdout on Windows PowerShell / CMD where supported
    if os.name == "nt":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = build_arg_parser()
    args = parser.parse_args(argv)

    config = AppConfig.from_json(args.config) if args.config else AppConfig()

    if args.check_capabilities:
        caps = detect_terminal_capabilities()
        print(f"PIXEL//TERMINAL v{config.version} — Terminal Capability Report")
        print(f"  Terminal Name      : {caps.terminal_name}")
        print(f"  Windows Terminal   : {caps.is_windows_terminal}")
        print(f"  ANSI Support       : {caps.supports_ansi}")
        print(f"  24-bit TrueColor   : {caps.supports_truecolor}")
        print(f"  256-Color Support  : {caps.supports_256color}")
        print(f"  UTF-8 Support      : {caps.supports_utf8}")
        print(f"  Sync Output (2026) : {caps.supports_sync_output}")
        print(f"  Recommended Mode   : {caps.recommended_color_mode.label}")
        return 0

    # Apply CLI overrides
    if args.palette:
        config.renderer.palette = args.palette
    if args.custom_palette:
        config.renderer.custom_palette = args.custom_palette
    if args.color:
        config.renderer.color_mode = ColorMode(args.color)
    if args.width:
        config.renderer.width = args.width
    if args.height:
        config.renderer.height = args.height
    if args.fps:
        config.playback.target_fps = args.fps
        config.export.target_fps = args.fps
    if args.edges:
        config.renderer.edge_aware_glyphs = True
    if args.invert:
        config.renderer.invert_luminance = True
    if args.loop:
        config.playback.loop = True
    if args.no_hud:
        config.renderer.show_hud = False
        config.export.include_hud = False
    if args.no_fps:
        config.renderer.show_fps = False
    if args.export_cols:
        config.export.cols = args.export_cols
    if args.font_size:
        config.export.font_size = args.font_size
    if args.no_audio:
        config.export.include_audio = False
    if args.max_duration:
        config.export.max_duration_seconds = args.max_duration
    if args.output:
        config.export.output_path = args.output

    input_str = args.input_flag or args.input
    mode = args.mode
    video_path: Optional[Path] = Path(input_str).expanduser() if input_str else None

    if video_path is None:
        video_path, mode = _interactive_launcher(config)
        if video_path is None:
            return 0

    if mode == "export":
        out_path = args.output
        if not out_path:
            stem = video_path.stem
            out_path = str(Path("output") / f"{stem}_pixel_terminal.mp4")

        print(f"PIXEL//TERMINAL v{config.version} :: MODE B EXPORT")
        print(f"  Source  : {video_path}")
        print(f"  Output  : {out_path}")
        print(f"  Mode    : {config.renderer.color_mode.label} | Palette: {config.renderer.palette.upper()}")

        def _on_progress(done: int, total: int) -> None:
            if total > 0:
                pct = (done / total) * 100.0
                sys.stdout.write(f"\r  Rendering ASCII frames: {done:05d}/{total:05d} ({pct:5.1f}%)")
            else:
                sys.stdout.write(f"\r  Rendering ASCII frames: {done:05d}")
            sys.stdout.flush()

        try:
            exporter = VideoExporter(config)
            result = exporter.export(video_path, output_path=out_path, progress_callback=_on_progress)
        except (VideoReaderError, RuntimeError) as exc:
            print(f"\n[ERROR] Export failed: {exc}", file=sys.stderr)
            return 1

        print()
        print(f"  Complete: {result.output_path}")
        print(
            f"  Output  : {result.width}x{result.height} @ {result.fps:.2f} FPS "
            f"({result.frames_exported} frames, grid {result.cols}x{result.rows})"
        )
        print(
            f"  Encoder : {result.encoder} | Audio Muxed: {'YES' if result.audio_muxed else 'NO'} "
            f"| Time: {result.elapsed_seconds:.2f}s"
        )
        return 0

    # MODE A — LIVE TERMINAL
    try:
        with VideoReader(video_path) as reader:
            controller = PlaybackController(reader=reader, config=config)
            stats = controller.run()
    except VideoReaderError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0

    print(
        f"PIXEL//TERMINAL session ended — "
        f"{stats.frames_rendered} frames rendered | "
        f"avg {stats.avg_fps:.1f} FPS | "
        f"avg pipeline {stats.avg_process_ms:.1f} ms/frame | "
        f"dropped {stats.frames_dropped}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

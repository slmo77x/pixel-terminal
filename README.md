# PIXEL//TERMINAL

A Python application that turns video frames into animated character art, rendered with ANSI color in a terminal or exported as an MP4 video.

## Overview

PIXEL//TERMINAL reads a video one frame at a time with OpenCV. It resizes each frame for the available character grid, adjusts luminance and contrast, and can apply adaptive brightness, local contrast, sharpening, denoising, and edge enhancement. The processed luminance selects a character from a density palette: darker cells use sparse characters and brighter cells use denser ones. Color is sampled from the processed frame and represented with ANSI color sequences during live playback.

In live mode, the renderer updates the terminal viewport while the playback controller paces frames against the source or configured frame rate. In export mode, Pillow rasterizes the character grid into image frames, which are encoded into an MP4 file. The project is useful for experimenting with image processing, terminal rendering, and video presentation using text characters.

## Features

- Six built-in character palettes: standard, detailed, extended, math, technical, and matrix. A custom gradient can be set with --custom-palette or in JSON configuration.
- Optional directional edge glyphs and luminance inversion.
- 24-bit true color, ANSI 256-color, ANSI 16-color, and green, amber, or white monochrome output.
- Live playback with pause, seeking, resolution changes, color and palette cycling, and FPS display controls.
- JSON configuration with command-line overrides.
- MP4 export with a Pillow glyph renderer. If FFmpeg is available, the exporter uses its H.264 encoder and can mux source audio. Without FFmpeg, it falls back to OpenCV's MP4 writer; that fallback does not include audio.
- Video inputs with the extensions listed under Requirements. Actual decoding also depends on the codecs available to OpenCV.

The repository does not currently include a screenshot or demonstration video.

## Requirements

- Python 3.10 or newer.
- Dependencies from requirements.txt: OpenCV, NumPy, Pillow, and pytest.
- FFmpeg on PATH is optional. It enables the H.264 export path and audio muxing. Without it, video-only export uses OpenCV's MP4 writer.
- A terminal with ANSI support is recommended for live playback. Windows Terminal is the recommended Windows terminal. The application attempts to enable Windows Virtual Terminal processing, but color depth, Unicode glyphs, and synchronized updates vary by terminal. Traditional Windows CMD may have reduced color or character compatibility.
- OpenCV recognizes these input filename extensions: .mp4, .mov, .avi, .mkv, .webm, .m4v, .wmv, and .flv. A recognized extension does not guarantee that the installed OpenCV backend can decode the file's codec.

## Installation

Open PowerShell in the directory where you want to keep the project:

~~~powershell
git clone https://github.com/slmo77x/pixel-terminal.git
cd pixel-terminal

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
~~~

Python 3.10 or newer is required; the example uses Python 3.12. If the py launcher is unavailable, create the environment with python -m venv .venv using your installed Python.

If PowerShell prevents activation, you do not need to change the execution policy to use the environment. Run its interpreter directly:

~~~powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
~~~

## Usage

### Interactive selection

Start the application without arguments:

~~~powershell
python main.py
~~~

It searches the top level of assets and the current directory for supported video files. Choose a listed file, enter B to open the native file picker when Tk is available, or enter a video path. Then choose live playback or MP4 export. The assets directory is optional; the exporter creates the output directory when needed.

On Windows, the included launcher creates a virtual environment and installs the requirements if .venv is absent, then starts the application:

~~~powershell
.\run_windows.ps1
.\run_windows.ps1 .\clip.mp4 --mode export --output .\output\ascii_render.mp4
~~~

### Live playback

Pass a video path to start live terminal rendering:

~~~powershell
python main.py .\clip.mp4
python main.py .\clip.mp4 --mode live --palette detailed --edges
python main.py .\clip.mp4 --color mono_green --palette matrix --loop
~~~

To use the other input-path option, pass -i or --input-file. Use --config to load JSON settings:

~~~powershell
python main.py --input-file .\clip.mp4 --config .\config.sample.json
~~~

### MP4 export

Export a video to a chosen path:

~~~powershell
python main.py .\clip.mp4 --mode export --output .\output\ascii_render.mp4
~~~

Set the character-grid width, color mode, palette, and export duration as needed:

~~~powershell
python main.py .\clip.mp4 --mode export --export-cols 160 --font-size 14 --color mono_amber --palette detailed --max-duration 30
~~~

The export directory is created automatically. The command-line default output path is output\video_stem_pixel_terminal.mp4, where video_stem is the input filename without its extension. Use --no-audio to disable audio muxing when FFmpeg is available. Run python main.py --help for the complete command-line usage.

### Command-line options

| Option | Effect |
| --- | --- |
| input | Optional video path; may also be supplied with -i or --input-file. |
| -m, --mode | live or export; defaults to live. |
| -o, --output | MP4 output path for export. |
| -c, --config | Load settings from a JSON file. |
| -p, --palette | Built-in palette: standard, detailed, extended, math, technical, or matrix. |
| --custom-palette | Character gradient ordered from dark to bright. |
| --color | truecolor, ansi256, ansi16, mono_green, mono_amber, or mono_white. |
| --width, --height | Live viewport dimensions. |
| --fps | Playback or export frame-rate override. |
| --edges | Enable directional edge glyphs. |
| --invert | Reverse the luminance-to-character mapping. |
| --loop | Loop live playback at end of file. |
| --no-hud | Hide the HUD in live playback and export. |
| --no-fps | Hide FPS telemetry in the live HUD. |
| --export-cols | Export character-grid width; defaults to 140 columns. |
| --font-size | Export font size; defaults to 14 pixels. |
| --no-audio | Disable source-audio muxing during FFmpeg export. |
| --max-duration | Limit export duration in seconds. |
| --check-capabilities | Print detected terminal capabilities and exit. |

## Keyboard controls

These controls apply to live playback.

| Key | Action |
| --- | --- |
| Space | Pause or resume. |
| Q | Quit and restore the terminal screen. |
| Left / Right arrows | Seek backward or forward by playback.seek_step_seconds, 5 seconds by default. |
| + or = | Increase the live rendering resolution by one resolution_step. |
| - or _ | Decrease the live rendering resolution by one resolution_step. |
| C | Cycle through truecolor, mono_green, mono_amber, mono_white, and ansi256. |
| M | Cycle through the six built-in character palettes. |
| F | Toggle FPS and processing telemetry in the HUD. |
| E | Toggle directional edge glyphs. |

ANSI 16-color output is selectable with --color ansi16, but is not part of the C key cycle.

## Configuration

Use --config path\to\file.json to load settings. config.sample.json contains the complete configuration structure and the defaults. Omitted fields keep their defaults. The loader converts color_mode to its enum and background_rgb to a tuple; other values are passed to the configuration dataclasses without range validation.

| Section and setting | Default | Effect |
| --- | --- | --- |
| processing.enable_clahe | true | Apply local contrast enhancement. |
| processing.enable_adaptive_brightness | true | Smooth brightness adjustment between frames. |
| processing.denoise_strength | 0.0 | 0 disables bilateral denoising; positive values enable it, capped at 1.0. |
| processing.edge_boost | 0.18 | Reinforce high-gradient contours in the luminance image. |
| renderer.width, renderer.height | null | Fit the live viewport to the terminal when unset. |
| renderer.palette | standard | Select the character density palette. |
| renderer.custom_palette | null | Use a custom character gradient from dark to bright. |
| renderer.color_mode | truecolor | Select truecolor, ansi256, ansi16, mono_green, mono_amber, or mono_white. |
| renderer.invert_luminance | false | Reverse the character density mapping. |
| renderer.edge_aware_glyphs | false | Replace strong edges with directional glyphs. |
| renderer.show_hud, renderer.show_fps | true | Show the HUD and FPS telemetry in live playback. |
| renderer.color_quantization | 8 | Quantize RGB values before ANSI encoding; 1 disables quantization. |
| playback.target_fps | null | Use the video's reported FPS when unset. |
| playback.seek_step_seconds | 5.0 | Seek distance for the arrow keys, in seconds. |
| playback.loop | false | Restart live playback at end of file. |
| playback.drop_late_frames | true | Skip frames when playback falls behind. |
| playback.max_frame_skip | 3 | Maximum frames skipped during one catch-up step. |
| export.output_path | output/pixel_terminal_export.mp4 | Default path for direct VideoExporter use. The CLI names its default output from the input filename. |
| export.cols | 140 | Export character-grid width. |
| export.rows | null | Calculate rows from input aspect ratio and font metrics when unset. |
| export.font_size | 14 | Monospace glyph size in pixels. |
| export.font_path | null | Optional path to a monospace font file. |
| export.include_hud | true | Include the export header and playback footer. |
| export.include_audio | true | Mux input audio when FFmpeg is available and the source contains audio. |
| export.crf, export.preset | 18, medium | FFmpeg H.264 quality and speed settings. |
| export.max_duration_seconds | null | Export the full input when unset. |
| export.target_fps | null | Use the input video's reported FPS when unset. |

The other image-processing and viewport settings are included in config.sample.json. In live mode, + and - adjust resolution by renderer.resolution_step (12 by default), within the configured viewport limits. Most processing and rendering settings apply in both live playback and export.

## Project structure

~~~text
pixel-terminal/
├── .gitignore
├── README.md
├── config.py
├── config.sample.json
├── main.py
├── requirements.txt
├── run_windows.ps1
├── assets/
│   └── README.txt
├── engine/
│   ├── __init__.py
│   ├── character_mapper.py
│   ├── color_engine.py
│   ├── frame_processor.py
│   ├── input_handler.py
│   ├── playback_controller.py
│   ├── terminal_renderer.py
│   ├── video_exporter.py
│   └── video_reader.py
└── tests/
    ├── conftest.py
    ├── test_character_mapper.py
    ├── test_color_engine.py
    ├── test_frame_processor.py
    ├── test_playback_and_export.py
    ├── test_scene_profiles.py
    ├── test_terminal_and_input.py
    └── test_video_reader.py
~~~

- main.py parses command-line arguments and runs interactive selection, live playback, or export.
- config.py defines the palettes, color modes, and JSON-backed settings.
- engine/video_reader.py decodes frames and exposes metadata and seeking.
- engine/frame_processor.py resizes and enhances frames.
- engine/character_mapper.py maps luminance and optional edges to characters.
- engine/color_engine.py detects terminal capabilities and encodes color output.
- engine/input_handler.py reads non-blocking keyboard input.
- engine/terminal_renderer.py draws the live viewport and HUD.
- engine/playback_controller.py coordinates decoding, frame processing, controls, and timing.
- engine/video_exporter.py rasterizes character grids and encodes MP4 output.
- tests/ contains unit and integration tests that generate synthetic inputs in temporary directories.

## Testing

Install requirements.txt, then run the suite from the repository root:

~~~powershell
python -m pytest -v
~~~

The tests cover configuration round-tripping, character mapping, color output, image processing, terminal controls, video decoding, playback, and export using synthetic video fixtures.

## Troubleshooting

- Python is not found: install Python 3.10 or newer and confirm it is available with py --version or python --version. Recreate the environment with the appropriate Python launcher.
- A dependency is missing: activate .venv or call its interpreter directly, then run python -m pip install -r requirements.txt.
- A video cannot be opened: check that the file is complete and that its codec is supported by the installed OpenCV build. The filename extension alone does not determine codec support.
- Colors or glyphs look wrong: use Windows Terminal or another ANSI and UTF-8 capable terminal. Run python main.py --check-capabilities; try --color ansi256 or a monochrome mode if truecolor is unreliable.
- The viewport looks too small: enlarge the terminal, leave width and height unset for automatic sizing, or press - to reduce rendering resolution if playback is slow.
- Export fails: ensure the output directory is writable. When FFmpeg is installed, use a build that includes libx264 for H.264 output; try --no-audio to avoid source-audio muxing. Without FFmpeg, OpenCV must provide an MP4 writer.
- Playback is slow: reduce the viewport resolution with -, lower --fps, or use a simpler character palette. The playback controller can drop late frames when configured to do so.

## Limitations

- Decoding depends on the codecs and backends available to OpenCV; support can vary by platform.
- Terminal color depth, Unicode glyph rendering, screen updates, and input behavior vary among terminal applications.
- The native file picker depends on Tk being available. A video path can also be entered directly.
- Audio muxing is available only through the FFmpeg export path and only when the input contains an audio stream.
- Export size and render time depend on the selected grid width, font metrics, frame rate, and video duration.

## License

This repository currently has no LICENSE file and no explicit open-source license. Publishing it does not grant permission to reuse or redistribute the code. Contact the project owner for licensing terms.

## Acknowledgments

PIXEL//TERMINAL uses OpenCV, NumPy, and Pillow. pytest is used for the test suite. FFmpeg is an optional export tool.

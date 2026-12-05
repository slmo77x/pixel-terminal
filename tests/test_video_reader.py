"""Tests for VideoReader: loading, frame extraction, seeking, skipping, and invalid files."""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.video_reader import VideoReader, VideoReaderError


def test_video_loading_and_metadata(sample_video_path: Path) -> None:
    with VideoReader(sample_video_path) as reader:
        meta = reader.metadata
        assert meta.width == 320
        assert meta.height == 240
        assert meta.fps == pytest.approx(24.0, abs=1.0)
        assert meta.frame_count >= 20
        assert meta.duration_seconds > 0.5
        assert meta.filename == "sample_face.mp4"


def test_frame_extraction_and_eof(sample_video_path: Path) -> None:
    with VideoReader(sample_video_path) as reader:
        count = 0
        while True:
            frame = reader.read_frame()
            if frame is None:
                break
            assert frame.shape == (240, 320, 3)
            count += 1
        assert count == reader.metadata.frame_count


def test_seeking_and_skipping(sample_video_path: Path) -> None:
    with VideoReader(sample_video_path) as reader:
        pos = reader.seek_frame(10)
        assert pos == 10
        frame = reader.read_frame()
        assert frame is not None

        skipped = reader.skip_frames(4)
        assert skipped == 4
        assert reader.current_frame_index == 15

        # Clamped rewind to 0
        pos0 = reader.seek_relative_seconds(-99.0)
        assert pos0 == 0


def test_invalid_video_missing_file(tmp_path: Path) -> None:
    with pytest.raises(VideoReaderError):
        VideoReader(tmp_path / "does_not_exist.mp4")


def test_invalid_video_corrupted_file(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not a real video stream 1234567890")
    with pytest.raises(VideoReaderError):
        VideoReader(corrupt)

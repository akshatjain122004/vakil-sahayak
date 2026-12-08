import shutil
import subprocess

import pytest

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")

_CODECS = {"webm": ["-c:a", "libopus"], "mp4": ["-c:a", "aac"], "ogg": ["-c:a", "libopus"], "wav": []}


def make_tone(seconds: float, fmt: str = "wav") -> bytes:
    cmd = ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
           *_CODECS[fmt], "-f", fmt, "-"]
    if fmt == "mp4":  # mp4 can't stream to a pipe without fragmenting
        cmd[-3:-1] = ["-movflags", "frag_keyframe+empty_moov", "-f", "mp4"]
    return subprocess.run(cmd, check=True, capture_output=True).stdout

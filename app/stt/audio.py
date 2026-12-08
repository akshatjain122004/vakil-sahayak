"""Audio helpers built on ffmpeg/ffprobe. Temp files are deleted within the call."""
import io
import os
import subprocess
import tempfile
import wave
from contextlib import contextmanager


class AudioError(Exception):
    pass


class AudioTooLong(AudioError):
    def __init__(self, seconds: float, limit: int):
        super().__init__(f"audio is {seconds:.0f}s, limit is {limit}s")
        self.seconds, self.limit = seconds, limit


@contextmanager
def _tempfile(data: bytes | None = None, suffix: str = ""):
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            if data:
                f.write(data)
        yield path
    finally:
        os.unlink(path)


def audio_duration(data: bytes) -> float:
    with _tempfile(data) as src:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
            capture_output=True, text=True,
        )
    try:
        return float(proc.stdout.strip())
    except ValueError:
        # Some streamed containers (e.g. MediaRecorder webm) have no duration header: decode to find out.
        try:
            wav = normalize_audio(data)
        except AudioError:
            raise AudioError("could not read audio duration") from None
        with wave.open(io.BytesIO(wav)) as w:
            return w.getnframes() / w.getframerate()


def normalize_audio(data: bytes) -> bytes:
    """Any container/codec -> 16 kHz mono 16-bit PCM WAV."""
    with _tempfile(data) as src, _tempfile(suffix=".wav") as dst:
        proc = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", src, "-ar", "16000", "-ac", "1",
             "-c:a", "pcm_s16le", dst],
            capture_output=True,
        )
        if proc.returncode != 0:
            raise AudioError(proc.stderr.decode(errors="replace")[:200])
        with open(dst, "rb") as f:
            return f.read()


def split_wav(wav: bytes, max_seconds: int) -> list[bytes]:
    with wave.open(io.BytesIO(wav)) as w:
        params, rate = w.getparams(), w.getframerate()
        frames_per_chunk = rate * max_seconds
        chunks = []
        while True:
            frames = w.readframes(frames_per_chunk)
            if not frames:
                break
            buf = io.BytesIO()
            with wave.open(buf, "wb") as out:
                out.setparams(params)
                out.writeframes(frames)
            chunks.append(buf.getvalue())
    return chunks or [wav]

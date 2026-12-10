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
    """`seconds` is how much was decoded before stopping, not the full length of the recording."""

    def __init__(self, seconds: float, limit: int):
        super().__init__(f"audio is longer than {limit}s")
        self.seconds, self.limit = seconds, limit


FFMPEG_TIMEOUT = 60  # seconds; decoding ~90 s of audio takes well under one


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=FFMPEG_TIMEOUT, **kw)
    except subprocess.TimeoutExpired:
        raise AudioError("audio took too long to decode") from None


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
        proc = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                    text=True)
    try:
        return float(proc.stdout.strip())
    except ValueError:
        # Some streamed containers (e.g. MediaRecorder webm) have no duration header: decode to find out.
        try:
            wav = normalize_audio(data)
        except AudioError:
            raise AudioError("could not read audio duration") from None
        return wav_seconds(wav)


def wav_seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as w:
        return w.getnframes() / w.getframerate()


def decode_limited(data: bytes, max_seconds: int) -> bytes:
    """Decode to 16 kHz mono WAV, but never more than max_seconds + 1 s of it, and raise AudioTooLong if
    the audio runs past max_seconds. The length comes from the decoded samples, never the container
    header, which may be missing (MediaRecorder webm) or false, and a small upload can hold hours."""
    wav = normalize_audio(data, max_seconds=max_seconds + 1)
    seconds = wav_seconds(wav)
    if seconds > max_seconds:
        raise AudioTooLong(seconds, max_seconds)
    return wav


def normalize_audio(data: bytes, max_seconds: float | None = None) -> bytes:
    """Any container/codec -> 16 kHz mono 16-bit PCM WAV (only the first max_seconds, if given)."""
    limit = ["-t", str(max_seconds)] if max_seconds is not None else []
    with _tempfile(data) as src, _tempfile(suffix=".wav") as dst:
        proc = _run(["ffmpeg", "-loglevel", "error", "-y", "-i", src, *limit, "-ar", "16000", "-ac", "1",
                     "-c:a", "pcm_s16le", dst])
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

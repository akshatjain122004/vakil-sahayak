import subprocess

import pytest

from app.stt.audio import AudioError, AudioTooLong, audio_duration, decode_limited, normalize_audio, split_wav
from tests.stt.conftest import make_tone, needs_ffmpeg

pytestmark = needs_ffmpeg


@pytest.mark.parametrize("fmt", ["webm", "mp4", "ogg"])
def test_normalize_any_container_to_wav(fmt):
    data = make_tone(3, fmt)
    wav = normalize_audio(data)
    assert wav[:4] == b"RIFF"
    assert abs(audio_duration(data) - 3.0) < 0.3
    assert abs(audio_duration(wav) - 3.0) < 0.3


def test_split_wav_into_chunks():
    wav = normalize_audio(make_tone(60))
    chunks = split_wav(wav, 25)
    assert len(chunks) == 3
    assert all(c[:4] == b"RIFF" for c in chunks)
    assert all(audio_duration(c) <= 25.1 for c in chunks)


def test_short_audio_is_one_chunk():
    wav = normalize_audio(make_tone(5))
    assert len(split_wav(wav, 25)) == 1


def test_garbage_audio_raises():
    from app.stt.audio import AudioError
    with pytest.raises(AudioError):
        audio_duration(b"not audio at all")


def _streamed_webm(seconds: int) -> bytes:
    """Opus webm written to a pipe, like MediaRecorder's: no duration header."""
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}",
                           "-c:a", "libopus", "-b:a", "6k", "-f", "webm", "-"], check=True, capture_output=True).stdout


def test_decode_limited_returns_wav_for_a_short_clip():
    wav = decode_limited(make_tone(5, "webm"), max_seconds=90)
    assert wav[:4] == b"RIFF" and abs(audio_duration(wav) - 5.0) < 0.3


def test_decode_limited_stops_early_on_a_long_headerless_clip():
    """A small upload can hold hours of low-bitrate audio: never decode it all into memory."""
    data = _streamed_webm(300)
    with pytest.raises(AudioTooLong) as e:
        decode_limited(data, max_seconds=90)
    assert e.value.limit == 90 and 90 < e.value.seconds <= 91.5  # stopped just past the limit


def test_ffmpeg_timeout_is_an_audio_error(monkeypatch):
    def hang(*a, **kw):
        assert kw.get("timeout"), "ffmpeg must run with a timeout"
        raise subprocess.TimeoutExpired(a[0], kw["timeout"])
    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(AudioError):
        decode_limited(b"anything", max_seconds=90)

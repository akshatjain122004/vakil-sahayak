import pytest

from app.stt.audio import audio_duration, normalize_audio, split_wav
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

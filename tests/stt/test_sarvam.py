import httpx
import pytest
import respx

from app.stt.audio import AudioTooLong
from app.stt.sarvam import SARVAM_URL, SarvamTranscriber, TranscriptionFailed
from tests.stt.conftest import make_tone, needs_ffmpeg

pytestmark = needs_ffmpeg


def _t():
    return SarvamTranscriber("key", "saarika:v2.5", httpx.Client())


@respx.mock
def test_transcribe_short_clip():
    route = respx.post(SARVAM_URL).mock(return_value=httpx.Response(200, json={"transcript": "namaste"}))
    assert _t().transcribe(make_tone(3, "webm")) == "namaste"
    req = route.calls[0].request
    assert req.headers["api-subscription-key"] == "key"
    assert b"saarika:v2.5" in req.content


@respx.mock
def test_long_clip_is_chunked_and_joined():
    texts = iter(["ek", "do", "teen"])
    route = respx.post(SARVAM_URL).mock(side_effect=lambda req: httpx.Response(200, json={"transcript": next(texts)}))
    assert _t().transcribe(make_tone(60)) == "ek do teen"
    assert route.call_count == 3


def test_too_long_raises_before_any_request():
    with respx.mock(assert_all_called=False) as m:
        route = m.post(SARVAM_URL)
        with pytest.raises(AudioTooLong):
            _t().transcribe(make_tone(95), max_seconds=90)
        assert route.call_count == 0


@respx.mock
def test_server_error_raises():
    respx.post(SARVAM_URL).mock(return_value=httpx.Response(500, json={"error": "x"}))
    with pytest.raises(TranscriptionFailed):
        _t().transcribe(make_tone(3))


@respx.mock
def test_network_error_raises():
    respx.post(SARVAM_URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(TranscriptionFailed):
        _t().transcribe(make_tone(3))


def test_garbage_audio_raises_transcription_failed():
    with pytest.raises(TranscriptionFailed):
        _t().transcribe(b"garbage")

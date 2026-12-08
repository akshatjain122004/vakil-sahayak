"""Sarvam speech-to-text (Hinglish/Hindi code-switching). Sync API accepts <=30 s per request."""
import httpx

from app.stt.audio import AudioError, AudioTooLong, audio_duration, normalize_audio, split_wav

SARVAM_URL = "https://api.sarvam.ai/speech-to-text"
CHUNK_SECONDS = 25  # Sarvam sync limit is 30 s (verified 2026-12-09)

__all__ = ["SarvamTranscriber", "TranscriptionFailed", "AudioTooLong", "SARVAM_URL"]


class TranscriptionFailed(Exception):
    pass


class SarvamTranscriber:
    def __init__(self, api_key: str, model: str, http: httpx.Client):
        self.api_key, self.model, self.http = api_key, model, http

    def transcribe(self, data: bytes, max_seconds: int = 90) -> str:
        try:
            seconds = audio_duration(data)
            if seconds > max_seconds:
                raise AudioTooLong(seconds, max_seconds)
            chunks = split_wav(normalize_audio(data), CHUNK_SECONDS)
        except AudioTooLong:
            raise
        except AudioError as e:
            raise TranscriptionFailed(f"unreadable audio: {e}") from e
        return " ".join(t for t in (self._one(c) for c in chunks) if t).strip()

    def _one(self, wav: bytes) -> str:
        try:
            r = self.http.post(
                SARVAM_URL,
                headers={"api-subscription-key": self.api_key},
                files={"file": ("audio.wav", wav, "audio/wav")},
                data={"model": self.model, "language_code": "unknown"},
                timeout=30,
            )
        except httpx.HTTPError as e:
            raise TranscriptionFailed(f"network error: {e}") from e
        if r.status_code != 200:
            raise TranscriptionFailed(f"sarvam HTTP {r.status_code}: {r.text[:200]}")
        return (r.json().get("transcript") or "").strip()

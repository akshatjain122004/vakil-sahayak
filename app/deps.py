"""Overridable dependencies for external services (fakes are injected in tests)."""
from datetime import date
from functools import lru_cache

import httpx
import openai
from fastapi import Depends

from app.cases.source import CaseSource, MockCaseSource
from app.clock import today_ist
from app.config import Settings, get_settings
from app.drafting.llm import FactExtractor, NarrativeWriter
from app.messaging.notifier import Notifier, TelegramChannel
from app.stt.sarvam import SarvamTranscriber


@lru_cache
def _case_source() -> MockCaseSource:
    return MockCaseSource()


def get_case_source() -> CaseSource:
    return _case_source()


@lru_cache
def _openai(api_key: str) -> openai.OpenAI:
    return openai.OpenAI(api_key=api_key or "missing", timeout=60, max_retries=1)


@lru_cache
def _sarvam(api_key: str, model: str) -> SarvamTranscriber:
    return SarvamTranscriber(api_key, model, httpx.Client())


def get_transcriber(settings: Settings = Depends(get_settings)) -> SarvamTranscriber:
    return _sarvam(settings.sarvam_api_key, settings.sarvam_model)


def get_extractor(settings: Settings = Depends(get_settings)) -> FactExtractor:
    return FactExtractor(_openai(settings.openai_api_key), settings.openai_model)


def get_narrative_writer(settings: Settings = Depends(get_settings)) -> NarrativeWriter:
    return NarrativeWriter(_openai(settings.openai_api_key), settings.openai_model)


@lru_cache
def _telegram(token: str) -> TelegramChannel:
    return TelegramChannel(token, httpx.Client())


def get_notifier(settings: Settings = Depends(get_settings)) -> Notifier:
    return Notifier(_telegram(settings.telegram_bot_token) if settings.telegram_bot_token else None)


def get_today() -> date:
    """Today in IST. A dependency so tests can pin the date."""
    return today_ist()

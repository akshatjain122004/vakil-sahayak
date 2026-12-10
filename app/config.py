from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./dev.db"
    openai_api_key: str = ""
    openai_model: str = ""
    sarvam_api_key: str = ""
    sarvam_model: str = "saarika:v2.5"
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    telegram_webhook_secret: str = ""
    jobs_secret: str = ""
    secret_key: str = "dev-only-change-me"
    public_base_url: str = "http://localhost:8000"
    global_daily_cap: int = 300
    ws_daily_stt: int = 10
    ws_daily_llm: int = 20
    ws_new_per_hour: int = 20  # new workspaces per IP per hour (each seeds 31 rows)
    max_audio_seconds: int = 90
    assumed_transit_days: int = 7
    cookie_secure: bool = False

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure or self.public_base_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()

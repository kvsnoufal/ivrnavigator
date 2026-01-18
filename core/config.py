from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    # OpenAI
    openai_api_key: str | None
    openai_base_url: str | None
    openai_model: str

    # Azure Speech
    azure_speech_key: str | None
    azure_speech_endpoint: str | None
    azure_recognition_language: str
    azure_recognition_languages: tuple[str, ...]
    azure_voice: str
    azure_stt_end_silence_timeout_ms: int

    # Telegram
    telegram_bot_token: str | None
    telegram_chat_id: str | None

    log_level: str

    @staticmethod
    def from_env() -> "Settings":
        # Load local .env if present so running `uvicorn ...` works without manually exporting vars.
        # Does not override already-exported environment variables.
        load_dotenv(override=False)
        azure_recognition_language = os.getenv("AZURE_SPEECH_RECOGNITION_LANGUAGE") or "en-US"
        langs_raw = os.getenv("AZURE_SPEECH_RECOGNITION_LANGUAGES") or ""
        langs = tuple([s.strip() for s in langs_raw.split(",") if s.strip()]) or (azure_recognition_language,)

        return Settings(
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            openai_base_url=os.getenv("OPENAI_BASE_URL"),
            openai_model=os.getenv("OPENAI_MODEL") or os.getenv("OPENAI_CHAT_MODEL_ID") or "gpt-5",
            azure_speech_key=os.getenv("AZURE_SPEECH_KEY"),
            azure_speech_endpoint=os.getenv("AZURE_SPEECH_ENDPOINT"),
            azure_recognition_language=azure_recognition_language,
            azure_recognition_languages=langs,
            azure_voice=os.getenv("AZURE_SPEECH_VOICE") or "en-US-JennyNeural",
            azure_stt_end_silence_timeout_ms=int(os.getenv("AZURE_STT_END_SILENCE_TIMEOUT_MS") or "2200"),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN"),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
            log_level=os.getenv("VOICEPLAY_LOG_LEVEL") or "INFO",
        )



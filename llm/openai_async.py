from __future__ import annotations

from openai import AsyncOpenAI

from voiceplay.core.config import Settings


# def get_async_openai_client(settings: Settings) -> AsyncOpenAI:
#     if not settings.openai_api_key:
#         raise RuntimeError("Missing OPENAI_API_KEY")
#     return AsyncOpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)



def get_async_openai_client(settings: Settings) -> AsyncOpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("Missing OPENAI_API_KEY")
    return AsyncOpenAI(api_key=settings.openai_api_key)
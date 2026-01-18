from __future__ import annotations

import logging

import httpx

from voiceplay.core.config import Settings

logger = logging.getLogger("voiceplay.telegram")


async def notify_telegram(*, settings: Settings, message: str) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")

    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    payload = {"chat_id": settings.telegram_chat_id, "text": message}

    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.post(url, json=payload)
        if r.status_code >= 400:
            raise RuntimeError(f"Telegram error {r.status_code}: {r.text}")
        logger.info("telegram notified")



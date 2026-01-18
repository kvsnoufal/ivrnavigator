from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Optional

from fastapi import WebSocket

from voiceplay.core.config import Settings
from voiceplay.speech.azure_tts import AzureStreamingTTS, wav_bytes_to_base64
from voiceplay.tools.telegram import notify_telegram


class ToolRuntime:
    """
    Deterministic tool layer. Agents can only act through these methods.
    """

    def __init__(self, *, settings: Settings, ws: WebSocket) -> None:
        self.settings = settings
        self.ws = ws
        self._tts: Optional[AzureStreamingTTS] = None

    def bind_tts(self, tts: AzureStreamingTTS) -> None:
        self._tts = tts

    async def speak(self, text: str) -> None:
        await self.ws.send_text(json.dumps({"type": "tool_speak", "text": text}))
        if not self._tts:
            raise RuntimeError("TTS not bound")
        t0 = time.perf_counter()
        wav = await self._tts.speak(text)
        tts_ms = int((time.perf_counter() - t0) * 1000)
        b64 = wav_bytes_to_base64(wav)
        await self.ws.send_text(json.dumps({"type": "perf", "stage": "tts", "tts_ms": tts_ms, "audio_bytes": len(wav)}))
        await self.ws.send_text(json.dumps({"type": "tts_audio", "format": "wav", "audio_b64": b64}))

    async def wait(self, seconds: float) -> None:
        await self.ws.send_text(json.dumps({"type": "tool_wait", "seconds": seconds}))
        await asyncio.sleep(max(0.0, seconds))

    async def get_secret(self, key: str) -> str:
        # MVP: pull from env. In production, replace with OS keychain / vault / user prompt.
        k = key.upper()
        # Accept either the direct key name (e.g. CUSTOMER_CARD) or SECRET_<KEY>.
        value = os.getenv(k)
        if value is None:
            value = os.getenv(f"SECRET_{k}")
        if value is None:
            raise RuntimeError(f"Missing secret in env: {k} (or SECRET_{k})")
        return value

    async def speak_secret(self, key: str) -> None:
        """
        Speak a secret (e.g. card number) WITHOUT leaking it to websocket text logs.
        """
        secret = await self.get_secret(key)
        # If this is a PIN, speak digit-by-digit to reduce mishearing.
        normalized_key = key.upper().strip()
        if "PIN" in normalized_key:
            digits_only = "".join(ch for ch in secret if ch.isdigit())
            if digits_only:
                secret = " ".join(digits_only)
        # Avoid emitting the secret in UI logs; only emit that we spoke a secret key.
        await self.ws.send_text(json.dumps({"type": "tool_speak_secret", "secret_key": key}))
        if not self._tts:
            raise RuntimeError("TTS not bound")
        t0 = time.perf_counter()
        wav = await self._tts.speak(secret)
        tts_ms = int((time.perf_counter() - t0) * 1000)
        b64 = wav_bytes_to_base64(wav)
        await self.ws.send_text(
            json.dumps(
                {
                    "type": "perf",
                    "stage": "tts",
                    "tts_ms": tts_ms,
                    "audio_bytes": len(wav),
                    "secret_key": key,
                }
            )
        )
        await self.ws.send_text(json.dumps({"type": "tts_audio", "format": "wav", "audio_b64": b64}))

    async def notify_telegram(self, message: str) -> None:
        await notify_telegram(settings=self.settings, message=message)
        await self.ws.send_text(json.dumps({"type": "tool_notify_telegram", "message": message}))

    async def handoff_script(self) -> None:
        # A short default phrase to buy time when a human picks up.
        await self.speak("Hello. I'm a personal assistant calling on behalf of Noufal. Could you hold while he joins the call. Thank you.")

    async def stop_agent(self) -> None:
        await self.ws.send_text(json.dumps({"type": "tool_stop_agent"}))



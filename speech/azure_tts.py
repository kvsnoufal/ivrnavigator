from __future__ import annotations

import asyncio
import base64
import logging
from typing import Optional

from voiceplay.core.config import Settings

logger = logging.getLogger("voiceplay.azure_tts")


class AzureStreamingTTS:
    """
    Minimal TTS wrapper:
    - speak(text) returns WAV (RIFF) bytes (16kHz 16-bit mono)
    - interrupt() cancels current synthesis quickly

    Notes:
    - This is intentionally conservative (non-streaming) to keep the browser client simple.
      You can extend it to true chunked streaming via Azure's synthesizing events later.
    """

    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings
        self._speechsdk = None
        self._synthesizer = None
        self._lock = asyncio.Lock()

    async def _ensure(self) -> None:
        if self._synthesizer:
            return
        if not self.settings.azure_speech_key or not self.settings.azure_speech_endpoint:
            raise RuntimeError("Missing AZURE_SPEECH_KEY or AZURE_SPEECH_ENDPOINT")
        import azure.cognitiveservices.speech as speechsdk  # type: ignore

        self._speechsdk = speechsdk
        speech_config = speechsdk.SpeechConfig(
            subscription=self.settings.azure_speech_key,
            endpoint=self.settings.azure_speech_endpoint,
        )
        speech_config.speech_synthesis_voice_name = self.settings.azure_voice
        speech_config.set_speech_synthesis_output_format(
            speechsdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm
        )

        # audio_config=None => audio returned in result.audio_data (no speaker playback).
        self._synthesizer = speechsdk.SpeechSynthesizer(speech_config=speech_config, audio_config=None)

    async def speak(self, text: str) -> bytes:
        async with self._lock:
            await self._ensure()
            assert self._synthesizer is not None
            speechsdk = self._speechsdk

            def _do() -> bytes:
                result = self._synthesizer.speak_text_async(text).get()
                if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
                    return bytes(result.audio_data)
                if result.reason == speechsdk.ResultReason.Canceled:
                    details = result.cancellation_details
                    raise RuntimeError(f"TTS canceled: {details.reason} {details.error_details}")
                raise RuntimeError(f"Unexpected TTS result: {result.reason}")

            return await asyncio.to_thread(_do)

    async def interrupt(self) -> None:
        async with self._lock:
            if not self._synthesizer:
                return
            try:
                await asyncio.to_thread(lambda: self._synthesizer.stop_speaking_async().get())
            except Exception:
                logger.exception("failed to stop_speaking")

    async def aclose(self) -> None:
        # Nothing explicit to dispose in the Python SDK; keep for symmetry.
        self._synthesizer = None


def wav_bytes_to_base64(wav_bytes: bytes) -> str:
    return base64.b64encode(wav_bytes).decode("ascii")



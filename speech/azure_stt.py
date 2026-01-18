from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable, Optional

from voiceplay.core.config import Settings

logger = logging.getLogger("voiceplay.azure_stt")

OnTranscript = Callable[[str], Awaitable[None]]


class AzureStreamingSTT:
    """
    Streaming STT that accepts 16kHz 16-bit mono PCM frames via push stream.
    Emits partial + final transcripts via async callbacks.
    """

    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings
        self._loop: Optional[asyncio.AbstractEventLoop] = None

        self._speechsdk = None
        self._push_stream = None
        self._recognizer = None
        self._auto_detect_enabled: bool = False

        self._on_partial: Optional[OnTranscript] = None
        self._on_final: Optional[OnTranscript] = None
        self._sample_rate_hz: int = 16000

    async def start(
        self,
        *,
        on_partial: OnTranscript,
        on_final: OnTranscript,
        sample_rate_hz: int = 16000,
    ) -> None:
        if not self.settings.azure_speech_key or not self.settings.azure_speech_endpoint:
            raise RuntimeError("Missing AZURE_SPEECH_KEY or AZURE_SPEECH_ENDPOINT")

        import azure.cognitiveservices.speech as speechsdk  # type: ignore

        self._speechsdk = speechsdk
        self._loop = asyncio.get_running_loop()
        self._on_partial = on_partial
        self._on_final = on_final
        self._sample_rate_hz = int(sample_rate_hz)

        speech_config = speechsdk.SpeechConfig(
            subscription=self.settings.azure_speech_key,
            endpoint=self.settings.azure_speech_endpoint,
        )
        langs = list(self.settings.azure_recognition_languages or ())
        if not langs:
            langs = [self.settings.azure_recognition_language]
        if len(langs) == 1:
            speech_config.speech_recognition_language = langs[0]
        self._auto_detect_enabled = len(langs) > 1
        logger.info("Azure STT languages=%s auto_detect=%s", langs, self._auto_detect_enabled)
        # Reduce "split finals" caused by tiny pauses in IVR prompts (e.g. "please say ...").
        # Larger values reduce premature finalization; too large makes the system feel sluggish.
        try:
            speech_config.set_property(
                speechsdk.PropertyId.SpeechServiceConnection_EndSilenceTimeoutMs,
                str(self.settings.azure_stt_end_silence_timeout_ms),
            )
        except Exception:
            logger.exception("failed to set EndSilenceTimeoutMs")

        fmt = speechsdk.audio.AudioStreamFormat(
            samples_per_second=self._sample_rate_hz,
            bits_per_sample=16,
            channels=1,
        )
        self._push_stream = speechsdk.audio.PushAudioInputStream(stream_format=fmt)
        audio_config = speechsdk.audio.AudioConfig(stream=self._push_stream)
        if len(langs) > 1:
            auto_lang = speechsdk.languageconfig.AutoDetectSourceLanguageConfig.fromLanguages(langs)
            self._recognizer = speechsdk.SpeechRecognizer(
                speech_config=speech_config,
                auto_detect_source_language_config=auto_lang,
                audio_config=audio_config,
            )
        else:
            self._recognizer = speechsdk.SpeechRecognizer(speech_config=speech_config, audio_config=audio_config)

        def recognizing_cb(evt) -> None:
            try:
                text = (evt.result.text or "").strip()
                if not text or not self._on_partial or not self._loop:
                    return
                self._loop.call_soon_threadsafe(asyncio.create_task, self._on_partial(text))
            except Exception:
                logger.exception("recognizing_cb failed")

        def recognized_cb(evt) -> None:
            try:
                if evt.result.reason != speechsdk.ResultReason.RecognizedSpeech:
                    return
                if self._auto_detect_enabled:
                    try:
                        detected = evt.result.properties.get(
                            speechsdk.PropertyId.SpeechServiceConnection_AutoDetectSourceLanguageResult
                        )
                        if detected:
                            logger.debug("Azure STT detected_language=%s", detected)
                    except Exception:
                        pass
                text = (evt.result.text or "").strip()
                if not text or not self._on_final or not self._loop:
                    return
                self._loop.call_soon_threadsafe(asyncio.create_task, self._on_final(text))
            except Exception:
                logger.exception("recognized_cb failed")

        self._recognizer.recognizing.connect(recognizing_cb)
        self._recognizer.recognized.connect(recognized_cb)

        # Azure SDK uses its own threads; start is blocking on .get().
        await asyncio.to_thread(lambda: self._recognizer.start_continuous_recognition_async().get())

    async def push_audio(self, pcm16le: bytes) -> None:
        if not self._push_stream:
            return
        await asyncio.to_thread(lambda: self._push_stream.write(pcm16le))

    async def aclose(self) -> None:
        if self._recognizer:
            try:
                await asyncio.to_thread(lambda: self._recognizer.stop_continuous_recognition_async().get())
            except Exception:
                pass
        if self._push_stream:
            try:
                await asyncio.to_thread(lambda: self._push_stream.close())
            except Exception:
                pass



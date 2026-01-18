from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Optional

from fastapi import WebSocket

from voiceplay.core.config import Settings
from voiceplay.speech.azure_stt import AzureStreamingSTT
from voiceplay.speech.azure_tts import AzureStreamingTTS
from voiceplay.agents.conductor import Conductor, execute_plan
from voiceplay.tools.tools import ToolRuntime

logger = logging.getLogger("voiceplay.session")


class CallSession:
    """
    A single live call session bound to one WebSocket connection.

    Responsibilities:
    - ingest mic PCM frames from the browser
    - run streaming STT
    - run an LLM orchestrator that calls deterministic tools
    - stream TTS audio back (or at least emit events for now)
    - support barge-in (cancel TTS when partial speech is detected)
    """

    def __init__(self, *, settings: Settings, ws: WebSocket) -> None:
        self.settings = settings
        self.ws = ws

        self._audio_q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=256)
        self._closed = False

        self._stt: Optional[AzureStreamingSTT] = None
        self._tts: Optional[AzureStreamingTTS] = None
        self._tools = ToolRuntime(settings=settings, ws=ws)
        self._conductor: Optional[Conductor] = None
        try:
            self._conductor = Conductor(settings=settings)
        except Exception as e:
            # Don't crash the WS connection at construction time; report later.
            logger.warning("Conductor disabled: %s", e)
        self._client_sample_rate_hz: Optional[int] = None
        self._client_started = asyncio.Event()
        self._muted = False

        # Perf + backlog control
        self._utt_first_partial_at: Optional[float] = None
        self._pending_final_at: Optional[float] = None
        self._pending_stt_ms: Optional[int] = None
        self._agent_lock = asyncio.Lock()
        self._pending_transcript: Optional[str] = None
        self._agent_task: Optional[asyncio.Task[None]] = None

    async def _emit_perf(self, **fields: Any) -> None:
        try:
            await self.ws.send_text(json.dumps({"type": "perf", **fields}))
        except Exception:
            # best-effort only
            pass

    async def aclose(self) -> None:
        self._closed = True
        if self._stt:
            await self._stt.aclose()
        if self._tts:
            await self._tts.aclose()

    async def on_audio_chunk(self, chunk: bytes) -> None:
        if self._closed:
            return
        try:
            self._audio_q.put_nowait(chunk)
        except asyncio.QueueFull:
            # Drop audio if the client is sending faster than we can process.
            logger.warning("audio queue full; dropping chunk")

    async def on_control(self, payload: dict[str, Any]) -> None:
        msg_type = payload.get("type")
        if msg_type == "interrupt_tts":
            if self._tts:
                await self._tts.interrupt()
            await self.ws.send_text(json.dumps({"type": "tts_interrupted"}))
            return

        if msg_type == "client_started":
            sr = payload.get("sample_rate")
            if isinstance(sr, int) and sr > 0:
                self._client_sample_rate_hz = sr
            self._client_started.set()
            await self.ws.send_text(json.dumps({"type": "ack", "ack": msg_type, "sample_rate": self._client_sample_rate_hz}))
            return

        if msg_type == "client_stopped":
            await self.ws.send_text(json.dumps({"type": "ack", "ack": msg_type}))
            return

        await self.ws.send_text(json.dumps({"type": "unknown_control", "payload": payload}))

    async def run(self) -> None:
        """
        Main loop:
        - wire STT callbacks
        - forward mic audio into STT push stream
        - on final transcripts, trigger agent step
        """
        self._tts = AzureStreamingTTS(settings=self.settings)
        self._tools.bind_tts(self._tts)
        self._stt = AzureStreamingSTT(settings=self.settings)

        async def on_partial(text: str) -> None:
            await self.ws.send_text(json.dumps({"type": "stt_partial", "text": text}))
            # Barge-in: if user starts speaking while we're talking, cut off TTS.
            if text.strip():
                if self._utt_first_partial_at is None:
                    self._utt_first_partial_at = time.perf_counter()
                await self._tts.interrupt()

        async def drain_agent_queue() -> None:
            async with self._agent_lock:
                while True:
                    text = self._pending_transcript
                    final_at = self._pending_final_at
                    stt_ms = self._pending_stt_ms
                    self._pending_transcript = None
                    self._pending_final_at = None
                    self._pending_stt_ms = None
                    if not text:
                        return
                    if self._muted:
                        return

                    queue_ms: Optional[int] = None
                    if final_at is not None:
                        queue_ms = int((time.perf_counter() - final_at) * 1000)
                    await self._emit_perf(stage="ingest", stt_ms=stt_ms, queue_ms=queue_ms)

                    if not self._conductor:
                        await self.ws.send_text(
                            json.dumps(
                                {
                                    "type": "error",
                                    "message": "LLM not configured (missing OPENAI_API_KEY / model).",
                                }
                            )
                        )
                        return

                    t0 = time.perf_counter()
                    plan = await self._conductor.step(transcript=text)
                    llm_ms = int((time.perf_counter() - t0) * 1000)
                    await self._emit_perf(stage="llm", llm_ms=llm_ms, model=self.settings.openai_model)

                    await self.ws.send_text(
                        json.dumps({"type": "agent_plan", "actions": [a.model_dump() for a in plan.actions]})
                    )
                    t1 = time.perf_counter()
                    await execute_plan(tools=self._tools, plan=plan)
                    exec_ms = int((time.perf_counter() - t1) * 1000)
                    await self._emit_perf(stage="plan_exec", exec_ms=exec_ms)

                    if any(a.tool == "stop_agent" for a in plan.actions):
                        self._muted = True

        async def on_final(text: str) -> None:
            await self.ws.send_text(json.dumps({"type": "stt_final", "text": text}))
            if not text.strip():
                return
            final_at = time.perf_counter()
            stt_ms: Optional[int] = None
            if self._utt_first_partial_at is not None:
                stt_ms = int((final_at - self._utt_first_partial_at) * 1000)
            self._utt_first_partial_at = None
            # Keep only the latest final transcript to avoid LLM backlog.
            self._pending_transcript = text
            self._pending_final_at = final_at
            self._pending_stt_ms = stt_ms
            if not self._agent_task or self._agent_task.done():
                self._agent_task = asyncio.create_task(drain_agent_queue())

        await self.ws.send_text(json.dumps({"type": "waiting_for_client_start"}))
        await self._client_started.wait()

        try:
            await self._stt.start(
                on_partial=on_partial,
                on_final=on_final,
                sample_rate_hz=self._client_sample_rate_hz or 16000,
            )
            await self.ws.send_text(json.dumps({"type": "stt_ready"}))
        except Exception as e:
            await self.ws.send_text(json.dumps({"type": "error", "message": str(e)}))
            # Keep the socket alive; client can fix env and reconnect.
            return

        while not self._closed:
            chunk = await self._audio_q.get()
            await self._stt.push_audio(chunk)



from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from voiceplay.core.config import Settings
from voiceplay.core.session import CallSession

logger = logging.getLogger("voiceplay.ws")

router = APIRouter()


@router.websocket("/ws/audio")
async def ws_audio(ws: WebSocket) -> None:
    await ws.accept()
    settings = Settings.from_env()
    session = CallSession(settings=settings, ws=ws)

    await ws.send_text(json.dumps({"type": "server_ready"}))

    runner: Optional[asyncio.Task[None]] = None
    try:
        runner = asyncio.create_task(session.run())

        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                raise WebSocketDisconnect

            if msg["type"] == "websocket.receive":
                if "bytes" in msg and msg["bytes"] is not None:
                    await session.on_audio_chunk(msg["bytes"])
                elif "text" in msg and msg["text"] is not None:
                    try:
                        payload = json.loads(msg["text"])
                    except json.JSONDecodeError:
                        await ws.send_text(json.dumps({"type": "error", "message": "invalid_json"}))
                        continue
                    await session.on_control(payload)
    except WebSocketDisconnect:
        logger.info("client disconnected")
    except Exception as e:
        logger.exception("ws_audio crashed: %s", e)
        try:
            await ws.send_text(json.dumps({"type": "error", "message": str(e)}))
        except Exception:
            pass
    finally:
        if runner:
            runner.cancel()
        await session.aclose()



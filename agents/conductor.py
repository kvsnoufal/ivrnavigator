from __future__ import annotations

import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field

from voiceplay.core.config import Settings
from voiceplay.llm.openai_async import get_async_openai_client
from voiceplay.tools.tools import ToolRuntime

logger = logging.getLogger("voiceplay.conductor")


class ToolAction(BaseModel):
    tool: Literal[
        "speak",
        "speak_secret",
        "wait",
        "notify_telegram",
        "handoff_script",
        "stop_agent",
    ]
    text: Optional[str] = None
    seconds: Optional[float] = None
    message: Optional[str] = None
    secret_key: Optional[str] = None


class Plan(BaseModel):
    actions: list[ToolAction] = Field(default_factory=list)


SYSTEM_PROMPT = """You are the Conductor for a real-time voice automation agent calling a bank.

You ONLY act by returning a JSON plan (structured output) containing a list of tool actions.
Follow these rules:
- Be concise. Prefer silence (no actions) over unnecessary speech.
- Never reveal or invent sensitive data.
- Avoid `wait(...)` unless it is truly necessary:
  - Only use `wait` when you believe it's HOLD MUSIC / "please stay on the line" / dead-air and you want to check again soon.
  - Do NOT use `wait` as a generic pause after hearing an IVR prompt.
  - Prefer returning no actions instead of waiting.
  - If you do use `wait`, keep it short (1–2 seconds).
- Default behavior: return NO ACTIONS unless the transcript is clearly a DIRECT QUESTION or DIRECT INSTRUCTION to the caller.
  - NEVER speak during long IVR narration/menus (e.g. "I can help you with...", "welcome to...", lists of services, marketing, explanations).
  - Only speak when the system is explicitly asking the caller to respond now.
  - If unsure whether it's a question/instruction, return no actions.
- If you suspect a HUMAN agent answered, immediately do:
  1) handoff_script
  2) notify_telegram (brief message)
  3) stop_agent
- If you are in an IVR/menu, you may choose speak 
- If the other side is talking, choose no actions.

CRITICAL:
- The caller's intent is: refund for a credit card transaction.
 - If the IVR asks for "customer ID" or "card number" or says "please enter your card number", you MUST provide it using:
  - speak_secret with secret_key="CUSTOMER_CARD"
   Speak digits clearly; group as 4-4-4-4 if it's a 16-digit card.
 - If the IVR asks for a "PIN" / "card PIN" / "OTP" / "passcode", you MUST provide it using:
  - speak_secret with secret_key="CUSTOMER_CARD_PIN"
   Speak the PIN digit-by-digit (e.g. "1 2 3 4"), not as a single number.
- If the transcript looks like junk/unclear , prefer no actions.
"""


class Conductor:
    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings
        self._client = get_async_openai_client(settings)

    async def step(self, *, transcript: str) -> Plan:
        # Keep context minimal for MVP; we can add scratchpad/memory later.
        completion = await self._client.beta.chat.completions.parse(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": transcript},
            ],
            response_format=Plan,
        )
        plan = completion.choices[0].message.parsed
        return plan or Plan()


async def execute_plan(*, tools: ToolRuntime, plan: Plan) -> None:
    for a in plan.actions:
        if a.tool == "speak":
            await tools.speak(a.text or "")
        elif a.tool == "speak_secret":
            await tools.speak_secret(a.secret_key or "")
        elif a.tool == "wait":
            await tools.wait(float(a.seconds or 0.0))
        elif a.tool == "notify_telegram":
            await tools.notify_telegram(a.message or "")
        elif a.tool == "handoff_script":
            await tools.handoff_script()
        elif a.tool == "stop_agent":
            await tools.stop_agent()


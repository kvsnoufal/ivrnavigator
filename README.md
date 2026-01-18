# IVR Navigator (voiceplay)
Real-time voice “IVR navigator”: stream microphone audio from a browser to a backend, transcribe via **Azure STT**, decide actions via an **LLM agent (Conductor)**, and respond via **Azure TTS** (plus optional **Telegram notifications**).

## Agent ↔ tools (contract)

```mermaid
flowchart TB
  Conductor["Conductor (`agents/conductor.py`)\nOpenAI structured output: Plan{actions[]}"]
  Execute["execute_plan(tools, plan)"]
  TR["ToolRuntime (`tools/tools.py`)"]

  Speak["speak(text)\n- emits tool_speak\n- Azure TTS -> tts_audio(wav,b64)"]
  SpeakSecret["speak_secret(secret_key)\n- reads env secret\n- does NOT leak secret in WS text logs\n- Azure TTS -> tts_audio"]
  Wait["wait(seconds)"]
  Notify["notify_telegram(message)"]
  Handoff["handoff_script()"]
  Stop["stop_agent()"]

  Conductor --> Execute --> TR
  TR --> Speak
  TR --> SpeakSecret
  TR --> Wait
  TR --> Notify
  TR --> Handoff
  TR --> Stop
```

## Architecture (components + interactions)

```mermaid
flowchart LR
  subgraph Browser["Browser UI (`app/main.py`)"]
    Mic["Mic capture (PCM16)"]
    UI["Timeline + debug UI"]
    Spk["Audio playback (WAV)"]
  end

  subgraph API["FastAPI (`app/ws.py`)"]
    WS["WebSocket `/ws/audio`"]
  end

  subgraph Session["Session (`core/session.py`)"]
    CS["CallSession (per WS connection)"]
    AQ["Audio queue"]
  end

  subgraph Speech["Speech"]
    STT["AzureStreamingSTT (`speech/azure_stt.py`)"]
    TTS["AzureStreamingTTS (`speech/azure_tts.py`)"]
  end

  subgraph Agent["Agent"]
    Conductor["Conductor (OpenAI) (`agents/conductor.py`)"]
  end

  subgraph Tools["Deterministic tools (`tools/tools.py`)"]
    TR["ToolRuntime"]
    TG["Telegram (`tools/telegram.py`)"]
  end

  Mic -- "binary audio frames" --> WS --> CS --> AQ --> STT
  STT -- "partial/final transcripts" --> CS -- "events (stt_*) JSON" --> WS --> UI
  CS -- "final transcript" --> Conductor -- "Plan (JSON actions)" --> CS --> TR
  TR -- "speak()/speak_secret()" --> TTS -- "WAV bytes" --> TR -- "tts_audio (b64)" --> WS --> Spk
  TR -- "notify_telegram()" --> TG
  STT -- "partial detected" --> CS -- "barge-in interrupt" --> TTS
```

## Key files
- **Web app + WS**: `app/main.py`, `app/ws.py`
- **Session orchestration**: `core/session.py`
- **Agent**: `agents/conductor.py` (returns a JSON plan of tool actions)
- **Tools**: `tools/tools.py`, `tools/telegram.py`
- **Speech**: `speech/azure_stt.py`, `speech/azure_tts.py`
- **Config**: `core/config.py` (loads env / `.env`)

## Environment variables (runtime)
- **OpenAI**: `OPENAI_API_KEY`, `OPENAI_MODEL` (default: `gpt-5`)
- **Azure Speech**: `AZURE_SPEECH_KEY`, `AZURE_SPEECH_ENDPOINT`, `AZURE_SPEECH_VOICE` (optional), `AZURE_STT_END_SILENCE_TIMEOUT_MS` (optional)
- **Telegram (optional)**: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- **Secrets spoken by agent tools** (examples): `CUSTOMER_CARD`, `CUSTOMER_CARD_PIN` (or `SECRET_CUSTOMER_CARD`, `SECRET_CUSTOMER_CARD_PIN`)



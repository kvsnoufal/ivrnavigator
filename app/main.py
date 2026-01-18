from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from voiceplay.app.ws import router as ws_router
from voiceplay.core.config import Settings
from voiceplay.core.logging_setup import setup_logging


settings = Settings.from_env()
setup_logging(settings.log_level)

app = FastAPI(title="voiceplay", version="0.1.0")
app.include_router(ws_router)


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    # Minimal thin client (no framework).
    html = """
<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <title>Anti-IVR</title>
    <style>
      body { font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial; margin: 24px; }
      .row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
      button { padding: 10px 12px; border-radius: 10px; border: 1px solid #ddd; background: #fff; cursor: pointer; }
      button.primary { background: #111827; color: #fff; border-color: #111827; }
      pre { background: #0b1020; color: #e5e7eb; padding: 12px; border-radius: 12px; overflow: auto; max-height: 55vh; }
      .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; background: #eef2ff; color: #3730a3; font-size: 12px; }
      .pill.gray { background: #f3f4f6; color: #111827; border: 1px solid #e5e7eb; }
      .pill.green { background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }
      .pill.red { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }
      .layout { display: grid; grid-template-columns: 1fr; gap: 16px; margin-top: 16px; }
      .panel { border: 1px solid #e5e7eb; border-radius: 14px; background: #fff; }
      .panelHead { padding: 12px 12px; border-bottom: 1px solid #e5e7eb; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
      .panelTitle { font-weight: 600; color: #111827; }
      .panelBody { padding: 12px; }
      #timelineScroll { height: 56vh; overflow: auto; background: linear-gradient(#fff, #fff); }
      .activity { padding: 10px 12px; border-top: 1px solid #e5e7eb; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; background: #fafafa; }
      .actPill { font-size: 12px; padding: 4px 10px; border-radius: 999px; border: 1px solid #e5e7eb; background: #fff; color: #111827; }
      .actPill.good { border-color: #a7f3d0; background: #ecfdf5; color: #065f46; }
      .actPill.warn { border-color: #fed7aa; background: #fff7ed; color: #9a3412; }
      .actPill.bad { border-color: #fecaca; background: #fef2f2; color: #991b1b; }
      .msgRow { display: flex; margin: 10px 0; }
      .msgRow.left { justify-content: flex-start; }
      .msgRow.right { justify-content: flex-end; }
      .bubble { max-width: min(760px, 92%); border-radius: 16px; padding: 10px 12px; border: 1px solid #e5e7eb; }
      .bubble.remote { background: #f8fafc; }
      .bubble.agent { background: #111827; color: #f9fafb; border-color: #111827; }
      .bubble.system { background: #fff7ed; border-color: #fed7aa; color: #9a3412; }
      .bubble .meta { display: flex; gap: 8px; align-items: center; margin-bottom: 6px; font-size: 12px; opacity: 0.85; }
      .bubble .text { white-space: pre-wrap; line-height: 1.35; }
      .bubble.partial { border-style: dashed; }
      .actions { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 8px; }
      .chip { font-size: 12px; padding: 3px 8px; border-radius: 999px; border: 1px solid rgba(229,231,235,0.8); background: rgba(255,255,255,0.08); }
      .bubble.remote .chip { background: #fff; }
      .bubble.system .chip { background: #fff; }
    </style>
  </head>
  <body>
    <h2>IVR Navigator <span class="pill">local</span></h2>
    <div class="row">
      <button id="btnConnect" class="primary">Connect</button>
      <button id="btnStart">Start Mic</button>
      <button id="btnStop">Stop Mic</button>
      <button id="btnInterrupt">Interrupt TTS</button>
      <button id="btnToggleDebug">Show Debug Log</button>
      <span id="connPill" class="pill gray">WS: disconnected</span>
      <span id="micPill" class="pill gray">Mic: off</span>
    </div>

    <div class="layout">
      <div class="panel">
        <div class="panelHead">
          <div class="panelTitle">Conversation timeline</div>
          <div style="display:flex; gap: 8px; align-items:center;">
            <span id="modelPill" class="pill gray">Model: —</span>
            <button id="btnClearTimeline">Clear</button>
          </div>
        </div>
        <div class="panelBody" style="padding:0;">
          <div id="timelineScroll">
            <div id="timeline" class="panelBody"></div>
          </div>
        </div>
        <div id="activity" class="activity"></div>
      </div>
    </div>

    <div id="debugPanel" style="display:none; margin-top: 12px;">
      <p style="margin: 8px 0;">Transcript + events (debug):</p>
      <pre id="log"></pre>
    </div>
    <script>
      const logEl = document.getElementById("log");
      const debugPanelEl = document.getElementById("debugPanel");
      const btnToggleDebugEl = document.getElementById("btnToggleDebug");
      const connPillEl = document.getElementById("connPill");
      const micPillEl = document.getElementById("micPill");
      const modelPillEl = document.getElementById("modelPill");
      const timelineEl = document.getElementById("timeline");
      const timelineScrollEl = document.getElementById("timelineScroll");
      const btnClearTimelineEl = document.getElementById("btnClearTimeline");
      const activityEl = document.getElementById("activity");

      function setDebugVisible(isVisible) {
        debugPanelEl.style.display = isVisible ? "block" : "none";
        btnToggleDebugEl.textContent = isVisible ? "Hide Debug Log" : "Show Debug Log";
        try { localStorage.setItem("voiceplay_debug_visible", isVisible ? "1" : "0"); } catch {}
      }

      // Default hidden; restore previous choice if available.
      try {
        const saved = localStorage.getItem("voiceplay_debug_visible");
        setDebugVisible(saved === "1");
      } catch {
        setDebugVisible(false);
      }

      btnToggleDebugEl.onclick = () => {
        const isVisible = debugPanelEl.style.display !== "none";
        setDebugVisible(!isVisible);
      };

      function log(msg) {
        logEl.textContent += msg + "\\n";
        logEl.scrollTop = logEl.scrollHeight;
      }

      function nowTs() {
        return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
      }

      function scrollTimelineToBottom() {
        timelineScrollEl.scrollTop = timelineScrollEl.scrollHeight;
      }

      function addBubble({ side, kind, title, text, chips }) {
        const row = document.createElement("div");
        row.className = "msgRow " + (side === "right" ? "right" : "left");
        const bubble = document.createElement("div");
        bubble.className = "bubble " + kind;
        const meta = document.createElement("div");
        meta.className = "meta";
        meta.textContent = `${nowTs()} · ${title}`;
        const body = document.createElement("div");
        body.className = "text";
        body.textContent = text || "";
        bubble.appendChild(meta);
        bubble.appendChild(body);
        if (chips && chips.length) {
          const actions = document.createElement("div");
          actions.className = "actions";
          for (const c of chips) {
            const chip = document.createElement("span");
            chip.className = "chip";
            chip.textContent = c;
            actions.appendChild(chip);
          }
          bubble.appendChild(actions);
        }
        row.appendChild(bubble);
        timelineEl.appendChild(row);
        scrollTimelineToBottom();
        return { row, bubble, body };
      }

      // Live partial bubble (updated in-place).
      let livePartial = null; // { row, bubble, body }

      function upsertPartial(text) {
        if (!livePartial) {
          livePartial = addBubble({
            side: "left",
            kind: "remote partial",
            title: "IVR (listening)",
            text: text || "",
            chips: ["partial"],
          });
        } else {
          livePartial.body.textContent = text || "";
        }
      }

      function finalizePartialToFinal(finalText) {
        if (livePartial) {
          livePartial.bubble.className = "bubble remote";
          const meta = livePartial.bubble.querySelector(".meta");
          if (meta) meta.textContent = `${nowTs()} · IVR`;
          livePartial.body.textContent = finalText || "";
          const actions = livePartial.bubble.querySelector(".actions");
          if (actions) actions.remove();
          livePartial = null;
          scrollTimelineToBottom();
          return;
        }
        addBubble({ side: "left", kind: "remote", title: "IVR", text: finalText || "" });
      }

      function setConnState(isConnected) {
        connPillEl.className = "pill " + (isConnected ? "green" : "red");
        connPillEl.textContent = "WS: " + (isConnected ? "connected" : "disconnected");
      }

      function setMicState(isOn) {
        micPillEl.className = "pill " + (isOn ? "green" : "gray");
        micPillEl.textContent = "Mic: " + (isOn ? "on" : "off");
      }

      btnClearTimelineEl.onclick = () => {
        timelineEl.innerHTML = "";
        livePartial = null;
        activityEl.innerHTML = "";
      };

      function addActivityPill(text, tone) {
        const pill = document.createElement("span");
        pill.className = "actPill" + (tone ? (" " + tone) : "");
        pill.textContent = text;
        activityEl.appendChild(pill);
        // Keep the latest pills visible (without jumping the chat scroll)
        try { pill.scrollIntoView({ block: "nearest", inline: "nearest" }); } catch {}
      }

      let ws = null;
      let audioCtx = null;
      let processor = null;
      let source = null;
      let stream = null;

      async function ensureAudio() {
        if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      }

      function floatTo16BitPCM(float32Array) {
        const out = new Int16Array(float32Array.length);
        for (let i = 0; i < float32Array.length; i++) {
          const s = Math.max(-1, Math.min(1, float32Array[i]));
          out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
        }
        return out;
      }

      document.getElementById("btnConnect").onclick = async () => {
        if (ws && ws.readyState === WebSocket.OPEN) return;
        ws = new WebSocket(`ws://${location.host}/ws/audio`);
        ws.binaryType = "arraybuffer";
        ws.onopen = () => { log("[ws] connected"); setConnState(true); addActivityPill("WS connected", "good"); };
        ws.onclose = () => { log("[ws] closed"); setConnState(false); addActivityPill("WS closed", "bad"); };
        ws.onerror = (e) => log("[ws] error " + e);
      async function playWavBase64(b64) {
        await ensureAudio();
        const binary = atob(b64);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
        const audioBuf = await audioCtx.decodeAudioData(bytes.buffer);
        const node = audioCtx.createBufferSource();
        node.buffer = audioBuf;
        node.connect(audioCtx.destination);
        node.start();
      }

      ws.onmessage = async (evt) => {
          if (typeof evt.data === "string") {
            try {
              const msg = JSON.parse(evt.data);
              if (msg.type === "tts_audio" && msg.format === "wav" && msg.audio_b64) {
                log("[server] tts_audio (wav, b64=" + msg.audio_b64.length + ")");
                try { await playWavBase64(msg.audio_b64); } catch (e) { log("[audio] decode failed " + e); }
              } else {
                log("[server] " + JSON.stringify(msg));
              }

              // Timeline view
              if (msg.type === "stt_partial") {
                upsertPartial(msg.text || "");
              } else if (msg.type === "stt_final") {
                finalizePartialToFinal(msg.text || "");
              } else if (msg.type === "agent_plan") {
                const actions = Array.isArray(msg.actions) ? msg.actions : [];
                if (actions.length) {
                  for (const a of actions) addActivityPill("plan: " + (a.tool || "action"), "warn");
                } else {
                  addActivityPill("plan: (no actions)", "");
                }
              } else if (msg.type === "tool_speak") {
                addBubble({ side: "right", kind: "agent", title: "Agent spoke", text: msg.text || "" });
              } else if (msg.type === "tool_speak_secret") {
                addBubble({ side: "right", kind: "agent", title: "Agent spoke secret", text: `Spoke ${msg.secret_key || "secret"}` });
              } else if (msg.type === "tool_notify_telegram") {
                addBubble({ side: "left", kind: "system", title: "Telegram", text: msg.message || "Notified" });
              } else if (msg.type === "tool_wait") {
                addActivityPill(`wait: ${msg.seconds}s`, "");
              } else if (msg.type === "tool_stop_agent") {
                addActivityPill("agent: stopped", "warn");
              } else if (msg.type === "perf") {
                if (msg.stage === "llm" && msg.model) modelPillEl.textContent = "Model: " + msg.model;
                if (msg.stage === "llm" && typeof msg.llm_ms === "number") addActivityPill(`llm: ${msg.llm_ms}ms`, "");
                if (msg.stage === "tts" && typeof msg.tts_ms === "number") addActivityPill(`tts: ${msg.tts_ms}ms`, "");
                if (msg.stage === "ingest") {
                  const sttMs = (typeof msg.stt_ms === "number") ? msg.stt_ms + "ms" : "—";
                  const qMs = (typeof msg.queue_ms === "number") ? msg.queue_ms + "ms" : "—";
                  addActivityPill(`ingest: stt ${sttMs}, q ${qMs}`, "");
                }
              } else if (msg.type === "ack" && msg.ack === "client_started") {
                setMicState(true);
                addActivityPill("mic started", "good");
              } else if (msg.type === "ack" && msg.ack === "client_stopped") {
                setMicState(false);
                addActivityPill("mic stopped", "");
              } else if (msg.type === "error") {
                addActivityPill("error: " + (msg.message || "error"), "bad");
              }
            } catch {
              log("[server] " + evt.data);
            }
          } else {
            log("[server] (binary audio chunk " + evt.data.byteLength + " bytes)");
          }
        };
      };

      document.getElementById("btnStart").onclick = async () => {
        if (!ws || ws.readyState !== WebSocket.OPEN) { log("Connect first"); return; }
        await ensureAudio();
        stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true }});
        source = audioCtx.createMediaStreamSource(stream);
        processor = audioCtx.createScriptProcessor(4096, 1, 1);
        processor.onaudioprocess = (e) => {
          const input = e.inputBuffer.getChannelData(0);
          const pcm16 = floatTo16BitPCM(input);
          ws.send(pcm16.buffer);
        };
        source.connect(processor);
        processor.connect(audioCtx.destination);
        ws.send(JSON.stringify({ type: "client_started", sample_rate: audioCtx.sampleRate }));
        log("[mic] started");
        setMicState(true);
      };

      document.getElementById("btnStop").onclick = async () => {
        if (processor) processor.disconnect();
        if (source) source.disconnect();
        if (stream) stream.getTracks().forEach(t => t.stop());
        processor = null; source = null; stream = null;
        if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "client_stopped" }));
        log("[mic] stopped");
        setMicState(false);
      };

      document.getElementById("btnInterrupt").onclick = async () => {
        if (!ws || ws.readyState !== WebSocket.OPEN) return;
        ws.send(JSON.stringify({ type: "interrupt_tts" }));
      };
    </script>
  </body>
</html>
"""
    return HTMLResponse(content=html)



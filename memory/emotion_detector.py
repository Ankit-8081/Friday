"""
memory/emotion_detector.py — FRIDAY Emotion Detection
Analyzes voice tone (audio features) + text sentiment (Gemini) to detect
the user's emotional state. Only active when emotion mode is enabled.

Detected emotions: neutral, happy, stressed, angry, sad, excited
Each emotion adjusts FRIDAY's response style via system prompt injection.
"""
import threading
import numpy as np
from collections import deque
from datetime import datetime

# ── Emotion definitions ───────────────────────────────────────────────────────
EMOTIONS = {
    "neutral":  {"emoji": "😐", "color": "#a0d8e8"},
    "happy":    {"emoji": "😊", "color": "#00e5ff"},
    "excited":  {"emoji": "🤩", "color": "#ffd700"},
    "stressed": {"emoji": "😰", "color": "#ff9800"},
    "angry":    {"emoji": "😠", "color": "#ff4444"},
    "sad":      {"emoji": "😔", "color": "#8888ff"},
}

# ── Prompt adjustments per emotion ───────────────────────────────────────────
EMOTION_PROMPTS = {
    "neutral": "",  # no adjustment
    "happy": (
        "[EMOTION MODE — User seems happy and upbeat] "
        "Match their energy — be warm, playful, and enthusiastic. "
        "Light humor is welcome. Keep responses lively."
    ),
    "excited": (
        "[EMOTION MODE — User seems excited] "
        "Match the excitement — be energetic, encouraging, and upbeat. "
        "Use exclamations naturally. Amplify the positive energy."
    ),
    "stressed": (
        "[EMOTION MODE — User seems stressed or under pressure] "
        "Be calm, clear, and reassuring. Keep responses short and focused. "
        "No fluff. Prioritize solving the problem quickly. "
        "Acknowledge the stress briefly if relevant, then get to the point."
    ),
    "angry": (
        "[EMOTION MODE — User seems frustrated or angry] "
        "Be minimal, direct, and no-nonsense. No filler words. "
        "Don't dismiss their frustration — acknowledge it in one sentence max, "
        "then immediately focus on what they need. Zero waffle."
    ),
    "sad": (
        "[EMOTION MODE — User seems sad or low] "
        "Be gentle, warm, and supportive. Slow down the pace. "
        "Acknowledge how they're feeling before jumping to tasks. "
        "Be a calm, steady presence."
    ),
}

# ── State ─────────────────────────────────────────────────────────────────────
_lock          = threading.Lock()
_enabled       = False
_current       = "neutral"
_voice_buffer  = deque(maxlen=50)   # recent audio RMS/pitch samples
_last_text     = ""
_callbacks     = []                  # UI callbacks when emotion changes


def is_enabled() -> bool:
    return _enabled


def enable():
    global _enabled
    with _lock:
        _enabled = True
    print("[Emotion] ✅ Emotion mode ON")
    _notify_callbacks()


def disable():
    global _enabled, _current
    with _lock:
        _enabled = False
        _current = "neutral"
    print("[Emotion] ⛔ Emotion mode OFF")
    _notify_callbacks()


def toggle() -> bool:
    if _enabled:
        disable()
        return False
    else:
        enable()
        return True


def get_current() -> str:
    return _current


def get_prompt_injection() -> str:
    """Return system prompt adjustment for current emotion. Empty if disabled."""
    if not _enabled:
        return ""
    return EMOTION_PROMPTS.get(_current, "")


def register_callback(fn):
    """Register a callback(emotion: str, enabled: bool) for UI updates."""
    _callbacks.append(fn)


def _notify_callbacks():
    for fn in _callbacks:
        try:
            fn(_current, _enabled)
        except Exception as e:
            print(f"[Emotion] ⚠️ Callback error: {e}")


# ── Voice tone analysis ───────────────────────────────────────────────────────

def feed_audio(pcm_bytes: bytes):
    """
    Feed raw PCM audio (int16, 16kHz mono) for voice tone analysis.
    Called from the mic callback — must be fast, no blocking.
    """
    if not _enabled:
        return
    try:
        arr = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
        if len(arr) == 0:
            return
        rms    = float(np.sqrt(np.mean(arr ** 2)))
        # Simple pitch proxy: zero-crossing rate
        signs  = np.sign(arr)
        zcr    = float(np.sum(np.abs(np.diff(signs))) / (2 * len(arr)))
        _voice_buffer.append({"rms": rms, "zcr": zcr, "ts": datetime.now().timestamp()})
    except Exception:
        pass


def _analyze_voice() -> dict:
    """
    Analyze buffered audio features. Returns voice feature scores.
    Higher energy + high ZCR → excited/angry
    Low energy + low ZCR → sad/calm
    High energy variance → stressed
    """
    with _lock:
        buf = list(_voice_buffer)

    if len(buf) < 5:
        return {"energy": 0.5, "zcr": 0.5, "variance": 0.5}

    rms_vals = [s["rms"] for s in buf]
    zcr_vals = [s["zcr"] for s in buf]

    avg_rms  = float(np.mean(rms_vals))
    avg_zcr  = float(np.mean(zcr_vals))
    variance = float(np.std(rms_vals))

    # Normalize to 0–1 range (rough calibration for typical speech)
    energy   = min(avg_rms / 3000.0, 1.0)
    zcr_norm = min(avg_zcr / 0.15,   1.0)
    var_norm = min(variance / 1500.0, 1.0)

    return {"energy": energy, "zcr": zcr_norm, "variance": var_norm}


# ── Text sentiment analysis ───────────────────────────────────────────────────

def _analyze_text_gemini(text: str) -> str:
    """
    Use Gemini to classify emotion from text.
    Returns one of: neutral, happy, excited, stressed, angry, sad
    """
    try:
        from agent.llm import get_model
        model = get_model("gemini-2.5-flash")

        prompt = (
            f"Classify the emotional tone of this message into exactly one word from: "
            f"neutral, happy, excited, stressed, angry, sad.\n"
            f"Message: \"{text}\"\n"
            f"Reply with only the single word, nothing else."
        )
        response = model.generate_content(prompt)
        emotion  = response.text.strip().lower().split()[0]
        if emotion in EMOTIONS:
            return emotion
    except Exception as e:
        print(f"[Emotion] ⚠️ Text analysis error: {e}")
    return "neutral"


# ── Combined analysis ─────────────────────────────────────────────────────────

def analyze(text: str):
    """
    Run full emotion analysis (voice + text) in background.
    Updates _current emotion and notifies callbacks.
    Called after each user turn.
    """
    if not _enabled or not text.strip():
        return
    threading.Thread(
        target=_run_analysis,
        args=(text,),
        daemon=True,
        name="EmotionAnalyzer",
    ).start()


def _run_analysis(text: str):
    global _current

    # Voice features
    voice   = _analyze_voice()
    energy  = voice["energy"]
    zcr     = voice["zcr"]
    variance= voice["variance"]

    # Text sentiment
    text_emotion = _analyze_text_gemini(text)

    # ── Combine voice + text into final emotion ───────────────────────────────
    # Start from text emotion (60% weight) then adjust with voice (40%)
    score = {e: 0.0 for e in EMOTIONS}
    score[text_emotion] += 0.6

    # Voice heuristics
    if energy > 0.7 and zcr > 0.6:
        score["excited"] += 0.25
        score["angry"]   += 0.15
    elif energy > 0.6 and variance > 0.6:
        score["stressed"] += 0.3
        score["angry"]    += 0.1
    elif energy < 0.25 and zcr < 0.3:
        score["sad"]      += 0.3
        score["neutral"]  += 0.1
    elif energy > 0.5 and zcr > 0.4:
        score["happy"]    += 0.25
    else:
        score["neutral"]  += 0.2

    new_emotion = max(score, key=score.get)

    with _lock:
        old = _current
        _current = new_emotion

    if old != new_emotion:
        print(f"[Emotion] {EMOTIONS[new_emotion]['emoji']} Detected: {new_emotion} "
              f"(was {old}) | text={text_emotion} energy={energy:.2f} zcr={zcr:.2f}")
        _notify_callbacks()
    else:
        print(f"[Emotion] {EMOTIONS[new_emotion]['emoji']} Stable: {new_emotion}")

"""
core/session_memory.py — FRIDAY Session Memory
Stores full conversation transcript + key facts within a session.
Resets after 24 hours. Injected into system prompt so FRIDAY
can reference earlier conversation naturally.
"""
import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

SESSION_FILE  = Path(__file__).resolve().parent.parent / "memory" / "session.json"
SESSION_TTL_H = 24          # hours before session resets
MAX_TRANSCRIPT= 40          # max turns kept in transcript (older ones dropped)
MAX_FACTS     = 30          # max key facts to retain

_lock = threading.Lock()
_extract_calls = 0


# ── Load / Save ───────────────────────────────────────────────────────────────

def _empty_session() -> dict:
    return {
        "started_at": datetime.now().isoformat(),
        "transcript": [],   # list of {"role": "user"|"friday", "text": str, "time": str}
        "key_facts":  [],   # list of str, extracted by Gemini
    }


def _load_raw() -> dict:
    try:
        if SESSION_FILE.exists():
            data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
            # Check TTL
            started = datetime.fromisoformat(data.get("started_at", "2000-01-01"))
            if datetime.now() - started < timedelta(hours=SESSION_TTL_H):
                return data
    except Exception:
        pass
    return _empty_session()


def _save(data: dict):
    try:
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SESSION_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SESSION_FILE)
    except Exception as e:
        print(f"[SessionMem] ⚠️ Save failed: {e}")


# ── Public API ────────────────────────────────────────────────────────────────

def add_turn(role: str, text: str):
    """
    Add a conversation turn to the session transcript.
    role: "user" or "friday"
    Runs fact extraction in background after every FRIDAY turn.
    """
    if not text.strip():
        return

    with _lock:
        data = _load_raw()
        data["transcript"].append({
            "role": role,
            "text": text.strip(),
            "time": datetime.now().strftime("%H:%M"),
        })
        # Keep transcript bounded
        if len(data["transcript"]) > MAX_TRANSCRIPT:
            data["transcript"] = data["transcript"][-MAX_TRANSCRIPT:]
        _save(data)

    # Extract facts in background after each FRIDAY response
    if role == "friday":
        threading.Thread(
            target=_extract_facts_bg,
            daemon=True,
            name="FactExtractor",
        ).start()


def get_session_context() -> str:
    """
    Return a formatted string to inject into the system prompt.
    Includes recent transcript + key facts.
    """
    with _lock:
        data = _load_raw()

    transcript = data.get("transcript", [])
    key_facts  = data.get("key_facts", [])

    if not transcript and not key_facts:
        return ""

    parts = ["[SESSION MEMORY — This conversation so far]"]

    if key_facts:
        parts.append("\nKey facts from this session:")
        for fact in key_facts[-MAX_FACTS:]:
            parts.append(f"  • {fact}")

    if transcript:
        # Show last 10 turns in transcript
        recent = transcript[-10:]
        parts.append("\nRecent conversation:")
        for turn in recent:
            label = "You" if turn["role"] == "user" else "FRIDAY"
            parts.append(f"  [{turn['time']}] {label}: {turn['text']}")

    parts.append(
        "\nUse this context naturally — reference earlier parts of the conversation "
        "when relevant, without announcing that you're doing so."
    )

    return "\n".join(parts)


def reset_session():
    """Manually reset session memory."""
    with _lock:
        _save(_empty_session())
    print("[SessionMem] 🗑 Session memory reset.")


def get_stats() -> dict:
    """Return session stats for display."""
    with _lock:
        data = _load_raw()
    return {
        "turns":      len(data.get("transcript", [])),
        "facts":      len(data.get("key_facts", [])),
        "started_at": data.get("started_at", ""),
    }


# ── Fact Extraction ───────────────────────────────────────────────────────────

def _extract_facts_bg():
    """
    Background: send recent transcript to Gemini and extract key facts.
    Only runs every 4 turns to avoid spamming the API.
    """
    with _lock:
        data = _load_raw()

    transcript = data.get("transcript", [])

    # Only extract every 4th call (transcript length is capped, so it can't be used as a counter)
    global _extract_calls
    _extract_calls += 1
    if _extract_calls % 4 != 0:
        return

    if len(transcript) < 2:
        return

    # Build recent text for analysis
    recent_text = "\n".join(
        f"{t['role'].upper()}: {t['text']}"
        for t in transcript[-12:]
    )

    try:
        import json as _json
        from pathlib import Path as _Path
        from agent.llm import get_model
        model = get_model("gemini-2.5-flash")

        prompt = f"""Extract key facts from this conversation that FRIDAY should remember for the rest of this session.
Focus on: names, preferences, tasks mentioned, decisions made, things the user is working on, personal details shared.
Return a JSON array of short fact strings (max 15 words each). Return ONLY the JSON array, no other text.

Conversation:
{recent_text}

Example output: ["User's name is Ankit", "User is working on a Python project", "User prefers dark mode"]
"""
        response  = model.generate_content(prompt)
        raw       = response.text.strip()

        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        new_facts = _json.loads(raw)
        if not isinstance(new_facts, list):
            return

        with _lock:
            data = _load_raw()
            existing = set(data.get("key_facts", []))
            for fact in new_facts:
                if isinstance(fact, str) and fact.strip() and fact not in existing:
                    data["key_facts"].append(fact.strip())
                    existing.add(fact.strip())
            # Keep bounded
            if len(data["key_facts"]) > MAX_FACTS:
                data["key_facts"] = data["key_facts"][-MAX_FACTS:]
            _save(data)

        print(f"[SessionMem] 🧠 Extracted {len(new_facts)} facts ({len(data['key_facts'])} total)")

    except Exception as e:
        print(f"[SessionMem] ⚠️ Fact extraction failed: {e}")

import os
import json
from datetime import datetime
from threading import Lock, RLock
from pathlib import Path
import sys


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR         = get_base_dir()
MEMORY_PATH      = BASE_DIR / "memory" / "long_term.json"
PINNED_PATH      = BASE_DIR / "memory" / "pinned.json"   # permanent, never trimmed

def _atomic_write(path: Path, text: str) -> None:
    """Write to a temp file then rename, so a crash never leaves a half-written file."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)

_lock            = Lock()
_rmw_lock        = RLock()  # held across load->modify->save
MAX_VALUE_LENGTH = 400
MEMORY_MAX_CHARS = 3000


def _empty_memory() -> dict:
    return {
        "identity":      {},
        "preferences":   {},
        "projects":      {},
        "relationships": {},
        "wishes":        {},
        "notes":         {},
    }


def load_memory() -> dict:
    if not MEMORY_PATH.exists():
        return _empty_memory()
    with _lock:
        try:
            data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                base = _empty_memory()
                for key in base:
                    data.setdefault(key, {})
                return data
            return _empty_memory()
        except Exception as e:
            print(f"[Memory] ⚠️  Load error: {e}")
            try:  # keep the unreadable file so the next save can't destroy it
                os.replace(MEMORY_PATH, MEMORY_PATH.with_suffix(".json.corrupt"))
            except OSError:
                pass
            return _empty_memory()


def save_memory(memory: dict) -> None:
    if not isinstance(memory, dict):
        return
    memory = _trim_to_limit(memory)
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        _atomic_write(MEMORY_PATH,
            json.dumps(memory, indent=2, ensure_ascii=False))


def _all_entries(memory: dict) -> list:
    entries = []
    for cat, items in memory.items():
        if not isinstance(items, dict):
            continue
        for key, entry in items.items():
            if isinstance(entry, dict) and "value" in entry:
                entries.append((cat, key, entry))
    return entries


def _trim_to_limit(memory: dict) -> dict:
    if len(json.dumps(memory, ensure_ascii=False)) <= MEMORY_MAX_CHARS:
        return memory
    entries = _all_entries(memory)
    entries.sort(key=lambda t: t[2].get("updated", "0000-00-00"))
    for cat, key, _ in entries:
        if len(json.dumps(memory, ensure_ascii=False)) <= MEMORY_MAX_CHARS:
            break
        del memory[cat][key]
    return memory


def _truncate_value(val: str) -> str:
    if isinstance(val, str) and len(val) > MAX_VALUE_LENGTH:
        return val[:MAX_VALUE_LENGTH].rstrip() + "…"
    return val


def _recursive_update(target: dict, updates: dict) -> bool:
    changed = False
    for key, value in updates.items():
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, dict) and "value" not in value:
            target.setdefault(key, {})
            if _recursive_update(target[key], value):
                changed = True
        else:
            new_val  = _truncate_value(str(value["value"] if isinstance(value, dict) else value))
            entry    = {"value": new_val, "updated": datetime.now().strftime("%Y-%m-%d")}
            existing = target.get(key, {})
            if not isinstance(existing, dict) or existing.get("value") != new_val:
                target[key] = entry
                changed = True
    return changed


def update_memory(memory_update: dict) -> dict:
    if not isinstance(memory_update, dict) or not memory_update:
        return load_memory()
    with _rmw_lock:
        memory = load_memory()
        if _recursive_update(memory, memory_update):
            save_memory(memory)
            print(f"[Memory] 💾 Saved: {list(memory_update.keys())}")
        return memory


def format_memory_for_prompt(memory: dict | None) -> str:
    if not memory:
        return ""
    lines = []
    identity  = memory.get("identity", {})
    id_fields = ["name", "age", "birthday", "city", "job", "language", "school", "nationality"]
    for field in id_fields:
        entry = identity.get(field)
        if entry:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"{field.title()}: {val}")
    for key, entry in identity.items():
        if key in id_fields:
            continue
        val = entry.get("value") if isinstance(entry, dict) else entry
        if val:
            lines.append(f"{key.replace('_', ' ').title()}: {val}")

    prefs = memory.get("preferences", {})
    if prefs:
        lines.append("\nPreferences:")
        for key, entry in list(prefs.items())[:15]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    projects = memory.get("projects", {})
    if projects:
        lines.append("\nActive Projects / Goals:")
        for key, entry in list(projects.items())[:8]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    rels = memory.get("relationships", {})
    if rels:
        lines.append("\nPeople:")
        for key, entry in list(rels.items())[:10]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    wishes = memory.get("wishes", {})
    if wishes:
        lines.append("\nWishes / Plans:")
        for key, entry in list(wishes.items())[:8]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key.replace('_', ' ').title()}: {val}")

    notes = memory.get("notes", {})
    if notes:
        lines.append("\nNotes:")
        for key, entry in list(notes.items())[:8]:
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"  - {key}: {val}")

    if not lines:
        return ""
    header = "[What you know about the user — use naturally in conversation]\n"
    result = header + "\n".join(lines)
    if len(result) > 2500:
        result = result[:2497] + "…"
    return result + "\n"


# ── Pinned / Permanent Memory ─────────────────────────────────────────────────

def load_pinned() -> list:
    """Load permanently pinned memories. Returns list of {key, value, saved_at}."""
    try:
        if PINNED_PATH.exists():
            data = json.loads(PINNED_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
    except Exception as e:
        print(f"[Memory] ⚠️ Pinned load error: {e}")
    return []


def pin_memory(key: str, value: str) -> str:
    """
    Save a fact to permanent pinned memory.
    Pinned memories are NEVER automatically trimmed or overwritten.
    Only removed if user explicitly says 'forget this permanently' or edits the file.
    """
    with _lock:
        entries = load_pinned()
        # Update if key already exists, else append
        for entry in entries:
            if entry.get("key", "").lower() == key.lower():
                entry["value"]    = value
                entry["saved_at"] = datetime.now().isoformat()
                _atomic_write(PINNED_PATH,
                    json.dumps(entries, indent=2, ensure_ascii=False))
                print(f"[Memory] 📌 Updated pinned: {key}")
                return f"Got it — I'll always remember: {key} = {value}"

        entries.append({
            "key":      key,
            "value":    value,
            "saved_at": datetime.now().isoformat(),
        })
        PINNED_PATH.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(PINNED_PATH,
            json.dumps(entries, indent=2, ensure_ascii=False))
    print(f"[Memory] 📌 Pinned: {key} = {value}")
    return f"Got it — I'll always remember: {key} = {value}"


def unpin_memory(key: str) -> str:
    """Remove a specific entry from pinned memory."""
    with _lock:
        entries = load_pinned()
        new_entries = [e for e in entries if e.get("key", "").lower() != key.lower()]
        if len(new_entries) == len(entries):
            return f"Couldn't find pinned memory: '{key}'"
        _atomic_write(PINNED_PATH,
            json.dumps(new_entries, indent=2, ensure_ascii=False))
    print(f"[Memory] 🗑 Unpinned: {key}")
    return f"Done — I've forgotten '{key}' permanently."


def format_pinned_for_prompt() -> str:
    """Format pinned memories for injection into system prompt."""
    entries = load_pinned()
    if not entries:
        return ""
    lines = ["[Permanent Memory — Always remember these, they were explicitly set by the user]"]
    for e in entries:
        lines.append(f"  📌 {e['key']}: {e['value']}")
    return "\n".join(lines) + "\n"


def remember(key: str, value: str, category: str = "notes") -> str:
    valid = {"identity", "preferences", "projects", "relationships", "wishes", "notes"}
    if category not in valid:
        category = "notes"
    update_memory({category: {key: {"value": value}}})
    return f"Got it, remembered: {key} = {value}"


def forget(key: str, category: str = "notes") -> str:
    memory = load_memory()
    cat    = memory.get(category, {})
    if key in cat:
        del cat[key]
        memory[category] = cat
        save_memory(memory)
        return f"Forgotten: {category}/{key}"
    return f"Couldn't find that one: {category}/{key}"
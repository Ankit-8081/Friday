"""Run: python tests/test_safety.py  (no Qt, audio or API key needed)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from agent import safety

# command allowlist: chaining is rejected, read-only commands skip the prompt
assert safety.command_check("dir") == (True, False)
assert safety.command_check("dir & del x")[0] is False
assert safety.command_check("echo hi > f.txt")[0] is False
assert safety.command_check("python -c 1") == (True, True)
assert safety.command_check("rm -rf /")[0] is False
assert safety.command_check("")[0] is False

# app names: parentheses in paths are fine, shell metacharacters are not
assert safety.app_name_ok(r"C:\Program Files (x86)\App\app.exe")
assert not safety.app_name_ok("calc & calc")

# no UI registered -> approval fails closed
assert safety.approve("x") is False

# dialog click path
safety.set_ui(lambda a, d, h: (h.update(ok=True), h["event"].set()), lambda h: None)
assert safety.approve("x") is True

# voice path: answer arrives from another thread while the dialog is open
import threading
def run(words, voice=True):
    safety.set_ui(lambda a, d, h: threading.Timer(0.1, lambda: safety.resolve_by_voice(words)).start(), lambda h: None)
    return safety.approve("x", voice=voice)
assert run("yes go ahead") is True
assert run("no wait") is False                      # 'no' beats 'yes'
assert run("haan kar do") is True
assert safety.voice_pending() is False and safety.resolve_by_voice("yes") is False   # nothing pending
# long speech and voice=False requests are ignored; use a short timeout stand-in
import agent.safety as S
S._pending = {"event": threading.Event(), "ok": False, "voice": True}
assert S.resolve_by_voice("yes the weather today is really quite nice indeed") is False
S._pending = {"event": threading.Event(), "ok": False, "voice": False}
assert S.resolve_by_voice("yes") is False
S._pending = None
safety.set_ui(None, None)

# SSRF: private and loopback targets are refused
for u in ("http://127.0.0.1/", "http://169.254.169.254/latest/", "http://localhost:8080", "file:///etc/passwd"):
    try:
        safety.safe_get(u)
        raise SystemExit(f"not blocked: {u}")
    except ValueError:
        pass
print("safety tests passed")

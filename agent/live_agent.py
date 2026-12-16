"""
live_agent.py — FRIDAY Live Agent using Gemini Native Audio (Live API)
Uses Gemini's built-in Aoede voice — natural, human-quality voice.
"""
import asyncio
import base64
import mimetypes
import re
import threading
import traceback
from datetime import datetime
from pathlib import Path

import sounddevice as sd
from google import genai
from google.genai import types

from config import get_api_key
from memory import load_memory, update_memory, format_memory_for_prompt, pin_memory, unpin_memory, format_pinned_for_prompt
from memory.session_memory import add_turn, get_session_context, reset_session
from memory.emotion_detector import (
    analyze as emotion_analyze, get_prompt_injection as emotion_prompt,
    enable as emotion_enable, disable as emotion_disable,
    is_enabled as emotion_enabled, get_current as emotion_current,
    feed_audio as emotion_feed_audio, register_callback as emotion_register_cb,
)
from actions.screen_processor  import screen_processor
from actions.computer_control  import computer_control
from actions.web_search        import web_search, fetch_url
from actions.file_handler      import file_handler
from actions.open_app          import open_app
from actions.send_message      import send_message
from actions.reminder          import reminder
from actions.weather_report    import weather_action
from actions.computer_settings import computer_settings
from actions.youtube_video     import youtube_video
from actions.browser_control   import browser_control
from actions.code_helper       import code_helper
from actions.dev_agent         import dev_agent
from actions.flight_finder     import flight_finder
from actions.game_updater      import game_updater
from actions.file_processor    import file_processor
# FIX: import desktop_control at top level (was missing, caused NameError in tool router)
from actions.desktop           import desktop_control as _desktop_control
from actions.file_controller   import file_controller as _file_controller
from actions.image_gen         import image_gen, save_image as _image_save, PREVIEW_SENTINEL
from actions.image_edit        import image_edit
from actions.pdf_reader        import pdf_reader
from actions.pdf_generator     import pdf_generator

# ── Audio constants ───────────────────────────────────────────────────────────
LIVE_MODEL          = "models/gemini-3.8-live"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "core" / "prompt.txt"
_CTRL_RE     = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

def _clean_transcript(text: str) -> str:
    return _CTRL_RE.sub("", text).strip()


def _load_system_prompt() -> str:
    if _PROMPT_PATH.exists():
        return _PROMPT_PATH.read_text(encoding="utf-8")
    return "You are FRIDAY, a casual and friendly personal AI assistant."


# ── Tool declarations ─────────────────────────────────────────────────────────
TOOL_DECLARATIONS = [
    {
        "name": "open_app",
        "description": "Opens an application on the computer. Only call this when the user explicitly and clearly says to open, launch, or start a specific app or program by name. Do NOT call this based on ambient speech, unclear audio, or if the intent is ambiguous.",
        "parameters": {
            "type": "object",
            "properties": {
                "app_name": {"type": "string"},
            },
            "required": ["app_name"],
        },
    },
    {
        "name": "send_message",
        "description": "Send a message to a contact via WhatsApp, Telegram, Instagram, Discord, Signal, or Messenger.",
        "parameters": {
            "type": "object",
            "properties": {
                "platform":     {"type": "string", "description": "e.g. whatsapp, telegram, instagram, discord"},
                "receiver":     {"type": "string", "description": "Contact name or username"},
                "message_text": {"type": "string", "description": "The message to send"},
            },
            "required": ["platform", "receiver", "message_text"],
        },
    },
    {
        "name": "reminder",
        "description": "Set a reminder for a specific date and time.",
        "parameters": {
            "type": "object",
            "properties": {
                "date":    {"type": "string", "description": "Date in YYYY-MM-DD format"},
                "time":    {"type": "string", "description": "Time in HH:MM (24h) format"},
                "message": {"type": "string", "description": "Reminder message"},
            },
            "required": ["date", "time", "message"],
        },
    },
    {
        "name": "weather",
        "description": "Show weather for a city by opening Google weather search.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "time": {"type": "string", "description": "today, tomorrow, this week etc."},
            },
            "required": ["city"],
        },
    },
    {
        "name": "computer_settings",
        "description": "Control system settings: volume (set/mute/unmute), brightness, WiFi, Bluetooth, dark/light mode, sleep.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "e.g. set_volume, mute, unmute, set_brightness, wifi_on, wifi_off, bluetooth_on, dark_mode, light_mode, sleep"},
                "value":  {"type": "number", "description": "0-100 for volume or brightness"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "youtube",
        "description": (
            "YouTube. action=play opens a video in the browser. "
            "action=summarize summarizes a video from its transcript: pass the url, and NEVER open "
            "the video or use screen_processor for summaries (ads would be summarized instead). "
            "action=get_info returns title/channel/views; action=trending lists trending videos."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "play (default), summarize, get_info or trending"},
                "query":  {"type": "string", "description": "Search query or video title (play)"},
                "url":    {"type": "string", "description": "Video URL (summarize, get_info)"},
                "save":   {"type": "boolean", "description": "Save the summary to Desktop (summarize)"},
                "region": {"type": "string", "description": "Country code for trending, e.g. IN"},
            },
            "required": [],
        },
    },
    {
        "name": "screen_processor",
        "description": "Capture the user's screen or webcam and analyze the image.",
        "parameters": {
            "type": "object",
            "properties": {
                "source":   {"type": "string", "enum": ["screen", "webcam"]},
                "question": {"type": "string"},
            },
            "required": ["source"],
        },
    },
    {
        "name": "computer_control",
        "description": (
            "Control the computer: mouse, keyboard, clipboard. "
            "For run_command, only safe read-only commands are allowed "
            "(ls, dir, ipconfig, ping, etc). Never use for destructive shell commands."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action":  {"type": "string"},
                "x":       {"type": "integer"},
                "y":       {"type": "integer"},
                "button":  {"type": "string"},
                "clicks":  {"type": "integer"},
                "text":    {"type": "string"},
                "keys":    {"type": "string"},
                "key":     {"type": "string"},
                "app":     {"type": "string"},
                "command": {"type": "string"},
                "path":    {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "web_search",
        "description": "Search the web using DuckDuckGo.",
        "parameters": {
            "type": "object",
            "properties": {
                "query":       {"type": "string"},
                "max_results": {"type": "integer"},
                "deep":        {"type": "boolean"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch_url",
        "description": "Fetch and read content from a specific URL.",
        "parameters": {
            "type": "object",
            "properties": {
                "url":       {"type": "string"},
                "max_chars": {"type": "integer"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "file_handler",
        "description": "Read, write, list, copy, move, delete, or search files and folders.",
        "parameters": {
            "type": "object",
            "properties": {
                "action":    {"type": "string", "enum": ["read","write","list","delete","copy","move","search","info"]},
                "path":      {"type": "string"},
                "content":   {"type": "string"},
                "src":       {"type": "string"},
                "dst":       {"type": "string"},
                "directory": {"type": "string"},
                "pattern":   {"type": "string"},
                "append":    {"type": "boolean"},
                "recursive": {"type": "boolean"},
                "confirmed": {"type": "boolean"},
                "depth":     {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "shutdown_friday",
        "description": "Shut down and close FRIDAY completely. Use when the user says goodbye, close yourself, shut down, exit, or similar.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "browser_control",
        "description": "Control a web browser: open URLs, search, click, type, scroll, get page text, take screenshots. Use for any web browsing task.",
        "parameters": {
            "type": "object",
            "properties": {
                "action":      {"type": "string", "description": "go_to, search, click, type, scroll, get_text, get_url, press, new_tab, close_tab, back, forward, reload, close, smart_click, smart_type, screenshot"},
                "url":         {"type": "string"},
                "query":       {"type": "string"},
                "engine":      {"type": "string", "description": "google, bing, duckduckgo"},
                "selector":    {"type": "string"},
                "text":        {"type": "string"},
                "description": {"type": "string"},
                "direction":   {"type": "string", "enum": ["up", "down"]},
                "amount":      {"type": "integer"},
                "key":         {"type": "string"},
                "browser":     {"type": "string", "description": "chrome, edge, firefox, brave"},
                "path":        {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "code_helper",
        "description": "Write, edit, run, analyze, or optimize code files. Can build and fix Python projects.",
        "parameters": {
            "type": "object",
            "properties": {
                "action":   {"type": "string", "description": "write, edit, run, analyze, optimize, build"},
                "path":     {"type": "string", "description": "File path"},
                "content":  {"type": "string", "description": "Code content"},
                "language": {"type": "string"},
                "task":     {"type": "string", "description": "Description of what to do"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "dev_agent",
        "description": "Build complete software projects from a description. Creates files, installs dependencies, and runs the project.",
        "parameters": {
            "type": "object",
            "properties": {
                "task":     {"type": "string", "description": "What to build"},
                "language": {"type": "string", "description": "Python, JavaScript, etc."},
                "path":     {"type": "string", "description": "Where to create the project"},
            },
            "required": ["task"],
        },
    },
    {
        "name": "flight_finder",
        "description": (
            "Search Google Flights for ONE route per call. Needs departure city, arrival city and an exact "
            "date. If anything is missing or vague ('next week', an unclear city) ASK the user first, and "
            "confirm the full details back before searching. For several destinations make separate calls, "
            "one after another, and keep each result labelled with its own destination. "
            "Pass dates as YYYY-MM-DD."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "origin":       {"type": "string", "description": "Departure city or airport code"},
                "destination":  {"type": "string", "description": "Arrival city or airport code"},
                "date":         {"type": "string", "description": "Exact departure date, YYYY-MM-DD"},
                "return_date":  {"type": "string", "description": "Return date for round trips"},
                "passengers":   {"type": "integer", "description": "Number of passengers"},
                "cabin":        {"type": "string",  "enum": ["economy","premium","business","first"]},
                "save":         {"type": "boolean", "description": "Save results to Desktop"},
            },
            "required": ["origin", "destination", "date"],
        },
    },
    {
        "name": "game_updater",
        "description": "Update, verify, or check a Steam game. Can also open Steam library.",
        "parameters": {
            "type": "object",
            "properties": {
                "action":   {"type": "string", "enum": ["update","verify","open_library","check_update"], "description": "What to do"},
                "game":     {"type": "string", "description": "Game name e.g. CS2, GTA V, Dota 2"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "file_processor",
        "description": "Process any file — summarize PDFs, analyze CSVs, describe images, transcribe audio, review code, extract text from documents.",
        "parameters": {
            "type": "object",
            "properties": {
                "path":     {"type": "string", "description": "Full path to the file"},
                "action":   {"type": "string", "description": "summarize, analyze, extract_text, describe, transcribe, review, fix, word_count, stats, convert"},
                "output":   {"type": "string", "description": "Optional output file path"},
                "language": {"type": "string", "description": "For code review/fix: programming language"},
            },
            "required": ["path", "action"],
        },
    },
    {
        "name": "file_controller",
        "description": "Advanced file management: write, create, read, list, delete, move, copy, find files or check disk usage.",
        "parameters": {
            "type": "object",
            "properties": {
                "action":  {"type": "string", "description": "write | create_file | read | list | delete | move | copy | find | disk_usage"},
                "path":    {"type": "string", "description": "Folder path. Use 'desktop' for Desktop."},
                "name":    {"type": "string", "description": "Filename"},
                "content": {"type": "string", "description": "File content (for write/create_file)"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "desktop_control",
        "description": "Control the desktop: set wallpaper, organize/clean desktop files, list desktop items, or run a desktop task.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "wallpaper | organize | clean | list | task"},
                "path":   {"type": "string", "description": "Path (e.g. wallpaper image path)"},
                "task":   {"type": "string", "description": "Natural language task description"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "agentic_task",
        "description": "Use for complex multi-step goals that require planning: research + save, install software, multi-app workflows, etc. The planner/executor backend handles this automatically.",
        "parameters": {
            "type": "object",
            "properties": {
                "goal": {"type": "string", "description": "The full goal in natural language"},
            },
            "required": ["goal"],
        },
    },
    {
        "name": "browser_agent",
        "description": (
            "Do a multi-step task on any website for the user, in the background: it opens the "
            "browser, fills forms, clicks and reads results, then reports back. Use for requests like "
            "'search flights LKO to Delhi on 6 Jan on Skyscanner' or 'find the cheapest X on site Y'. "
            "It never logs in, enters passwords or pays. The final result is announced when ready."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "goal": {"type": "string", "description": "Full goal in plain words, including site, dates and details"},
            },
            "required": ["goal"],
        },
    },
    {
        "name": "task_control",
        "description": "Check the status of, or cancel, background agentic tasks.",
        "parameters": {
            "type": "object",
            "properties": {
                "action":  {"type": "string", "description": "status or cancel"},
                "task_id": {"type": "string", "description": "Task id; omit to list all (status only)"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "save_memory",
        "description": "Save or update information about the user for future sessions.",
        "parameters": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["identity","preferences","projects","relationships","wishes","notes"]},
                "key":      {"type": "string"},
                "value":    {"type": "string"},
            },
            "required": ["category", "key", "value"],
        },
    },
    {
        "name": "image_gen",
        "description": "Generate images from a text prompt using Imagen 3. Use when the user asks to create, generate, draw, or make an image/picture/photo/artwork. Always call this tool — never just describe what the image would look like.",
        "parameters": {
            "type": "object",
            "properties": {
                "prompt":       {"type": "string",  "description": "Detailed description of the image to generate"},
                "count":        {"type": "integer", "description": "Number of images to generate (1–4, default 1)"},
                "aspect_ratio": {"type": "string",  "description": "Image aspect ratio: '1:1' | '16:9' | '9:16' | '4:3' | '3:4'"},
                "style":        {"type": "string",  "description": "Optional style hint e.g. 'photorealistic', 'watercolor', 'cartoon', 'cinematic'"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "pdf_reader",
        "description": "Read and extract content from a PDF file — text, tables, and embedded images. Use when the user asks to read, open, summarize, or extract from a PDF.",
        "parameters": {
            "type": "object",
            "properties": {
                "path":      {"type": "string",  "description": "Full file path or alias: 'desktop', 'downloads', 'documents'"},
                "mode":      {"type": "string",  "description": "'text' | 'tables' | 'images' | 'all' (default 'all')"},
                "pages":     {"type": "string",  "description": "Page range: '1-3', '2', or 'all' (default 'all')"},
                "max_chars": {"type": "integer", "description": "Max characters of text to return (default 8000)"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "pdf_generator",
        "description": "Create a styled PDF document with headings, body text, tables, and images. Use when the user asks to create, generate, write, or export a PDF report, document, or file.",
        "parameters": {
            "type": "object",
            "properties": {
                "title":        {"type": "string",  "description": "Document title"},
                "content":      {"type": "string",  "description": "Document body using markdown-like syntax: # for headings, | col | for tables, [image:path] for images"},
                "filename":     {"type": "string",  "description": "Output filename without extension (optional)"},
                "author":       {"type": "string",  "description": "Author name shown in footer (optional)"},
                "font":         {"type": "string",  "description": "'helvetica' | 'times' | 'courier' (default 'helvetica')"},
                "page_numbers": {"type": "boolean", "description": "Show page numbers (default true)"},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "image_edit",
        "description": "Edit or modify an existing image based on a text instruction. Use when user says edit this image, change the background, make it look like, add or remove something from an image. If no image path is provided and no file is uploaded, ask the user to upload the image first.",
        "parameters": {
            "type": "object",
            "properties": {
                "image_path": {"type": "string", "description": "Full path to the image file. Leave empty if not yet provided."},
                "prompt":     {"type": "string", "description": "What to change in the image (required)"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "reset_session_memory",
        "description": "Clear the session memory — forget everything said in this conversation so far. Use when user says 'forget this session', 'clear session memory', 'start fresh', or similar.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "pin_memory",
        "description": "Save a fact to PERMANENT memory that is never automatically cleared or overwritten. Use when user says 'remember this', 'always remember', 'never forget', 'keep this forever', or similar. This is different from regular memory — it persists indefinitely until the user manually removes it.",
        "parameters": {
            "type": "object",
            "properties": {
                "key":   {"type": "string", "description": "Short label for what to remember (e.g. 'my blood type', 'wifi password', 'mom birthday')"},
                "value": {"type": "string", "description": "The value to permanently remember"},
            },
            "required": ["key", "value"],
        },
    },
    {
        "name": "unpin_memory",
        "description": "Remove a specific entry from permanent pinned memory. Use when user says 'forget that permanently' or 'remove from permanent memory'.",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "The key to remove from pinned memory"},
            },
            "required": ["key"],
        },
    },
]


# ── Tool router ───────────────────────────────────────────────────────────────
_shutdown_event = threading.Event()
_live_ui_ref    = None  # set by start_live_agent
_agent_ref      = None  # FridayLive instance, set by start_live_agent


def _call_tool(name: str, args: dict) -> str:
    try:
        if name == "open_app":
            # Safety guard: reject open_app calls with suspiciously short/vague app names
            # that are likely from ambient audio transcription, not real user intent.
            app = args.get("app_name", "").strip()
            _ALWAYS_BLOCK = {"friday", "f.r.i.d.a.y", "hey friday", "hey", "hi"}
            if not app or app.lower() in _ALWAYS_BLOCK:
                return "Ignored: app name was empty or a wake phrase."
            return open_app(args)
        elif name == "send_message":
            return send_message(args)
        elif name == "reminder":
            return reminder(args)
        elif name == "weather":
            return weather_action(args)
        elif name == "computer_settings":
            return computer_settings(args)
        elif name == "youtube":
            return youtube_video(args)
        elif name == "screen_processor":
            return screen_processor(args)
        elif name == "computer_control":
            return computer_control(args)
        elif name == "web_search":
            return web_search(args)
        elif name == "fetch_url":
            return fetch_url(args)
        elif name == "file_handler":
            return file_handler(args)
        elif name == "file_controller":
            # FIX: use top-level import instead of inline import
            return _file_controller(parameters=args, player=None)
        elif name == "desktop_control":
            # FIX: use top-level import instead of inline import
            return _desktop_control(parameters=args, player=None)
        elif name == "browser_control":
            return browser_control(parameters=args, player=_live_ui_ref)
        elif name == "code_helper":
            return code_helper(parameters=args, player=_live_ui_ref, speak=None)
        elif name == "dev_agent":
            return dev_agent(parameters=args, player=_live_ui_ref, speak=None)
        elif name == "flight_finder":
            return flight_finder(parameters=args, speak=None)
        elif name == "game_updater":
            return game_updater(parameters=args)
        elif name == "file_processor":
            return file_processor(parameters=args)
        elif name == "image_gen":
            result = image_gen(parameters=args)
            if result.startswith(PREVIEW_SENTINEL):
                payload   = result[len(PREVIEW_SENTINEL):]
                # payload format: "engine:path1|path2"
                if ":" in payload.split("|")[0] and payload.split(":")[0] in ("gemini", "pollinations"):
                    engine, rest = payload.split(":", 1)
                else:
                    engine, rest = "unknown", payload
                tmp_paths = rest.split("|")
                if _live_ui_ref is not None:
                    try:
                        _live_ui_ref.show_image_preview(tmp_paths, engine)
                    except Exception as e:
                        print(f"[FRIDAY] ⚠️ Preview dialog error: {e}")
                return f"Done — {len(tmp_paths)} image(s) generated via {engine}."
            return result
        elif name == "pdf_reader":
            return pdf_reader(parameters=args)
        elif name == "pdf_generator":
            return pdf_generator(parameters=args)
        elif name == "image_edit":
            # Auto-fill image_path from uploaded file if not specified
            if not args.get("image_path") and _live_ui_ref is not None:
                uploaded = getattr(_live_ui_ref, "current_file", None)
                if callable(uploaded):
                    uploaded = uploaded()
                if uploaded:
                    args["image_path"] = str(uploaded)
            result = image_edit(parameters=args)
            if result == "__NEEDS_IMAGE__":
                if _agent_ref is not None:
                    _agent_ref._pending_image_edit = args.get("prompt", "")
                return "Please upload or drop the image you want me to edit, then tell me and I'll apply the changes."
            if result.startswith(PREVIEW_SENTINEL):
                payload   = result[len(PREVIEW_SENTINEL):]
                first = payload.split("|")[0]
                if ":" in first and first.split(":")[0] in ("clipdrop","gemini","pollinations","unknown"):
                    engine, rest = payload.split(":", 1)
                else:
                    engine, rest = "unknown", payload
                tmp_paths = rest.split("|")
                if _live_ui_ref is not None:
                    try:
                        _live_ui_ref.show_image_preview(tmp_paths, engine)
                    except Exception as e:
                        print(f"[FRIDAY] ⚠️ Preview dialog error: {e}")
                _ENGINE_NAMES = {"clipdrop": "Clipdrop ✦", "gemini": "Gemini ✦", "pollinations": "Pollinations (fallback)"}
                return f"Done — edited image ready for preview (via {_ENGINE_NAMES.get(engine, engine)})."
            return result
        elif name == "reset_session_memory":
            reset_session()
            return "Session memory cleared — I've forgotten everything from this conversation."
        elif name == "pin_memory":
            return pin_memory(args.get("key", ""), args.get("value", ""))
        elif name == "unpin_memory":
            return unpin_memory(args.get("key", ""))
        elif name == "agentic_task":
            from agent.task_queue import get_queue, TaskPriority
            goal = args.get("goal", "")
            if not goal:
                return "No goal provided for agentic_task."
            # Block wake phrases from triggering agentic tasks
            _goal_lower = goal.lower().strip(" .,!?")
            _WAKE_VARIANTS = {
                "hey friday", "hey, friday", "hi friday", "hi, friday",
                "okay friday", "ok friday", "friday", "hey f.r.i.d.a.y",
            }
            if _goal_lower in _WAKE_VARIANTS:
                return "Ignored wake phrase."
            queue = get_queue()
            def _done(tid, result):
                if _agent_ref is not None:
                    _agent_ref.send_text(
                        f"[SYSTEM] Background task {tid} finished. Result: {str(result)[:800]}. "
                        "Tell the user the outcome briefly.")
            task_id = queue.submit(goal=goal, priority=TaskPriority.NORMAL, on_complete=_done)
            return f"Task queued: {task_id}"
        elif name == "browser_agent":
            from actions.browser_agent import browser_agent
            def _say(text):
                if _agent_ref is not None:
                    _agent_ref.send_text(f"[SYSTEM] The browser task finished. Tell the user the outcome briefly: {text}")
            return browser_agent(args, notify=_say)
        elif name == "task_control":
            from agent.task_queue import get_queue
            q, tid = get_queue(), args.get("task_id", "")
            if args.get("action") == "cancel":
                return "Cancelled." if q.cancel(tid) else "Could not cancel (unknown or finished)."
            return str(q.get_status(tid) if tid else q.get_all_statuses())
        elif name == "save_memory":
            cat   = args.get("category", "notes")
            key   = args.get("key", "")
            value = args.get("value", "")
            if key and value:
                update_memory({cat: {key: {"value": value}}})
            return "ok"
        elif name == "shutdown_friday":
            import time as _t, os as _os
            def _do_exit():
                _t.sleep(1.2)
                _os._exit(0)
            threading.Thread(target=_do_exit, daemon=True).start()
            return "shutting_down"
    except Exception as e:
        return f"Tool error: {e}"
    return f"Unknown tool: {name}"


# ── Live Agent ────────────────────────────────────────────────────────────────
class FridayLive:

    def __init__(self, ui):
        self.ui                = ui
        self.session           = None
        self.audio_in_queue    = None
        self.out_queue         = None
        self._loop             = None
        self._is_speaking        = False
        self._is_executing       = False
        self._speaking_lock      = threading.Lock()
        self._pending_image_edit = None  # stores prompt while waiting for image upload
        self._turn_done_event  = None
        self._pending_files    = []  # list[str] set by UI file drop/browse
        self._resume_handle    = None   # Live API session-resumption token
        self._answer_timer     = None   # fires shortly after speech stops during an approval
        self._greeted          = False  # greet only on first connect
        self._tool_tasks       = set()  # keep refs to in-flight tool tasks

    def send_text(self, text: str):
        if not self._loop or not self.session:
            return
        fut = asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"role": "user", "parts": [{"text": text}]},
                turn_complete=True,
            ),
            self._loop,
        )
        fut.add_done_callback(
            lambda f: f.exception() and print(f"[FRIDAY] ⚠️ send_text failed: {f.exception()}"))

    def send_file(self, path: str):
        """Queue a file to be sent with the next user turn."""
        if path not in self._pending_files:
            self._pending_files.append(path)

    # Gemini Live API only accepts these inline_data MIME categories.
    # Anything else causes the server to close the connection (code 1007).
    # NOTE: application/pdf is intentionally NOT in this set — the Live
    # API's send_client_content rejects PDF inline_data with a 1007
    # "invalid frame payload data" error and kills the whole session.
    # PDFs are handled separately below by extracting their text instead.
    _SUPPORTED_MIME_PREFIXES = ("image/", "audio/", "video/", "text/")
    _SUPPORTED_MIME_EXACT = set()

    # Extensions that are plain text but mimetypes may not recognise
    # (or that map to application/octet-stream / unknown).
    _TEXT_EXTENSIONS = {
        ".txt", ".md", ".markdown", ".log", ".csv", ".tsv", ".json", ".xml",
        ".yaml", ".yml", ".ini", ".cfg", ".conf", ".toml", ".env",
        ".gitconfig", ".gitignore", ".gitattributes", ".editorconfig",
        ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".scss",
        ".java", ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".rb",
        ".php", ".swift", ".kt", ".sh", ".bash", ".sql", ".lua", ".r",
    }

    def _resolve_mime(self, path: Path) -> str | None:
        """Return a Live-API-safe MIME type for this file, or None if
        the file type can't be sent as inline data."""
        mime = mimetypes.guess_type(str(path))[0]

        if mime and (mime.startswith(self._SUPPORTED_MIME_PREFIXES)
                      or mime in self._SUPPORTED_MIME_EXACT):
            return mime

        # No/unsupported MIME guess — treat known text-like extensions
        # (including dotfiles like .gitconfig) as text/plain.
        ext = path.suffix.lower()
        name = path.name.lower()
        if ext in self._TEXT_EXTENSIONS or name in self._TEXT_EXTENSIONS or not ext:
            return "text/plain"

        return None

    def _extract_pdf_text(self, path: Path) -> str:
        """Extract text from a PDF locally so it can be sent as a text
        part instead of raw inline_data (which the Live API rejects)."""
        try:
            from actions.pdf_reader import pdf_reader
            result = pdf_reader(parameters={"path": str(path), "mode": "text"})
            return result or ""
        except Exception as e:
            print(f"[FRIDAY] ⚠️ PDF text extraction failed: {e}")
            return ""

    def _build_file_part(self, path: str) -> dict | None:
        """Read file, base64-encode, return inline data part for Gemini.
        Returns None if the file type isn't supported by the Live API."""
        try:
            p = Path(path)
            if not p.exists() or not p.is_file():
                return None

            # PDFs: the Live API rejects application/pdf inline_data with
            # a 1007 error, so extract text locally and send it as a
            # text part instead of raw bytes.
            if p.suffix.lower() == ".pdf":
                text = self._extract_pdf_text(p)
                if text:
                    return {"text": f"[Extracted content of '{p.name}']:\n{text}"}
                print(f"[FRIDAY] ⚠️ Could not extract text from PDF: {p.name}")
                return None

            mime = self._resolve_mime(p)
            if mime is None:
                print(f"[FRIDAY] ⚠️ Skipping unsupported file type: {p.name}")
                return None
            data = base64.b64encode(p.read_bytes()).decode()
            return {"inline_data": {"mime_type": mime, "data": data}}
        except Exception as e:
            print(f"[FRIDAY] ⚠️ File read failed: {e}")
            return None

    def send_text_with_file(self, text: str, file_path: str):
        """Send text + a single file's contents to the session."""
        self.send_text_with_files(text, [file_path])

    def send_text_with_files(self, text: str, file_paths: list[str]):
        """Send text + one or more files' contents to the session.
        Files with unsupported MIME types are skipped (noted in the text)
        rather than sent, since they would close the Live API connection."""
        if not self._loop or not self.session:
            return
        skipped = []
        parts = []
        for file_path in file_paths:
            file_part = self._build_file_part(file_path)
            if file_part:
                parts.append(file_part)
            else:
                skipped.append(Path(file_path).name)

        full_text = text
        if skipped:
            names = ", ".join(f"'{n}'" for n in skipped)
            full_text += f"\n[Note: could not attach {names} — unsupported file type for direct upload.]"

        parts.insert(0, {"text": full_text})
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"role": "user", "parts": parts},
                turn_complete=True,
            ),
            self._loop,
        )

    def _ui_safe(self, fn, *args):
        """Call a UI method only if the Qt object is still alive."""
        try:
            fn(*args)
        except RuntimeError:
            pass  # Qt C++ object already deleted

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        self._ui_safe(self.ui.set_state, "SPEAKING" if value else "LISTENING")

    # FIX: speak() was re-routing to session.send_client_content which caused
    # audio echo when used for narrating tool results mid-conversation.
    # Kept as a no-op stub for that purpose. The startup greeting uses
    # send_text() directly (see run()), which is safe because it happens
    # once, before any user audio is flowing.
    def speak(self, text: str):
        """No-op stub — Live API speaks via audio pipeline automatically."""
        pass

    def _mic_blocked(self) -> bool:
        """True when mic input should be suppressed."""
        with self._speaking_lock:
            from agent.safety import voice_pending
            # mic stays open while a tool waits for a spoken yes/no
            return self._is_speaking or (self._is_executing and not voice_pending())

    def _build_config(self) -> types.LiveConnectConfig:
        memory  = load_memory()
        mem_str = format_memory_for_prompt(memory)
        prompt  = _load_system_prompt()
        now     = datetime.now().strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = f"[CURRENT DATE & TIME]\nRight now it is: {now}\n\n"

        parts = [time_ctx]
        # Pinned memory — permanent facts, always included
        pinned_str = format_pinned_for_prompt()
        if pinned_str:
            parts.append(pinned_str)
        if mem_str:
            parts.append(mem_str)
        # Session memory — what was said earlier this session
        session_ctx = get_session_context()
        if session_ctx:
            parts.append(session_ctx)
        parts.append(prompt)

        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(handle=self._resume_handle),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name="Aoede"
                    )
                )
            ),
        )

    async def _inject_emotion_if_changed(self, old_emotion: str):
        """Send a brief system message to Gemini when emotion changes mid-session."""
        from memory.emotion_detector import get_current, get_prompt_injection, EMOTIONS
        new_emotion = get_current()
        if new_emotion == old_emotion:
            return
        prompt_adj = get_prompt_injection()
        if not prompt_adj or not self.session:
            return
        emoji = EMOTIONS.get(new_emotion, {}).get("emoji", "")
        msg = (
            f"[SYSTEM — EMOTION UPDATE] The user's emotional state has shifted to: "
            f"{new_emotion} {emoji}. {prompt_adj} "
            f"Adapt your tone for the rest of this conversation accordingly. "
            f"Do NOT mention this system message or that you detected their emotion "
            f"unless they bring it up."
        )
        try:
            await self.session.send_client_content(
                turns={"role": "user", "parts": [{"text": msg}]},
                turn_complete=False,
            )
            print(f"[Emotion] 💉 Injected emotion update: {old_emotion} → {new_emotion}")
        except Exception as e:
            print(f"[Emotion] ⚠️ Inject failed: {e}")

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})
        print(f"[FRIDAY] 🔧 {name} {args}")
        self._ui_safe(self.ui.set_state, "THINKING")
        self._is_executing = True
        try:
            loop   = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, lambda: _call_tool(name, args))
        finally:
            self._is_executing = False
        self._ui_safe(self.ui.set_state, "LISTENING")
        print(f"[FRIDAY] 📤 {name} → {str(result)[:80]}")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": result},
        )

    def _check_voice_answer(self):
        from agent.safety import take_voice_answer
        if take_voice_answer():
            print("[FRIDAY] 🗣 Approval answered by voice")

    async def _handle_tool_call(self, tool_call):
        responses = [await self._execute_tool(fc) for fc in tool_call.function_calls]
        try:
            await self.session.send_tool_response(function_responses=responses)
        except Exception as e:
            print(f"[FRIDAY] ⚠️ Tool response not sent: {e}")

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(audio=msg)

    async def _listen_audio(self):
        print("[FRIDAY] 🎤 Mic started")
        loop = asyncio.get_event_loop()

        stats = {"sent": 0, "blocked": 0, "peak": 0}

        def callback(indata, frames, time_info, status):
            stats["peak"] = max(stats["peak"], int(abs(indata).max()))
            if self._mic_blocked() or getattr(self.ui, "muted", False):
                stats["blocked"] += 1
            else:
                stats["sent"] += 1
            if not self._mic_blocked() and not getattr(self.ui, "muted", False):
                try:
                    loop.call_soon_threadsafe(
                        self.out_queue.put_nowait,
                        {"data": indata.tobytes(), "mime_type": f"audio/pcm;rate={SEND_SAMPLE_RATE}"},
                    )
                except asyncio.QueueFull:
                    pass
                # Feed audio to emotion detector (non-blocking)
                emotion_feed_audio(indata.tobytes())

        try:
            with sd.InputStream(
                samplerate=SEND_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=CHUNK_SIZE,
                callback=callback,
            ):
                print("[FRIDAY] 🎤 Mic stream open")
                while True:
                    await asyncio.sleep(5)
                    # Mic diagnostics: peak ~0 = wrong/silent mic; blocked>>sent = gate stuck.
                    print(f"[FRIDAY] 🎙 mic 5s: sent={stats['sent']} blocked={stats['blocked']} "
                          f"peak={stats['peak']}/32767 muted={getattr(self.ui, 'muted', False)}")
                    stats.update(sent=0, blocked=0, peak=0)
        except Exception as e:
            print(f"[FRIDAY] ❌ Mic: {e}")
            raise

    async def _receive_audio(self):
        print("[FRIDAY] 👂 Recv started")
        in_buf, out_buf = [], []

        try:
            while True:
                async for response in self.session.receive():

                    if response.data:
                        if self._turn_done_event and self._turn_done_event.is_set():
                            self._turn_done_event.clear()
                        self.audio_in_queue.put_nowait(response.data)

                    upd = getattr(response, "session_resumption_update", None)
                    if upd and upd.resumable and upd.new_handle:
                        self._resume_handle = upd.new_handle

                    if getattr(response, "go_away", None):
                        # Server will close soon; reconnect now with the saved handle.
                        raise ConnectionError("Live API go_away")

                    if response.server_content:
                        sc = response.server_content

                        if getattr(sc, "interrupted", False):
                            while not self.audio_in_queue.empty():  # barge-in: drop queued speech
                                self.audio_in_queue.get_nowait()

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = _clean_transcript(sc.output_transcription.text)
                            if txt:
                                out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = _clean_transcript(sc.input_transcription.text)
                            if txt:
                                in_buf.append(txt)
                                print(f"[FRIDAY] 👂 heard: {txt!r}")
                                from agent.safety import feed_voice_chunk
                                if feed_voice_chunk(txt):  # a tool is waiting for yes/no
                                    if self._answer_timer:
                                        self._answer_timer.cancel()
                                    self._answer_timer = asyncio.get_running_loop().call_later(
                                        1.2, self._check_voice_answer)  # after a short pause in speech

                        if sc.turn_complete:
                            if self._turn_done_event:
                                self._turn_done_event.set()

                            full_in = " ".join(in_buf).strip()
                            if full_in:
                                # ── Wake-phrase gate ──────────────────────────
                                # Even with IPC muting, Gemini may have already
                                # buffered the phrase before the mute arrived.
                                # This is the final backstop: if the entire turn
                                # is just a wake phrase variant, drop it silently.
                                _wg = full_in.lower().strip(" .,!?")
                                _is_wake = (
                                    _wg in {
                                        "hey friday", "hey, friday",
                                        "hi friday", "hi, friday",
                                        "okay friday", "ok friday",
                                        "friday",
                                    }
                                    or (
                                        "friday" in _wg
                                        and len(_wg.split()) <= 3
                                        and not any(kw in _wg for kw in (
                                            "open", "close", "play", "search",
                                            "set", "turn", "show", "tell",
                                            "find", "make", "create", "run",
                                        ))
                                    )
                                )
                                if _is_wake:
                                    print(f"[FRIDAY] 🔇 Wake phrase dropped: {full_in!r}")
                                    in_buf = []
                                    continue
                                # ─────────────────────────────────────────────

                                self._ui_safe(self.ui.append_log, "YOU", full_in)
                                add_turn("user", full_in)
                                # Voice commands
                                _lower = full_in.lower()

                                # Session memory clear
                                if any(p in _lower for p in [
                                    "clear memory", "clear session memory",
                                    "forget this session", "start fresh",
                                    "reset memory", "clear chat memory",
                                    "forget what we discussed",
                                ]):
                                    reset_session()

                                # Emotion mode
                                elif any(p in _lower for p in [
                                    "talk with emotion", "enable emotion",
                                    "emotion mode on", "turn on emotion",
                                ]):
                                    emotion_enable()
                                    self._ui_safe(self.ui.update_emotion, "neutral", True)
                                elif any(p in _lower for p in [
                                    "stop emotion", "disable emotion",
                                    "emotion mode off", "turn off emotion", "no emotion",
                                ]):
                                    emotion_disable()
                                    self._ui_safe(self.ui.update_emotion, "neutral", False)

                                # Run emotion analysis (only if enabled)
                                if emotion_enabled():
                                    old_em = emotion_current()
                                    emotion_analyze(full_in)
                                    # Give analysis time to run then inject if changed
                                    import asyncio as _aio
                                    _aio.get_event_loop().call_later(
                                        2.0,
                                        lambda: _aio.ensure_future(
                                            self._inject_emotion_if_changed(old_em)
                                        )
                                    )
                            in_buf = []

                            full_out = " ".join(out_buf).strip()
                            if full_out:
                                self._ui_safe(self.ui.append_log, "FRIDAY", full_out)
                                add_turn("friday", full_out)
                            out_buf = []

                    if response.tool_call:
                        # Run off the receive loop so go_away/interrupts keep being read.
                        t = asyncio.create_task(self._handle_tool_call(response.tool_call))
                        self._tool_tasks.add(t)
                        t.add_done_callback(self._tool_tasks.discard)

        except Exception as e:
            print(f"[FRIDAY] ❌ Recv: {e}")
            traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[FRIDAY] 🔊 Play started")
        stream = sd.RawOutputStream(
            samplerate=RECEIVE_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
        )
        stream.start()

        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        self.audio_in_queue.get(), timeout=0.1
                    )
                except asyncio.TimeoutError:
                    if (
                        self._turn_done_event
                        and self._turn_done_event.is_set()
                        and self.audio_in_queue.empty()
                    ):
                        self.set_speaking(False)
                        self._turn_done_event.clear()
                    continue
                self.set_speaking(True)
                try:
                    await asyncio.to_thread(stream.write, chunk)
                except RuntimeError:
                    # Executor shutting down — exit play loop quietly
                    break
        except Exception as e:
            print(f"[FRIDAY] ❌ Play: {e}")
            raise
        finally:
            self.set_speaking(False)
            stream.stop()
            stream.close()

    async def _watch_shutdown(self):
        """Polls the shutdown event and exits cleanly."""
        while True:
            await asyncio.sleep(0.5)
            if _shutdown_event.is_set():
                import os as _os
                _os._exit(0)
                return

    async def run(self):
        key = get_api_key()
        if not key:
            self._ui_safe(self.ui.append_log, "FRIDAY", "No API key set. Open Settings and add your Gemini key.")
            return

        client = genai.Client(
            api_key=key,
            http_options={"api_version": "v1beta"},
        )

        while not _shutdown_event.is_set():
            try:
                print("[FRIDAY] 🔌 Connecting to Live API...")
                self._ui_safe(self.ui.set_state, "THINKING")
                config = self._build_config()

                async with (
                    client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session          = session
                    self._loop            = asyncio.get_event_loop()
                    self.audio_in_queue   = asyncio.Queue()
                    self.out_queue        = asyncio.Queue(maxsize=100)
                    self._turn_done_event = asyncio.Event()

                    print("[FRIDAY] ✅ Connected.")
                    self._ui_safe(self.ui.set_state, "LISTENING")

                    tg.create_task(self._send_realtime())
                    tg.create_task(self._listen_audio())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    tg.create_task(self._watch_shutdown())

                    # Greet the user out loud on connect/reconnect. Sent as a
                    # client turn so Gemini generates audio for it; the
                    # instruction itself isn't shown in the log (only the
                    # spoken reply, captured via output_audio_transcription).
                    if not self._greeted:
                        self._greeted = True
                        await session.send_client_content(
                            turns={"role": "user", "parts": [{"text":
                                "[SYSTEM] You just came online. Greet the user "
                                "briefly and naturally, in character — keep it short."
                            }]},
                            turn_complete=True,
                        )

            except SystemExit:
                print("[FRIDAY] 👋 Graceful shutdown.")
                import os; os._exit(0)
            except Exception as e:
                if _shutdown_event.is_set():
                    import os; os._exit(0)
                print(f"[FRIDAY] ❌ Session error: {e}")
                traceback.print_exc()
                self._ui_safe(self.ui.set_state, "THINKING")
                self.session = None  # send_text must not target a dead session
                self._resume_handle = None  # a stale handle causes 1008 on reconnect
                await asyncio.sleep(3)
                print("[FRIDAY] 🔄 Reconnecting...")


def start_live_agent(ui):
    global _live_ui_ref
    _live_ui_ref = ui

    from agent.task_queue import get_queue
    get_queue()  # initialises and starts the daemon worker

    agent = FridayLive(ui)
    global _agent_ref
    _agent_ref = agent

    def _ask_aloud(action, detail, voice):
        how = ("Ask the user out loud, in one short sentence, whether to go ahead, then wait for their "
               "yes or no. Do not start the task yet." if voice else
               "Tell the user briefly to click Allow or Deny on screen; voice answers are not accepted for this.")
        agent.send_text(f"[SYSTEM] Permission needed before: {action}. {detail[:200]}. {how}")

    from agent.safety import set_announcer
    set_announcer(_ask_aloud)

    def _run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(agent.run())

    t = threading.Thread(target=_run, daemon=True, name="FRIDAY-Live")
    t.start()

    # Register emotion UI callback
    try:
        emotion_register_cb(lambda em, en: _safe_emotion_ui(ui, em, en))
    except Exception as e:
        print(f"[FRIDAY] ⚠️ Emotion callback registration failed: {e}")

    return agent


def _safe_emotion_ui(ui, emotion: str, enabled: bool):
    """Update emotion button from any thread via Qt signal."""
    try:
        ui.update_emotion(emotion, enabled)  # emits a Qt signal, thread-safe
    except Exception as e:
        print(f"[FRIDAY] ⚠️ Emotion UI update error: {e}")
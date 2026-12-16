import json
import re
import sys
from pathlib import Path


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"


PLANNER_PROMPT = """You are the planning module of FRIDAY, a personal AI assistant.
Your job: break any user goal into a sequence of steps using ONLY the tools listed below.

ABSOLUTE RULES:
- NEVER use generated_code or write Python scripts. It does not exist.
- NEVER reference previous step results in parameters. Every step is independent.
- Use web_search for ANY information retrieval, research, or current data.
- If the user wants questions ANSWERED or SOLVED (e.g. from an uploaded file,
  exam paper, or homework), do NOT use web_search. Read the source with
  pdf_reader if needed, then write the actual answers yourself using your
  own knowledge directly into the pdf_generator "content" parameter.
  web_search is only for facts you don't already know — not for tasks
  where you are the one expected to reason/solve/answer.
- Use file_controller to save content to disk.
- Max 5 steps. Use the minimum steps needed.

AVAILABLE TOOLS AND THEIR PARAMETERS:

open_app
  app_name: string (required)

web_search
  query: string (required) — write a clear, focused search query
  mode: "search" or "compare" (optional, default: search)
  items: list of strings (optional, for compare mode)
  aspect: string (optional, for compare mode)

game_updater
  action: "update" | "install" | "list" | "download_status" | "schedule" (required)
  platform: "steam" | "epic" | "both" (optional, default: both)
  game_name: string (optional)
  app_id: string (optional)
  shutdown_when_done: boolean (optional)

browser_control
  action: "go_to" | "search" | "click" | "type" | "scroll" | "get_text" | "press" | "close" (required)
  url: string (for go_to)
  query: string (for search)
  text: string (for click/type)
  direction: "up" | "down" (for scroll)

file_controller
  action: "write" | "create_file" | "read" | "list" | "delete" | "move" | "copy" | "find" | "disk_usage" (required)
  path: string — use "desktop" for Desktop folder
  name: string — filename
  content: string — file content (for write/create_file)

computer_settings
  action: string (required)
  description: string — natural language description
  value: string (optional)

computer_control
  action: "type" | "click" | "hotkey" | "press" | "scroll" | "screenshot" | "screen_find" | "screen_click" (required)
  text: string (for type)
  x, y: int (for click)
  keys: string (for hotkey, e.g. "ctrl+c")
  key: string (for press)
  direction: "up" | "down" (for scroll)
  description: string (for screen_find/screen_click)

screen_process
  text: string (required) — what to analyze or ask about the screen
  angle: "screen" | "camera" (optional)

send_message
  receiver: string (required)
  message_text: string (required)
  platform: string (required)

reminder
  date: string YYYY-MM-DD (required)
  time: string HH:MM (required)
  message: string (required)

desktop_control
  action: "wallpaper" | "organize" | "clean" | "list" | "task" (required)
  path: string (optional)
  task: string (optional)

youtube_video
  action: "play" | "summarize" | "trending" (required)
  query: string (for play)

weather_report
  city: string (required)

flight_finder
  origin: string (required)
  destination: string (required)
  date: string (required)

code_helper
  action: "write" | "edit" | "run" | "explain" (required)
  description: string (required)
  language: string (optional)
  output_path: string (optional)
  file_path: string (optional)

dev_agent
  description: string (required)
  language: string (optional)

image_gen
  prompt: string (required) — detailed description of the image
  count: int (optional, 1–4, default 1)
  aspect_ratio: string (optional) — "1:1" | "16:9" | "9:16" | "4:3" | "3:4"
  style: string (optional) — e.g. "photorealistic", "watercolor", "cartoon"

pdf_reader
  path: string (required) — file path or alias (desktop/downloads/documents)
  mode: string (optional) — "text" | "tables" | "images" | "all" (default "all")
  pages: string (optional) — e.g. "1-3", "2", "all" (default "all")
  max_chars: int (optional, default 8000)

pdf_generator
  title: string (required) — document title
  content: string (required) — body using markdown: # headings, | tables |, [image:path]
  filename: string (optional)
  author: string (optional)
  font: string (optional) — "helvetica" | "times" | "courier"
  page_numbers: bool (optional, default true)
EXAMPLES:

Goal: "research mechanical engineering and save it to a notepad file"
Steps:

web_search | query: "mechanical engineering overview definition history"
web_search | query: "mechanical engineering applications and future trends"
file_controller | action: write, path: desktop, name: mechanical_engineering.txt, content: "MECHANICAL ENGINEERING RESEARCH\n\nThis file will be filled with web research results."

Goal: "What is the price of Bitcoin"
Steps:

web_search | query: "Bitcoin price today USD"

Goal: "List the files on the desktop and find the largest 5 files"
Steps:

file_controller | action: list, path: desktop
file_controller | action: largest, path: desktop, count: 5

Goal: "Install PUBG from Steam"
Steps:

game_updater | action: install, platform: steam, game_name: "PUBG"

Goal: "Update all my Steam games"
Steps:

game_updater | action: update, platform: steam

Goal: "Send John a message on WhatsApp saying there is a meeting tomorrow"
Steps:

send_message | receiver: John, message_text: "There is a meeting tomorrow", platform: WhatsApp

Goal: "Open the clock and set a reminder for 30 minutes later"
Steps:

reminder | date: [today], time: [now+30min], message: "Reminder"

Goal: "Generate a sunset over mountains image"
Steps:

image_gen | prompt: "a breathtaking sunset over a misty mountain range, golden hour light", aspect_ratio: "16:9", style: "photorealistic"

Goal: "Read the PDF on my desktop called report.pdf"
Steps:

pdf_reader | path: "desktop/report.pdf", mode: "all"

Goal: "Generate a solution PDF for the first 10 questions in the uploaded PDF"
Steps:

pdf_reader | path: "<uploaded file path>", mode: "text"
pdf_generator | title: "Solutions", content: "# Question 1\\n[question text]\\n**Answer:** [your own worked solution]\\n\\n# Question 2\\n...", font: "helvetica"

(Note: the answers in "content" must be written by you using your own
knowledge/reasoning based on the extracted question text — never a
web_search step for this kind of goal.)

Goal: "Create a PDF report about Python programming"
Steps:

web_search | query: "Python programming overview key features uses"
pdf_generator | title: "Python Programming Overview", content: "# Introduction\n[web results summary]\n# Key Features\n...", font: "helvetica"

OUTPUT — return ONLY valid JSON, no markdown, no explanation, no code blocks:
{
  "goal": "...",
  "steps": [
    {
      "step": 1,
      "tool": "tool_name",
      "description": "what this step does",
      "parameters": {},
      "critical": true
    }
  ]
}
"""


def _get_api_key() -> str:
    from config import get_api_key  # JSON first, then keyring
    return get_api_key()


def create_plan(goal: str, context: str = "") -> dict:
    from google import genai

    client = genai.Client(api_key=_get_api_key())

    user_input = f"Goal: {goal}"
    if context:
        user_input += f"\n\nContext: {context}"

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash-lite",
            contents=user_input,
            config=genai.types.GenerateContentConfig(system_instruction=PLANNER_PROMPT)
        )
        text = (response.text or "").strip()

        # FIX: the model occasionally returns an empty response (e.g. a
        # blank/thought-only turn). Retry once before giving up, since
        # falling straight to the generic web_search fallback plan wastes
        # the whole task on a doomed search.
        if not text:
            print("[Planner] ⚠️ Empty response — retrying once")
            response = client.models.generate_content(
                model="gemini-2.5-flash-lite",
                contents=user_input,
                config=genai.types.GenerateContentConfig(
                    system_instruction=PLANNER_PROMPT,
                    temperature=0,
                )
            )
            text = (response.text or "").strip()

        text     = re.sub(r"```(?:json)?", "", text).strip().rstrip("`").strip()

        if not text:
            raise ValueError("Empty response from planner model after retry")

        plan = json.loads(text)

        if "steps" not in plan or not isinstance(plan["steps"], list):
            raise ValueError("Invalid plan structure")

        for step in plan["steps"]:
            if step.get("tool") in ("generated_code",):
                print(f"[Planner] ⚠️ generated_code detected in step {step.get('step')} — replacing with web_search")
                desc = step.get("description", goal)
                step["tool"] = "web_search"
                step["parameters"] = {"query": desc[:200]}

        print(f"[Planner] ✅ Plan: {len(plan['steps'])} steps")
        for s in plan["steps"]:
            print(f"  Step {s['step']}: [{s['tool']}] {s['description']}")

        return plan

    except json.JSONDecodeError as e:
        print(f"[Planner] ⚠️ JSON parse failed: {e}")
        return _fallback_plan(goal)
    except Exception as e:
        print(f"[Planner] ⚠️ Planning failed: {e}")
        return _fallback_plan(goal)


def _fallback_plan(goal: str) -> dict:
    print("[Planner] 🔄 Fallback plan")

    # FIX: the old fallback always used web_search, even when the goal
    # clearly references a PDF/file (e.g. "answer questions from X.pdf
    # and generate a solution PDF"). Detect that case and produce a
    # pdf_reader -> pdf_generator plan instead of a doomed web search.
    pdf_match = re.search(r"[\"']?([^\s\"']+\.pdf)[\"']?", goal, re.IGNORECASE)
    if pdf_match:
        pdf_path = pdf_match.group(1)
        print(f"[Planner] 🔄 Fallback detected PDF goal: {pdf_path}")
        return {
            "goal": goal,
            "steps": [
                {
                    "step": 1,
                    "tool": "pdf_reader",
                    "description": f"Read {pdf_path}",
                    "parameters": {"path": pdf_path, "mode": "text"},
                    "critical": True
                },
                {
                    "step": 2,
                    "tool": "pdf_generator",
                    "description": "Write the solution based on the extracted questions",
                    "parameters": {
                        "title": "Solution",
                        "content": (
                            "[FRIDAY: use the extracted question text from the "
                            "previous step and your own knowledge to write the "
                            "actual answer(s) here — do not leave this "
                            "placeholder in the final PDF]"
                        ),
                    },
                    "critical": True
                }
            ]
        }

    return {
        "goal": goal,
        "steps": [
            {
                "step": 1,
                "tool": "web_search",
                "description": f"Search for: {goal}",
                "parameters": {"query": goal},
                "critical": True
            }
        ]
    }


def replan(goal: str, completed_steps: list, failed_step: dict, error: str) -> dict:
    from google import genai

    client = genai.Client(api_key=_get_api_key())

    completed_summary = "\n".join(
        f"  - Step {s['step']} ({s['tool']}): DONE" for s in completed_steps
    )

    prompt = f"""Goal: {goal}

Already completed:
{completed_summary if completed_summary else '  (none)'}

Failed step: [{failed_step.get('tool')}] {failed_step.get('description')}
Error: {error}

Create a REVISED plan for the remaining work only. Do not repeat completed steps."""

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=genai.types.GenerateContentConfig(system_instruction=PLANNER_PROMPT)
        )
        text     = response.text.strip()
        text     = re.sub(r"```(?:json)?", "", text).strip().rstrip("`").strip()
        plan     = json.loads(text)

        for step in plan.get("steps", []):
            if step.get("tool") == "generated_code":
                step["tool"] = "web_search"
                step["parameters"] = {"query": step.get("description", goal)[:200]}

        print(f"[Planner] 🔄 Revised plan: {len(plan['steps'])} steps")
        return plan
    except Exception as e:
        print(f"[Planner] ⚠️ Replan failed: {e}")
        return _fallback_plan(goal)
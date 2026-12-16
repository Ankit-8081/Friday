"""browser_agent: give FRIDAY a web goal, it drives the browser step by step and reports back.

Loop: observe page (numbered clickable/typeable elements + text) -> Gemini picks one action
-> Playwright executes it -> repeat until done. Runs in a background thread; the result is
spoken when finished. Guards: asks you first, never types into password fields, stops before
anything that looks like paying/booking, and stops on captchas.
"""
import json
import re
import threading

MAX_STEPS = 25
MODEL     = "gemini-2.5-flash"

_BUY   = re.compile(r"\b(pay|payment|purchase|place order|buy now|book now|confirm booking|checkout|complete booking)\b", re.I)
_ROBOT = re.compile(r"(captcha|are you a (human|robot)|verify you are (a )?human|unusual traffic|press (and|&) hold)", re.I)

_OBSERVE_JS = """() => {
  document.querySelectorAll('[data-fr-id]').forEach(e => e.removeAttribute('data-fr-id'));
  const sel = 'a[href],button,input,select,textarea,[role=button],[role=combobox],[role=option],[role=tab],[role=checkbox],[role=link],[role=menuitem],[contenteditable=true]';
  const out = []; let n = 0;
  for (const e of document.querySelectorAll(sel)) {
    const r = e.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || r.bottom < 0 || r.top > innerHeight * 1.5) continue;
    const st = getComputedStyle(e);
    if (st.visibility === 'hidden' || st.display === 'none') continue;
    e.setAttribute('data-fr-id', n);
    const t = (e.getAttribute('aria-label') || e.innerText || e.placeholder || e.title || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
    out.push({id: n, tag: e.tagName.toLowerCase(), type: e.type || e.getAttribute('role') || '', text: t, value: (e.value || '').toString().slice(0, 40)});
    if (++n >= 80) break;
  }
  return out;
}"""


async def observe(page) -> dict:
    """Snapshot of the page the model decides from."""
    elements = await page.evaluate(_OBSERVE_JS)
    try:
        text = (await page.inner_text("body"))[:3000]
    except Exception:
        text = ""
    return {"url": page.url, "title": await page.title(), "elements": elements, "text": text}


async def act(page, a: dict) -> str:
    """Execute one action; returns a short outcome string for the history."""
    kind = a.get("action")
    loc  = page.locator(f'[data-fr-id="{a.get("id")}"]').first if a.get("id") is not None else None
    try:
        if kind == "go_to":
            await page.goto(a["url"], wait_until="domcontentloaded", timeout=30_000)
        elif kind == "click":
            label = await loc.evaluate("e => (e.innerText || e.getAttribute('aria-label') || e.value || '')")
            if _BUY.search(label or ""):
                return "STOP_PAYMENT: " + (label or "")[:60]
            await loc.click(timeout=6_000)
        elif kind == "type":
            if (await loc.get_attribute("type")) == "password":
                return "STOP_PASSWORD"
            await loc.click(timeout=6_000)
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")
            await page.keyboard.type(str(a.get("text", "")), delay=40)
            if a.get("submit"):
                await page.keyboard.press("Enter")
        elif kind == "press":
            await page.keyboard.press(a.get("key", "Enter"))
        elif kind == "scroll":
            await page.mouse.wheel(0, 700 if a.get("direction", "down") == "down" else -700)
        elif kind == "wait":
            await page.wait_for_timeout(min(int(a.get("seconds", 2)), 5) * 1000)
        else:
            return f"unknown action {kind!r}"
        await page.wait_for_timeout(1200)  # let the page react
        return "ok"
    except Exception as e:
        return f"failed: {str(e)[:120]}"


def _prompt(goal: str, obs: dict, history: list[str], step: int) -> str:
    els = "\n".join(f'[{e["id"]}] <{e["tag"]}{" " + e["type"] if e["type"] else ""}> {e["text"]}'
                    + (f' = "{e["value"]}"' if e["value"] else "") for e in obs["elements"])
    return f"""You control a web browser to achieve this goal: {goal}

Step {step}/{MAX_STEPS}. Current page: {obs['url']}  (title: {obs['title']})
Recent actions:
{chr(10).join(history[-6:]) or '(none yet)'}

Interactive elements (use the number as "id"):
{els}

Visible page text (truncated):
{obs['text']}

Reply with ONE JSON object, nothing else:
{{"thought": "short reason",
  "action": "go_to" | "click" | "type" | "press" | "scroll" | "wait" | "done",
  "id": <element number for click/type>, "text": "<for type>", "submit": true|false,
  "url": "<for go_to>", "key": "<for press>", "direction": "down|up",
  "result": "<for done: the final answer for the user, with concrete numbers/names>"}}

Rules: prefer a direct URL when you know the site's pattern (e.g. Skyscanner:
https://www.skyscanner.co.in/transport/flights/<from_iata>/<to_iata>/<yymmdd>/<yymmdd>/ ).
Dates must match exactly what the user asked. Dismiss cookie banners. Never log in, enter passwords
or payment details, and never press a pay/book/confirm button. When the goal is met (or impossible),
use action "done" and put what you found in "result"."""


def _decide(model, prompt: str) -> dict:
    text = model.generate_content(prompt).text
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {"action": "wait", "seconds": 1}


def _run(goal: str, notify_raw) -> None:
    notify = lambda text: notify_raw(f"Task '{goal[:80]}': {text}")  # say which task this answers
    from actions.browser_control import _registry
    from agent.llm import get_model
    model, history, last, repeats = get_model(MODEL), [], None, 0
    from actions.browser_control import task_lock
    try:
      with task_lock:  # queued behind any other browser task
          sess = _registry.get(None)
          page = sess.run(sess._get_page(), timeout=60)
          for step in range(1, MAX_STEPS + 1):
              obs = sess.run(observe(page), timeout=30)
              if _ROBOT.search(obs["text"]):
                  notify(f"The site is asking for a human check, so I stopped at: {obs['url']}. "
                         "The browser is left open for you.")
                  return
              a = _decide(model, _prompt(goal, obs, history, step))
              print(f"[BrowserAgent] {step}: {a.get('action')} {a.get('thought', '')[:80]}")
              if a.get("action") == "done":
                  notify(a.get("result") or "Finished, but I found no result.")
                  return
              key = json.dumps({k: a.get(k) for k in ("action", "id", "text", "url")}, sort_keys=True)
              repeats = repeats + 1 if key == last else 0
              last = key
              if repeats >= 2:
                  notify("I got stuck repeating the same step, so I stopped. The browser is left open.")
                  return
              outcome = sess.run(act(page, a), timeout=60)
              history.append(f"{step}. {a.get('action')} {a.get('id', a.get('url', ''))} -> {outcome}")
              if outcome.startswith("STOP_"):
                  notify("I stopped before a payment/login step; it needs you. The browser is left open.")
                  return
              page = sess.run(sess._get_page(), timeout=30)  # a click may have opened a new tab
          notify("I ran out of steps before finishing. The browser is left open at the last page.")
    except Exception as e:
        notify(f"The browser task failed: {e}")


def browser_agent(parameters: dict, notify=None, **_) -> str:
    """Start the task in the background; `notify(text)` is called with the final report."""
    goal = (parameters or {}).get("goal", "").strip()
    if not goal:
        return "Tell me what to do in the browser, sir."
    from agent.safety import approve
    if not approve("Let FRIDAY control the browser", goal[:400]):
        return "Denied by user."
    threading.Thread(target=_run, args=(goal, notify or print), daemon=True).start()
    return "On it. I'm working in the browser and will tell you the result."

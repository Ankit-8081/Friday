#flight_finder.py
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from config import is_windows, is_mac, is_linux

def _get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = _get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"


def _get_api_key() -> str:
    from config import get_api_key  # JSON first, then keyring
    return get_api_key()


_MONTH_MAP: dict[str, int] = {

    "january": 1, "february": 2, "march": 3,     "april": 4,
    "may": 5,     "june": 6,     "july": 7,       "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "ocak": 1,  "şubat": 2,  "mart": 3,   "nisan": 4,
    "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
    "eylül": 9, "ekim": 10,  "kasım": 11, "aralık": 12,
}

_RELATIVE_MAP_KEYS = {
    "today", "bugün",
    "tomorrow", "yarın",
}


def _parse_date(raw: str) -> str | None:

    raw   = raw.strip()
    lower = raw.lower()
    today = datetime.now()

    if re.match(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass

    relative = {
        "today": today, "bugün": today,
        "tomorrow": today + timedelta(days=1),
        "yarın":    today + timedelta(days=1),
    }
    for key, val in relative.items():
        if key in lower:
            return val.strftime("%Y-%m-%d")

    try:
        from agent.llm import get_model
        model    = get_model("gemini-2.5-flash-lite")
        response = model.generate_content(
            f"Today is {today.strftime('%Y-%m-%d')}. "
            f"Convert this date expression to YYYY-MM-DD: '{raw}'. "
            f"Return ONLY the date string, nothing else."
        )
        result = response.text.strip()
        if re.match(r"\d{4}-\d{2}-\d{2}", result):
            return result
    except Exception as e:
        print(f"[FlightFinder] ⚠️ Gemini date parse failed: {e}")

    for month_name, month_num in _MONTH_MAP.items():
        if month_name in lower:
            day_match = re.search(r"\d{1,2}", raw)
            if day_match:
                day  = int(day_match.group())
                year = today.year if month_num >= today.month else today.year + 1
                return f"{year}-{month_num:02d}-{day:02d}"

    print(f"[FlightFinder] ⚠️ Could not parse date '{raw}'.")
    return None  # caller asks the user instead of guessing

_CABIN_CODE: dict[str, str] = {
    "economy":  "1",
    "premium":  "2",
    "business": "3",
    "first":    "4",
}


def _resolve_places(origin: str, destination: str) -> tuple[dict, dict, str]:
    """-> (origin, destination, problem). Each place is {"city", "iata"}; problem is "" when all is clear."""
    from agent.llm import get_model
    prompt = (
        "Resolve two places for a flight search. Return ONLY JSON:\n"
        '{"origin":{"city":"","iata":""},"destination":{"city":"","iata":""},"problem":""}\n'
        f'Origin: "{origin}"\nDestination: "{destination}"\n'
        "Rules: iata is the 3-letter code of the main airport (use the metro code such as LON, NYC, PAR "
        "only if the user gave a city with several airports). Indian names and short forms count "
        "(Trichy=TRZ, Bombay=BOM, Vizag=VTZ, Lucknow=LKO). If a place is unknown or truly ambiguous "
        '(e.g. "Springfield"), leave its iata empty and explain in "problem" in one short sentence. '
        'If origin and destination are the same place, explain in "problem".'
    )
    try:
        text = re.sub(r"```(?:json)?", "", get_model("gemini-2.5-flash").generate_content(prompt).text).strip().strip("`")
        data = json.loads(text)
        o, d = data["origin"], data["destination"]
    except Exception as e:
        print(f"[FlightFinder] ⚠️ place resolution failed: {e}")
        return {}, {}, "I couldn't work out those airports."
    problem = (data.get("problem") or "").strip()
    for p in (o, d):
        p["iata"] = (p.get("iata") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", p["iata"]):
            problem = problem or f"I'm not sure which airport you mean by {p.get('city') or 'one of the places'}."
    if not problem and o["iata"] == d["iata"]:
        problem = "Origin and destination are the same."
    return o, d, problem


def _build_google_flights_url(
    origin:      str,
    destination: str,
    date:        str,
    return_date: str | None = None,
    passengers:  int        = 1,
    cabin:       str        = "economy",
) -> str:
    from urllib.parse import quote_plus
    # Natural-language query: Google Flights parses route, dates, cabin and passengers itself.
    # (The old hard-coded `tfs=` token pinned every search to one 2025 route/date.)
    q = f"Flights from {origin} to {destination} on {date}"  # origin/destination are IATA codes here
    if return_date:
        q += f" returning {return_date}"
    q += f" {cabin} class {passengers} adult{'s' if passengers > 1 else ''}"
    return f"https://www.google.com/travel/flights?q={quote_plus(q)}&hl=en&gl=IN&curr=INR"


def _search_flights_browser(
    origin:      str,
    destination: str,
    date:        str,
    return_date: str | None,
    passengers:  int,
    cabin:       str,
) -> tuple[str, str]:
    import time
    from actions.browser_control import browser_control

    url = _build_google_flights_url(
        origin, destination, date, return_date, passengers, cabin
    )

    print(f"[FlightFinder] 🌐 Opening: {url}")
    # Results render late; poll until prices and durations appear (max ~40 s).
    # Nav/search-form text comes first, so read a large slice of the page.
    browser_control({"action": "go_to", "url": url})
    raw, reopened = "", False
    for _ in range(8):
        time.sleep(5)
        raw = browser_control({"action": "get_text", "max_chars": 30000}) or ""
        if raw.startswith(("Browser error", "Could not get page text")):
            if reopened:
                break  # window keeps dying; give up with the error text
            reopened = True  # browser window was closed: restart it and reload once
            browser_control({"action": "close"})
            browser_control({"action": "go_to", "url": url})
            continue
        if re.search(r"[₹$€£]\s?\d", raw) and re.search(r"\d\s?hr", raw):
            break
    if raw.startswith(("Browser error", "Could not get page text")):
        raw = ""
    return raw, url

def _parse_flights_with_gemini(
    raw_text:    str,
    origin:      str,
    destination: str,
    date:        str,
) -> list[dict]:
    from agent.llm import get_model
    model = get_model(
        model_name="gemini-2.5-flash",
        system_instruction=(
            "You are a flight data extraction expert. "
            "Extract flight information from raw webpage text. "
            "Return ONLY valid JSON — no markdown, no explanation."
        ),
    )

    prompt = (
        f"Extract flight options from {origin} to {destination} on {date} "
        f"from this Google Flights page text:\n\n{raw_text[:25000]}\n\n"
        f"Include both the Best and Other flights sections. Return a JSON array of up to 12 flights:\n"
        f'[{{"airline":"...","departure":"HH:MM","arrival":"HH:MM",'
        f'"duration":"Xh Ym","stops":0,"price":"...","currency":"INR"}}]\n'
        f"If no flights found, return: []"
    )

    try:
        response = model.generate_content(prompt)
        text     = re.sub(r"```(?:json)?", "", response.text).strip().rstrip("`").strip()
        flights  = json.loads(text)
        return flights if isinstance(flights, list) else []
    except Exception as e:
        print(f"[FlightFinder] ⚠️ Gemini parse failed: {e}")
        return []

def _format_spoken(
    flights:     list[dict],
    origin:      str,
    destination: str,
    date:        str,
) -> str:
    if not flights:
        return (
            f"I couldn't find any flights from {origin} to {destination} "
            f"on {date}, sir. The page may not have loaded correctly."
        )

    lines = [f"Here are the top flights from {origin} to {destination} on {date}, sir."]

    for i, f in enumerate(flights[:5], 1):
        airline   = f.get("airline",   "Unknown airline")
        departure = f.get("departure", "--:--")
        arrival   = f.get("arrival",   "--:--")
        duration  = f.get("duration",  "")
        stops     = f.get("stops",     0)
        price     = f.get("price",     "")
        currency  = f.get("currency",  "")

        stop_str  = "non-stop" if stops == 0 else f"{stops} stop{'s' if stops > 1 else ''}"
        price_str = f"{price} {currency}".strip() if price else "price unavailable"
        dur_str   = f", {duration}" if duration else ""

        lines.append(
            f"Option {i}: {airline}, departing {departure}, "
            f"arriving {arrival}{dur_str}, {stop_str}, {price_str}."
        )

    # Cheapest — strip non-digits for comparison
    priced = [f for f in flights if f.get("price")]
    if priced:
        cheapest = min(
            priced,
            key=lambda x: int(re.sub(r"[^\d]", "", str(x["price"])) or "999999"),
        )
        lines.append(
            f"The cheapest of {len(flights)} flights I found is {cheapest.get('airline')} "
            f"at {cheapest.get('price')} {cheapest.get('currency', '')}."
        )

    return " ".join(lines)


def _format_text_report(
    flights:     list[dict],
    origin:      str,
    destination: str,
    date:        str,
    return_date: str | None,
    page_url:    str,
) -> str:
    lines = [
        "FRIDAY — Flight Search Results",
        "─" * 50,
        f"Route     : {origin} → {destination}",
        f"Date      : {date}",
    ]
    if return_date:
        lines.append(f"Return    : {return_date}")
    lines += [
        f"Searched  : {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"Source    : {page_url}",
        "─" * 50,
        "",
    ]

    if not flights:
        lines.append("No flights found.")
    else:
        for i, f in enumerate(flights, 1):
            stops    = f.get("stops", 0)
            stop_str = "Non-stop" if stops == 0 else f"{stops} stop(s)"
            lines += [
                f"Flight {i}:",
                f"  Airline   : {f.get('airline',   'N/A')}",
                f"  Departure : {f.get('departure', 'N/A')}",
                f"  Arrival   : {f.get('arrival',   'N/A')}",
                f"  Duration  : {f.get('duration',  'N/A')}",
                f"  Stops     : {stop_str}",
                f"  Price     : {f.get('price', 'N/A')} {f.get('currency', '')}",
                "",
            ]

    return "\n".join(lines)

def _save_to_desktop(content: str, origin: str, destination: str) -> str:
    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"flights_{origin}_{destination}_{ts}.txt".replace(" ", "_")
    desktop  = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    filepath = desktop / filename

    filepath.write_text(content, encoding="utf-8")
    print(f"[FlightFinder] 💾 Saved: {filepath}")

    try:
        if is_windows():
            subprocess.Popen(["notepad.exe", str(filepath)])
        elif is_mac():
            subprocess.Popen(["open", "-t", str(filepath)])
        else:
            subprocess.Popen(["xdg-open", str(filepath)])
    except Exception as e:
        print(f"[FlightFinder] ⚠️ Could not open text editor: {e}")

    return str(filepath)


def _page_matches(raw: str, *places: dict) -> bool:
    """The loaded page must mention both places (code or city), else it is stale or wrong."""
    low = raw.lower()
    return all(p["iata"].lower() in low or (p.get("city") or "~").split()[0].lower() in low for p in places)


def flight_finder(parameters: dict, player=None, speak=None, **_) -> str:
    params = parameters or {}

    origin_in   = params.get("origin",      "").strip()
    dest_in     = params.get("destination", "").strip()
    date_raw    = params.get("date",        "").strip()
    return_raw  = (params.get("return_date") or "").strip()
    passengers  = max(1, int(params.get("passengers", 1)))
    cabin       = params.get("cabin", "economy").strip().lower()
    save        = bool(params.get("save", False))

    # Never guess: a missing or unclear detail comes back as a question for the user.
    missing = [n for n, v in (("departure city", origin_in), ("arrival city", dest_in), ("departure date", date_raw)) if not v]
    if missing:
        return "I still need the " + " and the ".join(missing) + " before I can search. Ask the user."

    if cabin not in _CABIN_CODE:
        cabin = "economy"

    date        = _parse_date(date_raw)
    return_date = _parse_date(return_raw) if return_raw else None
    today       = datetime.now().strftime("%Y-%m-%d")
    if not date:
        return f"I couldn't understand the date '{date_raw}'. Ask the user for the exact departure date."
    if return_raw and not return_date:
        return f"I couldn't understand the return date '{return_raw}'. Ask the user for the exact return date."
    if date < today:
        return f"The departure date {date} is in the past. Ask the user for a future date."
    if return_date and return_date < date:
        return f"The return date {return_date} is before the departure date {date}. Ask the user to confirm both dates."

    o, d, problem = _resolve_places(origin_in, dest_in)
    if problem:
        return f"{problem} Ask the user to clarify the departure and arrival cities."

    summary = (f"{o['city']} ({o['iata']}) to {d['city']} ({d['iata']}), departing {date}"
               f"{', returning ' + return_date if return_date else ', one way'}, "
               f"{passengers} passenger{'s' if passengers > 1 else ''}, {cabin}")
    if speak:
        speak(f"Searching: {summary}.")
    print(f"[FlightFinder] ▶️ {summary}")

    try:
        from actions.browser_control import task_lock
        with task_lock:  # one browser task at a time, so searches can't overwrite each other's page
            raw_text, page_url = _search_flights_browser(
                o["iata"], d["iata"], date, return_date, passengers, cabin
            )

        if not raw_text:
            return "Could not retrieve flight data, sir. The page may not have loaded."
        if not _page_matches(raw_text, o, d):
            return (f"The page that loaded doesn't show {o['iata']} to {d['iata']}, so I won't report it. "
                    "Try again or check the browser window.")

        if speak:
            speak("Analysing the results now, sir.")

        flights = _parse_flights_with_gemini(raw_text, f"{o['city']} ({o['iata']})", f"{d['city']} ({d['iata']})", date)
        spoken  = f"Search: {summary}. " + _format_spoken(flights, o["iata"], d["iata"], date)

        if speak:
            speak(spoken)

        result = spoken

        if save and flights:
            report     = _format_text_report(flights, o["iata"], d["iata"], date, return_date, page_url)
            saved_path = _save_to_desktop(report, o["iata"], d["iata"])
            result    += f" Results saved to Desktop: {saved_path}"

        return result

    except Exception as e:
        print(f"[FlightFinder] ❌ {e}")
        return f"Flight search failed, sir: {e}"

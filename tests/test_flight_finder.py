"""Run: python tests/test_flight_finder.py  (offline: Gemini and the browser are stubbed)."""
import sys, pathlib, json
from datetime import datetime, timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from types import SimpleNamespace
import agent.llm as llm
from actions import flight_finder as ff

def day(n): return (datetime.now() + timedelta(days=n)).strftime("%Y-%m-%d")

places = {"origin": {"city": "Lucknow", "iata": "lko"}, "destination": {"city": "Tiruchirappalli", "iata": "TRZ"}, "problem": ""}
replies = {}
class Fake:
    def generate_content(self, prompt):
        if "Resolve two places" in prompt: return SimpleNamespace(text=json.dumps(replies.get("places", places)))
        if "Extract flight options" in prompt: return SimpleNamespace(text=json.dumps(replies["flights"]))
        return SimpleNamespace(text="not a date")
llm.get_model = lambda *a, **k: Fake()

PAGE = "Lucknow Tiruchirappalli 1 stop 3 hr 10 min ₹9,500"
ff._search_flights_browser = lambda *a: (replies.get("page", PAGE), "http://x")
replies["flights"] = [{"airline": "IndiGo", "departure": "08:00", "arrival": "11:10", "duration": "3h 10m", "stops": 1, "price": "9500", "currency": "INR"}]
ok = dict(origin="Lucknow", destination="Trichy", date=day(10), return_date=day(16))

assert "departure city" in ff.flight_finder({"destination": "x", "date": day(1)})
assert "arrival city" in ff.flight_finder({"origin": "x", "date": day(1)})
assert "departure date" in ff.flight_finder({"origin": "x", "destination": "y"})
assert "couldn't understand the date" in ff.flight_finder({**ok, "date": "sometime soon"})
assert "in the past" in ff.flight_finder({**ok, "date": day(-3)})
assert "before the departure" in ff.flight_finder({**ok, "return_date": day(5)})
replies["places"] = {**places, "destination": {"city": "Springfield", "iata": ""}}
assert "not sure which airport" in ff.flight_finder(ok)
replies["places"] = {**places, "problem": "Origin and destination are the same."}
assert "same" in ff.flight_finder(ok)
replies.pop("places")

out = ff.flight_finder(ok)                                   # happy path echoes the full details
assert "Lucknow (LKO)" in out and "Tiruchirappalli (TRZ)" in out and day(10) in out and day(16) in out, out
replies["page"] = "Delhi Mumbai 2 hr ₹5,000"                 # stale/wrong page is not reported
assert "won't report" in ff.flight_finder(ok)
print("flight_finder tests passed")

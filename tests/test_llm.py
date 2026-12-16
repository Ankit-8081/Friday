"""Run: python tests/test_llm.py  (offline: the API call is stubbed)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from types import SimpleNamespace
from google.genai import types
from agent import llm

seen = {}
class FakeModels:
    def generate_content(self, model, contents, config):
        seen.update(model=model, contents=contents, config=config)
        return SimpleNamespace(text=None)  # blocked reply
llm._client = SimpleNamespace(models=FakeModels())

m = llm.get_model("gemini-2.5-flash", system_instruction="be brief")
r = m.generate_content(["hi", {"mime_type": "audio/wav", "data": b"\x00\x01"}])
assert r.text == ""                                   # None becomes ""
assert seen["model"] == "gemini-2.5-flash"
assert seen["config"].system_instruction == "be brief"
assert seen["contents"][0] == "hi"
assert isinstance(seen["contents"][1], types.Part)    # legacy blob converted
llm.get_model(model_name="x").generate_content("plain")
assert seen["contents"] == "plain" and seen["config"] is None
print("llm tests passed")

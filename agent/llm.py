"""One place for plain (non-Live) Gemini calls, on the current google-genai SDK.

Keeps the old `model.generate_content(...).text` shape so callers stay small.
"""
from google import genai
from google.genai import types

from config import get_api_key

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=get_api_key())
    return _client


def _convert(contents):
    """Legacy inline blobs {"mime_type","data"} -> Part; str and PIL images pass through."""
    if isinstance(contents, list):
        return [_convert(c) for c in contents]
    if isinstance(contents, dict) and "mime_type" in contents and "data" in contents:
        return types.Part.from_bytes(data=contents["data"], mime_type=contents["mime_type"])
    return contents


class _Response:
    def __init__(self, resp):
        self.raw = resp
        self.text = resp.text or ""  # blocked/empty replies give "", not None


class _Model:
    def __init__(self, model_name: str, system_instruction: str | None = None):
        self.model_name = model_name
        self._config = (types.GenerateContentConfig(system_instruction=system_instruction)
                        if system_instruction else None)

    def generate_content(self, contents):
        resp = _get_client().models.generate_content(
            model=self.model_name, contents=_convert(contents), config=self._config)
        return _Response(resp)


def get_model(model_name: str, system_instruction: str | None = None) -> _Model:
    return _Model(model_name, system_instruction)

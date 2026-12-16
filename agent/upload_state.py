"""
agent/upload_state.py — tracks the most recently uploaded file.

Why this exists:
Previously, when a file was dropped/uploaded, FRIDAY only told the model
the filename (not the path), and the path itself was only used to attach
raw bytes for that one Gemini turn. A few turns later, when the model
needed to call an action like pdf_reader (which requires a `path` param),
it had no path to fill in and asked the user for it — even though the
file was right there.

This module gives a single, simple place to store "the last file the
user uploaded" so any action that needs a path can fall back to it.
"""

_last_uploaded_path: str | None = None


def set_last_upload(path: str) -> None:
    """Call this whenever a file is dropped/uploaded."""
    global _last_uploaded_path
    _last_uploaded_path = path


def get_last_upload() -> str | None:
    """Returns the most recently uploaded file path, or None if none yet."""
    return _last_uploaded_path


def clear_last_upload() -> None:
    global _last_uploaded_path
    _last_uploaded_path = None

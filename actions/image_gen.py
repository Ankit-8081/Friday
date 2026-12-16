"""
image_gen.py — FRIDAY Image Generation
Primary: Gemini gemini-2.5-flash-image (free tier)
Fallback: Pollinations.ai (free, no key, no quota)
Save path: ~/Downloads/FRIDAY/images/
"""
import json
import re
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime

PREVIEW_SENTINEL = "__IMGPREVIEW__:"

_RATIO_SIZES = {
    "1:1":  (1024, 1024),
    "16:9": (1344, 768),
    "9:16": (768,  1344),
    "4:3":  (1152, 864),
    "3:4":  (864,  1152),
    "3:2":  (1224, 816),
    "2:3":  (816,  1224),
}

_REALISM = "DSLR photo, 85mm lens, natural lighting, photorealistic, sharp focus, 8k resolution"


def _get_output_dir() -> Path:
    folder = Path.home() / "Downloads" / "FRIDAY" / "images"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _get_api_key() -> str:
    from config import get_api_key  # JSON first, then keyring
    return get_api_key()


def _safe_filename(prompt: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", prompt.lower())
    slug = re.sub(r"\s+", "_", slug.strip())[:40].rstrip("_")
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{slug}_{ts}"


def _gemini_generate(full_prompt: str, count: int, base_name: str) -> list[str]:
    """Try Gemini gemini-2.5-flash-image. Returns list of tmp_paths or raises."""
    from google import genai
    from google.genai import types as gtypes

    client = genai.Client(api_key=_get_api_key())
    tmp_paths = []

    for idx in range(count):
        response = client.models.generate_content(
            model="gemini-2.5-flash-image",
            contents=full_prompt,
            config=gtypes.GenerateContentConfig(
                response_modalities=["IMAGE", "TEXT"],
            ),
        )

        print(f"[ImageGen] Gemini response parts: {[type(p).__name__ for p in response.parts]}")
        img_bytes = None
        for part in response.parts:
            if hasattr(part, "inline_data") and part.inline_data:
                img_bytes = part.inline_data.data
                print(f"[ImageGen] Got image bytes: {len(img_bytes)} bytes")
                break
            elif hasattr(part, "text") and part.text:
                print(f"[ImageGen] Gemini text part: {part.text[:120]}")

        if not img_bytes:
            raise ValueError(f"No image data in Gemini response for image {idx+1}")

        suffix = f"_{idx+1}" if count > 1 else ""
        tmp    = Path(tempfile.gettempdir()) / f"friday_img_{base_name}{suffix}.png"
        tmp.write_bytes(img_bytes)
        tmp_paths.append(str(tmp))
        print(f"[ImageGen] 🖼 Gemini image ready: {tmp.name}")

    return tmp_paths


def _pollinations_generate(full_prompt: str, count: int, base_name: str,
                           aspect_ratio: str) -> list[str]:
    """Fallback: Pollinations.ai — free, no key needed."""
    import random
    width, height = _RATIO_SIZES.get(aspect_ratio, (1024, 1024))
    base_seed     = random.randint(1, 999999)
    tmp_paths     = []

    for idx in range(count):
        seed    = base_seed + idx
        suffix  = f"_{idx+1}" if count > 1 else ""
        encoded = urllib.parse.quote(full_prompt, safe="")
        url     = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            f"?width={width}&height={height}"
            f"&model=flux-realism&seed={seed}&nologo=true&enhance=true"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "FRIDAY-AI/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            img_bytes = resp.read()

        if not (img_bytes[:4] == b'\x89PNG' or img_bytes[:2] == b'\xff\xd8'):
            raise ValueError(f"Pollinations returned non-image: {img_bytes[:80]}")

        tmp = Path(tempfile.gettempdir()) / f"friday_img_{base_name}{suffix}.png"
        tmp.write_bytes(img_bytes)
        tmp_paths.append(str(tmp))
        print(f"[ImageGen] 🖼 Pollinations image ready: {tmp.name}")

    return tmp_paths


def image_gen(parameters: dict, **_) -> str:
    """
    Generate images. Tries Gemini first, falls back to Pollinations on failure.

    parameters:
        prompt      : str — what to generate (required)
        count       : int — 1–4 (default 1)
        aspect_ratio: str — "1:1"|"16:9"|"9:16"|"4:3"|"3:4" (default "1:1")
        style       : str — optional style hint
    """
    prompt       = parameters.get("prompt", "").strip()
    count        = min(max(int(parameters.get("count", 1)), 1), 4)
    aspect_ratio = parameters.get("aspect_ratio", "1:1")
    style        = parameters.get("style", "").strip()

    if not prompt:
        return "Error: prompt is required for image generation."

    if aspect_ratio not in _RATIO_SIZES:
        aspect_ratio = "1:1"

    full_prompt = f"{prompt}, {style}, {_REALISM}" if style else f"{prompt}, {_REALISM}"
    base_name   = _safe_filename(prompt)

    # ── Try Gemini first ──────────────────────────────────────────────────────
    print(f"[ImageGen] 🚀 Trying Gemini for: {prompt[:60]}")
    try:
        tmp_paths = _gemini_generate(full_prompt, count, base_name)
        print(f"[ImageGen] ✅ Gemini succeeded — {len(tmp_paths)} image(s)")
        return PREVIEW_SENTINEL + "gemini:" + "|".join(tmp_paths)

    except Exception as e:
        print(f"[ImageGen] ❌ Gemini failed: {e}")
        print(f"[ImageGen] 🔄 Falling back to Pollinations...")

    # ── Fallback: Pollinations ────────────────────────────────────────────────
    try:
        tmp_paths = _pollinations_generate(full_prompt, count, base_name, aspect_ratio)
        print(f"[ImageGen] ✅ Pollinations succeeded — {len(tmp_paths)} image(s)")
        return PREVIEW_SENTINEL + "pollinations:" + "|".join(tmp_paths)

    except Exception as e:
        print(f"[ImageGen] ❌ Pollinations also failed: {e}")
        return f"Image generation failed on both Gemini and Pollinations: {e}"


def save_image(tmp_path: str) -> str:
    """Called by UI when user clicks Download."""
    src = Path(tmp_path)
    if not src.exists():
        return f"Temp file gone: {tmp_path}"
    out_dir  = _get_output_dir()
    out_name = src.name.replace("friday_img_", "")
    dst      = out_dir / out_name
    dst.write_bytes(src.read_bytes())
    print(f"[ImageGen] 💾 Saved: {dst}")
    return str(dst)
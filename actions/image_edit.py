"""
actions/image_edit.py — FRIDAY Image Editing
Primary:  Clipdrop API (100 free edits/day, true img2img, no GPU needed)
Fallback: Gemini vision description → Pollinations generation
Save path: ~/Downloads/FRIDAY/images/edited/
"""
import json
import re
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from datetime import datetime

PREVIEW_SENTINEL  = "__IMGPREVIEW__:"
_VALID_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def _get_output_dir() -> Path:
    folder = Path.home() / "Downloads" / "FRIDAY" / "images" / "edited"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _get_config() -> dict:
    from config import get_config
    return get_config()


def _get_mime(path: Path) -> str:
    return {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png",  ".webp": "image/webp",
        ".gif": "image/gif",  ".bmp":  "image/bmp",
    }.get(path.suffix.lower(), "image/png")


def _safe_filename(prompt: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", prompt.lower())
    slug = re.sub(r"\s+", "_", slug.strip())[:40].rstrip("_")
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"edited_{slug}_{ts}.png"


# ── Clipdrop img2img ──────────────────────────────────────────────────────────

def _clipdrop_edit(img_path: Path, prompt: str, api_key: str) -> bytes:
    """
    Uses Clipdrop's reimagine/image-to-image API.
    Preserves the structure and composition of the original image
    while applying the text prompt as a style/content guide.
    """
    import urllib.request
    import io

    img_bytes = img_path.read_bytes()
    mime      = _get_mime(img_path)
    filename  = img_path.name

    # Build multipart form data
    boundary = "FRIDAYBoundary1234567890"
    body     = b""

    def _field(name, value):
        return (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()

    def _file_field(name, fname, data, mime_type):
        header = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"; filename="{fname}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode()
        return header + data + b"\r\n"

    body += _field("prompt", prompt)
    body += _file_field("image_file", filename, img_bytes, mime)
    body += f"--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        "https://clipdrop-api.co/reimagine/v1/reimagine",
        data=body,
        headers={
            "x-api-key":    api_key,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        result = resp.read()

    if not (result[:4] == b'\x89PNG' or result[:2] == b'\xff\xd8'):
        raise ValueError(f"Clipdrop returned non-image: {result[:120]}")

    return result


# ── Pollinations fallback with Gemini vision prompt engineering ───────────────

def _describe_image_gemini(img_path: Path, api_key: str) -> str:
    """Use Gemini vision to get a detailed description of the original image."""
    from google import genai
    from google.genai import types as gtypes

    client    = genai.Client(api_key=api_key)
    img_bytes = img_path.read_bytes()
    mime      = _get_mime(img_path)

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[
            gtypes.Part(inline_data=gtypes.Blob(mime_type=mime, data=img_bytes)),
            gtypes.Part(text=(
                "Describe this image in precise detail for recreating it as an image generation prompt. "
                "Include: main subjects and their appearance, background, colors, lighting, "
                "mood, camera angle, art style. Be specific. Single dense paragraph, max 120 words."
            )),
        ],
    )
    return response.text.strip()


def _build_edit_prompt_gemini(description: str, edit_instruction: str, api_key: str) -> str:
    """Ask Gemini to merge the description + edit into a precise generation prompt."""
    from google import genai

    client   = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=(
            f"You are an expert image generation prompt writer.\n\n"
            f"Original image description:\n{description}\n\n"
            f"Edit instruction: {edit_instruction}\n\n"
            f"Write a single image generation prompt that recreates the original image "
            f"but with ONLY the requested edit applied. Keep everything else identical. "
            f"Be very specific about what stays the same. Max 150 words. "
            f"Return only the prompt, no explanation."
        ),
    )
    return response.text.strip()


def _pollinations_edit(img_path: Path, prompt: str, gemini_key: str) -> bytes:
    """Fallback: Gemini vision description + Pollinations generation."""
    import random

    print("[ImageEdit] 🔍 Analyzing original image with Gemini vision...")
    try:
        description   = _describe_image_gemini(img_path, gemini_key)
        merged_prompt = _build_edit_prompt_gemini(description, prompt, gemini_key)
        print(f"[ImageEdit] 🎨 Merged prompt: {merged_prompt[:80]}...")
    except Exception as e:
        print(f"[ImageEdit] ⚠️ Vision analysis failed ({e}), using raw prompt")
        merged_prompt = prompt

    final_prompt = (
        f"{merged_prompt}, "
        f"DSLR photo, 85mm lens, natural lighting, photorealistic, sharp focus, 8k"
    )
    seed    = random.randint(1, 999999)
    encoded = urllib.parse.quote(final_prompt, safe="")
    url     = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width=1024&height=1024&model=flux-realism&seed={seed}&nologo=true&enhance=true"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "FRIDAY-AI/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = resp.read()

    if not (data[:4] == b'\x89PNG' or data[:2] == b'\xff\xd8'):
        raise ValueError("Pollinations returned non-image data")

    return data


# ── Main function ─────────────────────────────────────────────────────────────

def image_edit(parameters: dict, **_) -> str:
    """
    Edit an existing image based on a text prompt.

    parameters:
        image_path : str — path to the image file to edit (required)
        prompt     : str — what to change in the image (required)
    """
    image_path_str = parameters.get("image_path", "").strip()
    prompt         = parameters.get("prompt", "").strip()

    if not prompt:
        return "Error: prompt is required — describe what you want to change."

    if not image_path_str:
        return "__NEEDS_IMAGE__"

    # Resolve path
    img_path = Path(image_path_str)
    if not img_path.exists():
        for search in [
            Path.home() / "Desktop"   / image_path_str,
            Path.home() / "Downloads" / image_path_str,
            Path.home() / "Downloads" / "FRIDAY" / "images" / image_path_str,
        ]:
            if search.exists():
                img_path = search
                break
        else:
            return f"Image not found: {image_path_str}"

    if img_path.suffix.lower() not in _VALID_EXTENSIONS:
        return f"Unsupported format: {img_path.suffix}. Use PNG, JPG, or WEBP."

    cfg          = _get_config()
    clipdrop_key = cfg.get("clipdrop_api_key", "").strip()
    gemini_key   = cfg.get("gemini_api_key", "").strip()

    out_path = _get_output_dir() / _safe_filename(prompt)

    # ── Primary: Clipdrop ─────────────────────────────────────────────────────
    if clipdrop_key:
        print(f"[ImageEdit] 🚀 Trying Clipdrop: {prompt[:60]}")
        try:
            edited = _clipdrop_edit(img_path, prompt, clipdrop_key)
            out_path.write_bytes(edited)
            tmp = Path(tempfile.gettempdir()) / f"friday_img_{out_path.name}"
            tmp.write_bytes(edited)
            print(f"[ImageEdit] ✅ Clipdrop succeeded")
            return PREVIEW_SENTINEL + "clipdrop:" + str(tmp)
        except Exception as e:
            print(f"[ImageEdit] ❌ Clipdrop failed: {e}")
    else:
        print("[ImageEdit] ℹ️ No Clipdrop key — skipping to fallback")

    # ── Fallback: Pollinations + Gemini vision ────────────────────────────────
    if gemini_key:
        print(f"[ImageEdit] 🔄 Trying Pollinations fallback...")
        try:
            edited = _pollinations_edit(img_path, prompt, gemini_key)
            out_path.write_bytes(edited)
            tmp = Path(tempfile.gettempdir()) / f"friday_img_{out_path.name}"
            tmp.write_bytes(edited)
            print(f"[ImageEdit] ✅ Pollinations fallback succeeded")
            return PREVIEW_SENTINEL + "pollinations:" + str(tmp)
        except Exception as e:
            print(f"[ImageEdit] ❌ Pollinations also failed: {e}")

    return (
        "Image editing failed. "
        "Add a Clipdrop API key in Settings for best results (100 free edits/day). "
        "Get one free at clipdrop.co/apis"
    )
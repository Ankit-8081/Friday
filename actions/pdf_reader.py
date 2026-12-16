"""
pdf_reader.py — FRIDAY PDF Reader
Extracts text, tables, and embedded images from PDF files.
Images are saved to ~/FRIDAY Downloads/images/pdf_extracted/
"""
import io
import re
from pathlib import Path


def _resolve_path(path_str: str) -> Path | None:
    """Resolve common aliases like 'desktop', 'downloads', 'documents'."""
    p = path_str.strip()
    aliases = {
        "desktop":   Path.home() / "Desktop",
        "downloads": Path.home() / "Downloads",
        "documents": Path.home() / "Documents",
    }
    if p.lower() in aliases:
        return aliases[p.lower()]
    return Path(p)


def _extract_images_from_pdf(pdf_path: Path, out_dir: Path) -> list[str]:
    """Extract embedded images from a PDF using pypdf."""
    saved = []
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(pdf_path))
        img_dir = out_dir / "pdf_extracted" / pdf_path.stem
        img_dir.mkdir(parents=True, exist_ok=True)
        idx = 0
        for page_num, page in enumerate(reader.pages):
            for img_obj in page.images:
                ext      = "png" if img_obj.image.format == "PNG" else "jpg"
                out_path = img_dir / f"page{page_num+1}_img{idx+1}.{ext}"
                out_path.write_bytes(img_obj.data)
                saved.append(str(out_path))
                idx += 1
    except Exception as e:
        print(f"[PDFReader] ⚠️ Image extraction error: {e}")
    return saved


def _extract_tables(text: str) -> list[str]:
    """
    Heuristic table detection — finds lines that look like tabular data
    (multiple whitespace-separated columns on consecutive lines).
    Returns a list of detected table blocks as strings.
    """
    lines  = text.splitlines()
    tables = []
    buf    = []

    for line in lines:
        # A "table row" has 2+ fields separated by 2+ spaces or tabs
        cols = re.split(r"  +|\t", line.strip())
        if len(cols) >= 2 and line.strip():
            buf.append(line)
        else:
            if len(buf) >= 3:   # at least 3 rows = likely a table
                tables.append("\n".join(buf))
            buf = []

    if len(buf) >= 3:
        tables.append("\n".join(buf))

    return tables


def pdf_reader(parameters: dict, **_) -> str:
    """
    Read a PDF and extract text, tables, and/or images.

    parameters:
        path          : str  — file path or alias (required)
        mode          : str  — "text" | "tables" | "images" | "all" (default "all")
        pages         : str  — page range e.g. "1-3", "2", "all" (default "all")
        max_chars     : int  — max characters of text to return (default 8000)
    """
    path_str  = parameters.get("path", "").strip()
    mode      = parameters.get("mode", "all").lower()
    pages_str = parameters.get("pages", "all").strip()
    max_chars = int(parameters.get("max_chars", 8000))

    if not path_str:
        return "Error: path is required for pdf_reader."

    pdf_path = _resolve_path(path_str)
    if not pdf_path or not pdf_path.exists():
        # Try searching Desktop and Downloads
        for search_dir in [Path.home() / "Desktop", Path.home() / "Downloads",
                           Path.home() / "Documents"]:
            candidate = search_dir / path_str
            if candidate.exists():
                pdf_path = candidate
                break
        else:
            return f"PDF not found: {path_str}"

    if pdf_path.suffix.lower() != ".pdf":
        return f"File is not a PDF: {pdf_path.name}"

    try:
        from pypdf import PdfReader
    except ImportError:
        return "pypdf not installed. Run: pip install pypdf"

    try:
        reader    = PdfReader(str(pdf_path))
        total_pgs = len(reader.pages)

        # ── Page range ──────────────────────────────────────────────────────
        if pages_str == "all":
            page_indices = list(range(total_pgs))
        elif "-" in pages_str:
            start, end   = pages_str.split("-", 1)
            page_indices = list(range(int(start) - 1, min(int(end), total_pgs)))
        else:
            pg = int(pages_str) - 1
            page_indices = [pg] if 0 <= pg < total_pgs else list(range(total_pgs))

        # ── Text extraction ──────────────────────────────────────────────────
        text_parts = []
        for i in page_indices:
            page_text = reader.pages[i].extract_text() or ""
            if page_text.strip():
                text_parts.append(f"[Page {i+1}]\n{page_text.strip()}")

        full_text = "\n\n".join(text_parts)

        result_parts = []
        result_parts.append(f"📄 {pdf_path.name}  —  {total_pgs} pages total, "
                            f"reading pages {[i+1 for i in page_indices]}")

        # ── Mode: text ───────────────────────────────────────────────────────
        if mode in ("text", "all"):
            if full_text.strip():
                excerpt = full_text[:max_chars]
                if len(full_text) > max_chars:
                    excerpt += f"\n\n[...truncated — {len(full_text) - max_chars} more chars]"
                result_parts.append(f"\n--- EXTRACTED TEXT ---\n{excerpt}")
            else:
                result_parts.append("\n[No selectable text found — PDF may be scanned/image-based]")

        # ── Mode: tables ─────────────────────────────────────────────────────
        if mode in ("tables", "all"):
            tables = _extract_tables(full_text)
            if tables:
                tbl_text = "\n\n".join(f"Table {i+1}:\n{t}" for i, t in enumerate(tables[:10]))
                result_parts.append(f"\n--- DETECTED TABLES ({len(tables)}) ---\n{tbl_text}")
            else:
                result_parts.append("\n[No tables detected]")

        # ── Mode: images ─────────────────────────────────────────────────────
        if mode in ("images", "all"):
            img_out_dir = Path.home() / "Downloads" / "FRIDAY" / "images"
            saved_imgs  = _extract_images_from_pdf(pdf_path, img_out_dir)
            if saved_imgs:
                img_list = "\n".join(f"  {p}" for p in saved_imgs[:20])
                result_parts.append(
                    f"\n--- EXTRACTED IMAGES ({len(saved_imgs)}) ---\n{img_list}"
                )
                if len(saved_imgs) > 20:
                    result_parts.append(f"  ...and {len(saved_imgs) - 20} more")
            else:
                result_parts.append("\n[No embedded images found]")

        return "\n".join(result_parts)

    except Exception as e:
        return f"PDF read failed: {e}"
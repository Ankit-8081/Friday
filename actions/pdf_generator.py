"""
pdf_generator.py — FRIDAY PDF Generator
Creates styled PDFs with headers, body text, bullet lists, tables, and images.
Properly handles **bold**, *italic*, bullet points (- / *), and LaTeX math ($...$).
Saves to ~/Downloads/FRIDAY/pdfs/
"""
import re
from pathlib import Path
from datetime import datetime


def _get_output_dir() -> Path:
    folder = Path.home() / "Downloads" / "FRIDAY" / "pdfs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _safe_filename(title: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", title.lower())
    slug = re.sub(r"\s+", "_", slug.strip())[:40].rstrip("_")
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{slug}_{ts}.pdf"


# ── LaTeX math → readable text ────────────────────────────────────────────────

def _render_math(expr: str) -> str:
    """Convert a LaTeX math expression to readable unicode text."""
    import re as _re

    def _extract_braced(s, pos):
        """Extract content of {...} starting at pos (which must be '{').
        Returns (inner_content, end_pos_after_closing_brace)."""
        assert s[pos] == '{', f"Expected '{{' at pos {pos}, got {s[pos]!r}"
        depth = 0
        for i in range(pos, len(s)):
            if s[i] == '{':
                depth += 1
            elif s[i] == '}':
                depth -= 1
                if depth == 0:
                    return s[pos+1:i], i+1
        return s[pos+1:], len(s)

    def _replace_cmd2(s, cmd, fn):
        """Replace \\cmd{arg1}{arg2} using brace-depth-aware extraction."""
        out = []
        i = 0
        pat = _re.compile(r'\\' + cmd + r'(?![a-zA-Z])')
        while i < len(s):
            m = pat.search(s, i)
            if not m:
                out.append(s[i:])
                break
            out.append(s[i:m.start()])
            j = m.end()
            # skip optional whitespace
            while j < len(s) and s[j] == ' ':
                j += 1
            if j >= len(s) or s[j] != '{':
                out.append(m.group())
                i = m.end()
                continue
            arg1, j = _extract_braced(s, j)
            while j < len(s) and s[j] == ' ':
                j += 1
            if j >= len(s) or s[j] != '{':
                # only one arg
                out.append(fn(arg1, ''))
                i = j
                continue
            arg2, j = _extract_braced(s, j)
            out.append(fn(arg1, arg2))
            i = j
        return ''.join(out)

    def _replace_cmd1(s, cmd, fn):
        """Replace \\cmd{arg} using brace-depth-aware extraction."""
        out = []
        i = 0
        pat = _re.compile(r'\\' + cmd + r'(?![a-zA-Z])')
        while i < len(s):
            m = pat.search(s, i)
            if not m:
                out.append(s[i:])
                break
            out.append(s[i:m.start()])
            j = m.end()
            while j < len(s) and s[j] == ' ':
                j += 1
            if j >= len(s) or s[j] != '{':
                out.append(m.group())
                i = m.end()
                continue
            arg, j = _extract_braced(s, j)
            out.append(fn(arg))
            i = j
        return ''.join(out)

    s = expr.strip()

    # --- Pass 1: commands that need brace-depth-aware extraction ---

    # \text{...} -> inner (recurse to handle nested)
    s = _replace_cmd1(s, 'text',        lambda a: a)
    s = _replace_cmd1(s, 'mathrm',      lambda a: a)
    s = _replace_cmd1(s, 'mathbf',      lambda a: a)
    s = _replace_cmd1(s, 'mathit',      lambda a: a)
    s = _replace_cmd1(s, 'mathcal',     lambda a: a)
    s = _replace_cmd1(s, 'operatorname',lambda a: a)

    # \binom / \dbinom{n}{k} -> C(n,k)
    s = _replace_cmd2(s, 'binom',  lambda a,b: f'C({_render_math(a)},{_render_math(b)})')
    s = _replace_cmd2(s, 'dbinom', lambda a,b: f'C({_render_math(a)},{_render_math(b)})')

    # \sqrt{x} -> √(x)
    s = _replace_cmd1(s, 'sqrt', lambda a: f'\u221a({_render_math(a)})')

    # \frac{a}{b} -> (a)/(b)
    s = _replace_cmd2(s, 'frac',  lambda a,b: f'({_render_math(a)})/({_render_math(b)})')
    s = _replace_cmd2(s, 'dfrac', lambda a,b: f'({_render_math(a)})/({_render_math(b)})')
    s = _replace_cmd2(s, 'tfrac', lambda a,b: f'({_render_math(a)})/({_render_math(b)})')

    # \bar{x}, \hat{x}, \tilde{x}, \vec{x}
    s = _replace_cmd1(s, 'bar',   lambda a: f'{a}-bar')
    s = _replace_cmd1(s, 'hat',   lambda a: f'{a}-hat')
    s = _replace_cmd1(s, 'tilde', lambda a: f'{a}~')
    s = _replace_cmd1(s, 'vec',   lambda a: f'{a}-vec')
    s = _replace_cmd1(s, 'overline',  lambda a: f'{a}-bar')
    s = _replace_cmd1(s, 'underline', lambda a: f'{a}')
    s = _replace_cmd1(s, 'underbrace',lambda a: f'{a}')
    s = _replace_cmd1(s, 'overbrace', lambda a: f'{a}')

    # --- Pass 2: regex-based replacements ---

    # \sum with bounds
    s = _re.sub(r'\\sum_\{([^}]*)\}\^\{([^}]*)\}', lambda m: f'\u03a3({m.group(1)}\u2192{m.group(2)})', s)
    s = _re.sub(r'\\sum_\{([^}]*)\}',               lambda m: f'\u03a3({m.group(1)})', s)
    s = _re.sub(r'\\sum\^\{([^}]*)\}',              lambda m: f'\u03a3(\u2192{m.group(1)})', s)
    s = _re.sub(r'\\sum\b', '\u03a3', s)

    # \prod, \int
    s = _re.sub(r'\\prod\b', '\u220f', s)
    s = _re.sub(r'\\int_\{([^}]*)\}\^\{([^}]*)\}', lambda m: f'\u222b({m.group(1)}\u2192{m.group(2)})', s)
    s = _re.sub(r'\\int\b', '\u222b', s)

    # \lim
    s = _re.sub(r'\\lim_\{([^}]*)\}', lambda m: f'lim({m.group(1)})', s)
    s = _re.sub(r'\\lim\b', 'lim', s)

    # Subscript/superscript braces
    s = _re.sub(r'_\{([^}]+)\}',  r'_\1', s)
    s = _re.sub(r'\^\{([^}]+)\}', r'^\1', s)

    # Math functions
    for fn in ['arcsin','arccos','arctan','sinh','cosh','tanh',
               'sin','cos','tan','cot','sec','csc',
               'log','ln','exp','max','min','sup','inf',
               'det','dim','gcd','lcm','Pr','mod','choose']:
        s = _re.sub(r'\\' + fn + r'\b', fn, s)

    # Greek letters (longer first)
    _GREEK = [
        ('epsilon','\u03b5'),('upsilon','\u03c5'),('lambda','\u03bb'),('Lambda','\u039b'),
        ('alpha','\u03b1'),  ('beta','\u03b2'),   ('gamma','\u03b3'),  ('delta','\u03b4'),
        ('Delta','\u0394'),  ('Gamma','\u0393'),  ('theta','\u03b8'),  ('Theta','\u0398'),
        ('iota','\u03b9'),   ('kappa','\u03ba'),  ('mu','\u03bc'),     ('nu','\u03bd'),
        ('xi','\u03be'),     ('pi','\u03c0'),     ('Pi','\u03a0'),     ('rho','\u03c1'),
        ('sigma','\u03c3'),  ('Sigma','\u03a3'),  ('tau','\u03c4'),    ('phi','\u03c6'),
        ('chi','\u03c7'),    ('psi','\u03c8'),    ('omega','\u03c9'),  ('Omega','\u03a9'),
        ('eta','\u03b7'),    ('zeta','\u03b6'),
    ]
    for name, sym in _GREEK:
        s = _re.sub(r'\\' + name + r'\b', sym, s)

    # \sigma^2
    s = _re.sub(r'\\sigma\^2', '\u03c3\u00b2', s)
    s = _re.sub(r'\\sigma\b',  '\u03c3', s)

    # Operators
    _OPS = [
        (r'\\times',  '\u00d7'),(r'\\cdot',   '\u00b7'),(r'\\pm',    '\u00b1'),
        (r'\\mp',     '\u2213'),(r'\\leq',    '\u2264'),(r'\\geq',   '\u2265'),
        (r'\\neq',    '\u2260'),(r'\\approx', '\u2248'),(r'\\equiv', '\u2261'),
        (r'\\propto', '\u221d'),(r'\\cup',    '\u222a'),(r'\\cap',   '\u2229'),
        (r'\\in\b',   '\u2208'),(r'\\notin',  '\u2209'),(r'\\subset','\u2282'),
        (r'\\subseteq','\u2286'),(r'\\emptyset','\u2205'),(r'\\infty','\u221e'),
        (r'\\partial','\u2202'),(r'\\nabla',  '\u2207'),(r'\\forall','\u2200'),
        (r'\\exists', '\u2203'),(r'\\rightarrow','\u2192'),(r'\\leftarrow','\u2190'),
        (r'\\Rightarrow','\u21d2'),(r'\\Leftarrow','\u21d0'),
        (r'\\leftrightarrow','\u2194'),
        (r'\\ldots',  '\u2026'),(r'\\cdots',  '\u22ef'),(r'\\vdots', '\u22ee'),
        (r'\\left\s*\(','('),(r'\\right\s*\)',')'),
        (r'\\left\s*\[','['),(r'\\right\s*\]',']'),
        (r'\\left\s*\{','{'),(r'\\right\s*\}','}'),
        (r'\\lvert','|'),(r'\\rvert','|'),(r'\\mid\b','|'),
        (r'\\neg\b','\u00ac'),
    ]
    for pat, sym in _OPS:
        s = _re.sub(pat, sym, s)

    # Superscripts for single chars
    _SUP = {'0':'\u2070','1':'\u00b9','2':'\u00b2','3':'\u00b3','4':'\u2074',
            '5':'\u2075','6':'\u2076','7':'\u2077','8':'\u2078','9':'\u2079',
            'n':'\u207f','i':'\u2071'}
    s = _re.sub(r'\^([0-9ni])\b', lambda m: _SUP.get(m.group(1), '^'+m.group(1)), s)

    # Strip remaining \command -> command
    s = _re.sub(r'\\([a-zA-Z]+)\b', r'\1', s)
    s = _re.sub(r'\\([^a-zA-Z\s])',  r'\1', s)
    s = s.replace('\\', '')

    # Strip leftover bare braces
    for _ in range(4):
        s = _re.sub(r'\{([^{}]*)\}', r'\1', s)
    s = _re.sub(r'[{}]', '', s)

    return s.strip()


def _process_math_in_text(text: str) -> str:
    """Replace all $...$ and $$...$$ blocks with rendered unicode math.
    Restores control characters that Python produces from single-backslash
    LaTeX sequences (e.g. Gemini sends \bar which Python reads as backspace 0x08).
    """
    import re as _re2

    # Map control chars back to the backslash+letter that Gemini intended
    _CTRL = [
        ('\x08', '\\b'),   # backspace <- \bar, \bbox
        ('\x0c', '\\f'),   # formfeed  <- \frac
        ('\x0b', '\\v'),   # vtab      <- \vec
        ('\x09', '\\t'),   # tab       <- \tau, \text
        ('\x0d', '\\r'),   # CR        <- \rho, \right
    ]

    def _restore_ctrl(m):
        inner = m.group(1)
        for ctrl, bs in _CTRL:
            inner = inner.replace(ctrl, bs)
        return '$' + inner + '$'

    # Restore inside math blocks only
    text = _re2.sub(r'\$(.+?)\$', _restore_ctrl, text, flags=_re2.S)

    text = _re2.sub(r'\$\$(.+?)\$\$', lambda m: '  [' + _render_math(m.group(1)) + ']', text, flags=_re2.S)
    text = _re2.sub(r'\$(.+?)\$',       lambda m: _render_math(m.group(1)),                text, flags=_re2.S)
    return text


def _md_to_rl(text: str, bold_font: str, italic_font: str) -> str:
    """
    Convert markdown inline formatting to ReportLab XML tags.
    Handles **bold**, *italic*, and escapes special XML chars.
    """
    # Escape ReportLab XML special chars first (except & which we handle last)
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    # Bold **...**
    text = re.sub(r"\*\*(.+?)\*\*", rf'<font name="{bold_font}">\1</font>', text)
    # Italic *...*  (single star, not double)
    text = re.sub(r"\*(.+?)\*",     rf'<font name="{italic_font}">\1</font>', text)
    # Fix & last
    text = text.replace("&", "&amp;").replace("&amp;lt;", "&lt;").replace("&amp;gt;", "&gt;")
    # Undo double-escaping from bold/italic font tags
    text = re.sub(r'&amp;(quot|apos|lt|gt|amp);', r'&\1;', text)
    return text


# ── Content parser ────────────────────────────────────────────────────────────
def _parse_content(content: str) -> list[dict]:
    """
    Parse content into typed blocks:
      # / ## / ###       → heading (level 1/2/3)
      - text / * text    → bullet item
      1. text / 1) text  → numbered item
      | col | col |      → table row
      [image:path]       → image
      blank line         → spacer
      anything else      → paragraph
    Consecutive bullet/numbered lines are grouped into one block.
    """
    import re as _re
    blocks = []
    lines  = content.splitlines()
    i      = 0

    while i < len(lines):
        line     = lines[i]
        stripped = line.strip()

        # Heading
        m = _re.match(r'^(#{1,3})\s+(.+)', stripped)
        if m:
            blocks.append({'type': 'heading', 'level': len(m.group(1)),
                           'text': m.group(2).strip()})
            i += 1
            continue

        # Table rows
        if stripped.startswith('|'):
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                row = [c.strip() for c in lines[i].strip().strip('|').split('|')]
                if not all(_re.match(r'^[-:]+$', c) for c in row if c):
                    rows.append(row)
                i += 1
            if rows:
                blocks.append({'type': 'table', 'rows': rows})
            continue

        # Image tag [image:path]
        m = _re.match(r'^\[image:(.+?)\]$', stripped)
        if m:
            blocks.append({'type': 'image', 'path': m.group(1).strip()})
            i += 1
            continue

        # Blank line
        if not stripped:
            blocks.append({'type': 'spacer'})
            i += 1
            continue

        # Bullet items: lines starting with - or * (but not **)
        if _re.match(r'^[-*]\s+', stripped) and not stripped.startswith('**'):
            items = []
            while i < len(lines):
                s = lines[i].strip()
                m = _re.match(r'^[-*]\s+(.+)', s)
                if m and not s.startswith('**'):
                    items.append(m.group(1).strip())
                    i += 1
                else:
                    break
            if items:
                blocks.append({'type': 'bullets', 'items': items})
            continue

        # Numbered list: lines starting with "1." / "1)" / "(1)"
        m = _re.match(r'^(?:\(?\d+[.)]\)?\s+)(.+)', stripped)
        if m:
            items = []
            while i < len(lines):
                s  = lines[i].strip()
                mn = _re.match(r'^(?:\(?\d+[.)]\)?\s+)(.+)', s)
                if mn:
                    items.append(mn.group(1).strip())
                    i += 1
                else:
                    break
            if items:
                blocks.append({'type': 'numbered', 'items': items})
            continue

        # Paragraph — collect consecutive non-special lines
        para_lines = []
        while i < len(lines):
            s = lines[i].strip()
            if (not s
                    or s.startswith('#')
                    or s.startswith('|')
                    or _re.match(r'^\[image:.+?\]$', s)
                    or (_re.match(r'^[-*]\s+', s) and not s.startswith('**'))
                    or _re.match(r'^(?:\(?\d+[.)]\)?\s+)', s)):
                break
            para_lines.append(s)
            i += 1
        if para_lines:
            blocks.append({'type': 'paragraph', 'text': ' '.join(para_lines)})

    return blocks


def pdf_generator(parameters: dict, **_) -> str:
    """
    Generate a styled PDF document.

    parameters:
        title        : str  — document title (required)
        content      : str  — body using markdown: # headings, - bullets,
                              | tables |, [image:path], **bold**, $math$
        filename     : str  — output filename without extension (optional)
        author       : str  — footer author name (optional, default "FRIDAY")
        font         : str  — "helvetica" | "times" | "courier" (default "helvetica")
        page_numbers : bool — show page numbers (default True)
    """
    title        = parameters.get("title", "Document").strip()
    content      = parameters.get("content", "").strip()
    filename     = parameters.get("filename", "").strip()
    author       = parameters.get("author", "FRIDAY").strip()
    font_choice  = parameters.get("font", "helvetica").lower()
    page_numbers = parameters.get("page_numbers", True)

    if not content:
        return "Error: content is required for pdf_generator."

    # Sanitize: replace unicode combining/modifier chars that ReportLab
    # built-in fonts cannot render (they show as black boxes).
    # These can arrive directly from Gemini as literal unicode.
    _UNSAFE_RANGES = [
        (0x0300, 0x036f),   # Combining Diacritical Marks (overline, macron, etc.)
        (0x1dc0, 0x1dff),   # Combining Diacritical Marks Supplement
        (0x20d0, 0x20ff),   # Combining Diacritical Marks for Symbols
        (0xfe20, 0xfe2f),   # Combining Half Marks
    ]
    # Also map specific known problem chars to safe alternatives
    _CHAR_MAP = {
        '̄': '-bar',   # combining macron  x̄ -> x-bar
        '̅': '-bar',   # combining overline x̅ -> x-bar
        '̂': '-hat',   # combining circumflex x̂ -> x-hat
        '̃': '~',      # combining tilde x̃ -> x~
        '́': "'",      # combining acute
        '̀': '`',      # combining grave
        '̇': '.',      # combining dot above
        '̈': '.',      # combining diaeresis/umlaut
    }
    def _sanitize(text: str) -> str:
        out = []
        for c in text:
            if c in _CHAR_MAP:
                out.append(_CHAR_MAP[c])
            elif any(lo <= ord(c) <= hi for lo, hi in _UNSAFE_RANGES):
                pass  # drop unrecognised combining chars
            else:
                out.append(c)
        return ''.join(out)
    content = _sanitize(content)

    # Pre-process: render all $math$ before anything else
    content = _process_math_in_text(content)

    FONTS = {
        "helvetica": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"),
        "times":     ("Times-Roman", "Times-Bold", "Times-Italic"),
        "courier":   ("Courier",  "Courier-Bold",  "Courier-Oblique"),
    }
    base_font, bold_font, italic_font = FONTS.get(font_choice, FONTS["helvetica"])

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles    import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units     import mm
        from reportlab.lib           import colors
        from reportlab.platypus      import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
            HRFlowable, KeepTogether, Image as RLImage, ListFlowable, ListItem,
        )
        from reportlab.lib.enums     import TA_CENTER, TA_LEFT, TA_JUSTIFY
    except ImportError:
        return "reportlab not installed. Run: pip install reportlab"

    out_dir  = _get_output_dir()
    out_path = out_dir / _safe_filename(filename or title)

    # ── Colours ───────────────────────────────────────────────────────────────
    ACCENT    = colors.HexColor("#1a1a2e")
    SUBACCENT = colors.HexColor("#16213e")
    DARK3     = colors.HexColor("#334155")
    LIGHT_BG  = colors.HexColor("#f0f4f8")
    MID_GRAY  = colors.HexColor("#888888")
    MATH_BG   = colors.HexColor("#f8f9fa")
    MATH_FG   = colors.HexColor("#1e3a5f")

    def _style(name, parent="Normal", **kw) -> ParagraphStyle:
        return ParagraphStyle(name, parent=getSampleStyleSheet()[parent], **kw)

    style_title    = _style("FTitle",    fontName=bold_font,   fontSize=24,
                            textColor=ACCENT,    alignment=TA_CENTER, spaceAfter=6,  leading=30)
    style_subtitle = _style("FSubtitle", fontName=italic_font, fontSize=10,
                            textColor=MID_GRAY,  alignment=TA_CENTER, spaceAfter=20)
    style_h1       = _style("FH1",       fontName=bold_font,   fontSize=16,
                            textColor=ACCENT,    spaceBefore=16, spaceAfter=6,  leading=20)
    style_h2       = _style("FH2",       fontName=bold_font,   fontSize=13,
                            textColor=SUBACCENT, spaceBefore=12, spaceAfter=4,  leading=16)
    style_h3       = _style("FH3",       fontName=bold_font,   fontSize=11,
                            textColor=DARK3,     spaceBefore=8,  spaceAfter=3)
    style_body     = _style("FBody",     fontName=base_font,   fontSize=10,
                            leading=16, spaceAfter=8, alignment=TA_JUSTIFY)
    style_bullet   = _style("FBullet",   fontName=base_font,   fontSize=10,
                            leading=15, spaceAfter=3, leftIndent=12)
    style_math     = _style("FMath",     fontName="Courier",   fontSize=10,
                            textColor=MATH_FG,   leading=15, spaceAfter=6,
                            leftIndent=16, rightIndent=16,
                            backColor=MATH_BG,   borderPadding=(4, 8, 4, 8))
    style_cell     = _style("FCell",     fontName=base_font,   fontSize=9,  leading=12)
    style_hcell    = _style("FHCell",    fontName=bold_font,   fontSize=9,
                            textColor=colors.white, leading=12)

    W, H   = A4
    MARGIN = 20 * mm
    _pg    = [0]

    def _on_page(canvas, doc):
        _pg[0] += 1
        canvas.saveState()
        canvas.setFont(base_font, 8)
        canvas.setFillColor(MID_GRAY)
        canvas.drawString(MARGIN, 12 * mm, f"{title}  ·  {author}")
        if page_numbers:
            canvas.drawRightString(W - MARGIN, 12 * mm, f"Page {_pg[0]}")
        # thin footer rule
        canvas.setStrokeColor(colors.HexColor("#e2e8f0"))
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN, 16 * mm, W - MARGIN, 16 * mm)
        canvas.restoreState()

    # ── Build story ───────────────────────────────────────────────────────────
    story = []
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(title, style_title))
    story.append(Paragraph(
        f"Generated by FRIDAY  ·  {datetime.now().strftime('%B %d, %Y')}",
        style_subtitle,
    ))
    story.append(HRFlowable(width="100%", thickness=2, color=ACCENT, spaceAfter=14))

    def _para(text: str, style) -> Paragraph:
        """Apply markdown inline formatting then return a Paragraph.
        Strips any combining/modifier unicode chars that slipped through —
        ReportLab built-in fonts render these as black boxes.
        """
        # Final safety strip before handing to ReportLab
        safe = ''.join(
            _CHAR_MAP.get(c, '' if any(lo <= ord(c) <= hi for lo, hi in _UNSAFE_RANGES) else c)
            for c in text
        )
        return Paragraph(_md_to_rl(safe, bold_font, italic_font), style)

    for block in _parse_content(content):
        btype = block["type"]

        if btype == "heading":
            lvl   = block["level"]
            style = {1: style_h1, 2: style_h2, 3: style_h3}.get(lvl, style_h2)
            story.append(_para(block["text"], style))
            if lvl == 1:
                story.append(HRFlowable(
                    width="100%", thickness=0.5,
                    color=colors.HexColor("#cbd5e1"), spaceAfter=6,
                ))

        elif btype == "paragraph":
            story.append(_para(block["text"], style_body))

        elif btype == "spacer":
            story.append(Spacer(1, 4 * mm))

        elif btype == "bullets":
            items = [
                ListItem(_para(item, style_bullet), leftIndent=20, bulletColor=ACCENT)
                for item in block["items"]
            ]
            story.append(ListFlowable(
                items,
                bulletType="bullet",
                bulletFontName=bold_font,
                bulletFontSize=10,
                bulletColor=ACCENT,
                leftIndent=16,
                spaceAfter=8,
            ))

        elif btype == "numbered":
            items = [
                ListItem(_para(item, style_bullet), leftIndent=20, bulletColor=ACCENT,
                         value=idx+1)
                for idx, item in enumerate(block["items"])
            ]
            story.append(ListFlowable(
                items,
                bulletType="1",
                bulletFontName=base_font,
                bulletFontSize=10,
                bulletColor=ACCENT,
                leftIndent=16,
                spaceAfter=8,
            ))

        elif btype == "table":
            rows   = block["rows"]
            if not rows:
                continue
            header = rows[0]
            body   = rows[1:] if len(rows) > 1 else []

            tbl_data = [[Paragraph(c, style_hcell) for c in header]]
            for row in body:
                row = (row + [""] * len(header))[:len(header)]
                tbl_data.append([Paragraph(c, style_cell) for c in row])

            col_w = (W - 2 * MARGIN) / max(len(header), 1)
            tbl   = Table(tbl_data, colWidths=[col_w] * len(header), repeatRows=1)
            tbl.setStyle(TableStyle([
                ("BACKGROUND",     (0, 0), (-1,  0), ACCENT),
                ("TEXTCOLOR",      (0, 0), (-1,  0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("GRID",           (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING",     (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING",  (0, 0), (-1, -1), 5),
                ("LEFTPADDING",    (0, 0), (-1, -1), 6),
            ]))
            story.append(KeepTogether([tbl, Spacer(1, 6 * mm)]))

        elif btype == "image":
            img_path = Path(block["path"])
            if img_path.exists():
                try:
                    max_w = W - 2 * MARGIN
                    story.append(KeepTogether([
                        RLImage(str(img_path), width=max_w, height=max_w * 0.6),
                        Spacer(1, 4 * mm),
                    ]))
                except Exception as e:
                    story.append(_para(f"[Image load failed: {e}]", style_body))
            else:
                story.append(_para(f"[Image not found: {block['path']}]", style_body))

    # ── Render ────────────────────────────────────────────────────────────────
    doc = SimpleDocTemplate(
        str(out_path), pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN,  bottomMargin=22 * mm,
        title=title, author=author,
    )
    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)

    kb = out_path.stat().st_size // 1024
    return f"Done — PDF saved to: {out_path}  ({kb} KB)"
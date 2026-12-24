"""Turn policy files into section-aware chunks.

Insurance wordings have two shapes that naive fixed-size chunking destroys:
  * benefit tables  -> each row becomes one chunk with its column headers attached
  * numbered clauses -> text stays with its section path ("5 Exclusions > 5.2 Dental")
"""
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

MAX_WORDS = 220
OVERLAP_WORDS = 40
SUPPORTED = {".pdf", ".docx", ".txt", ".md"}


@dataclass
class Chunk:
    text: str
    section: str
    kind: str
    page: int | None = None


@dataclass
class Parsed:
    chunks: list[Chunk]
    pages: int | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Item:
    """One element in reading order."""
    type: str  # heading | orphan | text | row
    text: str
    page: int | None = None
    level: int = 0


KINDS = [
    ("exclusion", r"exclu|not covered|not insured|we (do|will) not (cover|pay)"),
    ("waiting_period", r"waiting (?:period|time)|pre-?existing"),
    ("definition", r"definition|glossary|meaning of"),
    ("claims", r"claim|reimbursement procedure"),
    ("coverage", r"cover|benefit|insured|schedule|limit"),
]


def classify(section: str) -> str:
    """Exclusions win over everything: "5 Exclusions > 5.2 Dental benefit" is an exclusion."""
    return next((kind for kind, pattern in KINDS if re.search(pattern, section.lower())), "general")


NUMBERED = re.compile(r"^(?:section|part|article|clause)?\s*(\d+(?:\.\d+)*)[.):\-–]?\s+(?=\S)", re.I)


def _numbered_level(line: str) -> int | None:
    """Heading level for short numbered titles; None for body text."""
    m = NUMBERED.match(line)
    if not m:
        return None
    rest = line[m.end():].strip()
    if len(rest.split()) > 10 or rest.endswith((".", ";", ",")) or not rest[:1].isupper():
        return None
    return m.group(1).count(".") + 1


def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\u00ad", "")).strip()


# ---------- tables ----------

def table_rows(raw: list[list[str | None]], header: list[str] | None = None):
    """Return (header, [row text]). In pdfplumber None means 'part of a merged cell'."""
    rows = [r for r in raw if any(clean(c) for c in r)]
    if not rows:
        return header, []
    first = [clean(c) for c in rows[0]]
    if header is None or first == header:
        looks_like_header = (
            len(rows) > 1 and all(first) and all(len(c.split()) <= 8 for c in first)
            and not any(re.search(r"\d{3,}|%", c) for c in first)
        )
        if first == header or looks_like_header:
            header, rows = first, rows[1:]
        else:
            header = [""] * len(first)
    out, group, prev = [], "", None
    for raw_row in rows:
        row = list(raw_row)
        filled = [c for c in row if clean(c)]
        if len(row) > 2 and len(filled) == 1 and clean(row[0]) and all(c is None for c in row[1:]):
            group, prev = clean(row[0]), None  # a banner row such as "Outpatient benefits"
            continue
        for i, cell in enumerate(row):
            if cell is not None:
                continue
            if i >= 2 and row[i - 1] is not None:
                row[i] = row[i - 1]  # horizontally merged: same value for both plans
            elif prev is not None:
                row[i] = prev[i]  # vertically merged
        prev = row
        parts = [f"{h}: {clean(c)}" if h else clean(c) for h, c in zip(header, row) if clean(c)]
        out.append((f"{group} | " if group else "") + " | ".join(parts))
    return header, out


# ---------- readers ----------

def _read_pdf(path: Path) -> tuple[list[_Item], int, list[str]]:
    import pdfplumber

    pages, warnings, empty = [], [], []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            tables = [t for t in page.find_tables() if len(t.rows) > 1 and len(t.columns) > 1]

            def outside(obj, boxes=[t.bbox for t in tables]):
                x, y = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
                return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)

            lines = []
            for ln in page.filter(lambda o: o["object_type"] != "char" or outside(o)).extract_text_lines():
                text = clean(ln["text"])
                if text:
                    chars = ln["chars"]
                    lines.append({
                        "top": ln["top"], "text": text,
                        "size": statistics.median(c["size"] for c in chars),
                        "bold": sum("bold" in c["fontname"].lower() for c in chars) > 0.8 * len(chars),
                    })
            if not lines and not tables:
                empty.append(number)
            pages.append((number, lines, [(t.bbox[1], t.extract()) for t in tables]))
    if empty:
        warnings.append(f"No text on page(s) {', '.join(map(str, empty))} - probably scanned. Run OCR first (see README).")

    # Drop running headers/footers: near-identical lines repeated on most pages.
    norm = lambda s: re.sub(r"\d+", "#", s.lower())
    counts = Counter(k for _, lines, _ in pages for k in {norm(l["text"]) for l in lines[:2] + lines[-2:]})
    repeated = {k for k, n in counts.items() if len(pages) >= 2 and n >= max(2, 0.6 * len(pages))}
    page_no = re.compile(r"(^|\W)page \d+( of \d+)?$|^\W*\d+\W*$", re.I)
    for _, lines, _ in pages:
        edge = {id(l) for l in lines[:2] + lines[-2:]}
        lines[:] = [l for l in lines if not (id(l) in edge and (norm(l["text"]) in repeated or page_no.search(l["text"])))]

    sizes = [l["size"] for _, lines, _ in pages for l in lines for _ in range(len(l["text"]))]
    body = statistics.median(sizes) if sizes else 10

    items: list[_Item] = []
    header, last_was_table = None, False
    for number, lines, tables in pages:
        flow = [(l["top"], "line", l) for l in lines] + [(top, "table", t) for top, t in tables]
        for pos, (_, typ, obj) in enumerate(sorted(flow, key=lambda f: f[0])):
            if typ == "table":
                # A table opening a page, straight after one that ended the last page, continues it.
                continued = pos == 0 and last_was_table and header and len(header) == len(obj[0])
                header, rows = table_rows(obj, header if continued else None)
                items += [_Item("row", r, number) for r in rows]
                last_was_table = True
                continue
            last_was_table = False
            text, short = obj["text"], len(obj["text"].split()) <= 12
            level = _numbered_level(text)
            stands_out = obj["size"] > body * 1.12 or obj["bold"]
            if short and stands_out and not text.endswith((".", ";", ",")):
                level = level or (1 if obj["size"] > body * 1.12 else 2)
            items.append(_Item("heading" if level else "text", text, number, level or 0))
    return items, len(pages), warnings


def _read_docx(path: Path) -> list[_Item]:
    import docx
    from docx.table import Table

    items = []
    for block in docx.Document(str(path)).iter_inner_content():
        if isinstance(block, Table):
            _, rows = table_rows([[c.text for c in r.cells] for r in block.rows])
            items += [_Item("row", r) for r in rows]
            continue
        text = clean(block.text)
        if not text:
            continue
        m = re.match(r"Heading (\d)", block.style.name or "")
        level = int(m.group(1)) if m else (_numbered_level(text) or 0)
        items.append(_Item("heading" if level else "text", text, None, level))
    return items


def _read_text(path: Path) -> list[_Item]:
    items = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        text = clean(line)
        if not text:
            continue
        md = re.match(r"^(#{1,6})\s+(.*)", text)
        level = len(md.group(1)) if md else (_numbered_level(text) or 0)
        items.append(_Item("heading" if level else "text", md.group(2) if md else text, None, level))
    return items


# ---------- chunking ----------

def chunk_items(items: list[_Item]) -> list[Chunk]:
    # A "heading" with nothing under it is really a list item ("5.3 Cosmetic treatment").
    # Keep it as text under its parent so that one-line exclusions are never lost.
    for i, it in enumerate(items):
        if it.type == "heading":
            nxt = items[i + 1] if i + 1 < len(items) else None
            nested = nxt and NUMBERED.match(nxt.text) and not NUMBERED.match(it.text)  # "EXCLUSIONS", then "1 ..."
            if nxt is None or (nxt.type == "heading" and nxt.level <= it.level and not nested):
                it.type = "orphan"

    chunks: list[Chunk] = []
    path: list[tuple[int, str, bool]] = []  # level, title, keep numbered headings nested under it
    buf: list[tuple[str, int | None]] = []

    def section() -> str:
        return " > ".join(t for _, t, _ in path) or "Introduction"

    def flush():
        words = [(w, p) for text, p in buf for w in text.split()]
        buf.clear()
        start = 0
        while start < len(words):
            end = min(start + MAX_WORDS, len(words))
            if end < len(words):  # prefer to break at the end of a sentence
                for j in range(end, start + MAX_WORDS // 2, -1):
                    if words[j - 1][0].endswith((".", ";", ":")):
                        end = j
                        break
            part = words[start:end]
            chunks.append(Chunk(" ".join(w for w, _ in part), section(), classify(section()), part[0][1]))
            if end == len(words):
                break
            start = max(end - OVERLAP_WORDS, start + 1)

    for it in items:
        if it.type in ("heading", "orphan"):
            # "1 Cosmetic surgery" under an unnumbered "EXCLUSIONS" title must stay inside it,
            # so numbered headings never close an unnumbered one (except the document title).
            numbered = bool(NUMBERED.match(it.text))
            keep = [p for p in path if p[0] < it.level or (numbered and p[2])]
            if keep != path or it.type == "heading":
                flush()
                path = keep
            if it.type == "heading":
                path.append((it.level, it.text, not numbered and it is not items[0]))
            else:
                buf.append((it.text, it.page))
        elif it.type == "row":
            flush()
            chunks.append(Chunk(it.text, section(), classify(section()), it.page))
        else:
            buf.append((it.text, it.page))
    flush()
    return chunks


def parse(path: Path) -> Parsed:
    ext = path.suffix.lower()
    pages, warnings = None, []
    if ext == ".pdf":
        items, pages, warnings = _read_pdf(path)
    elif ext == ".docx":
        items = _read_docx(path)
    elif ext in (".txt", ".md"):
        items = _read_text(path)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    chunks = chunk_items(items)
    if not chunks and not warnings:
        warnings.append("No text found in this file.")
    return Parsed(chunks, pages, warnings)

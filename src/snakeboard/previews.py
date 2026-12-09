"""Reading output files for the preview pane, by kind.

Pure filesystem helpers (no Shiny), so the capping and parsing rules
are unit-testable: tables parse with the `csv` module (quoted commas
survive, unlike a split), text is capped but never silently (every
preview reports whether it was truncated and of how much), images
become data URIs under a size cap, and HTML is returned for a
sandboxed iframe. Parquet is deliberately not handled yet: it would
arrive behind an optional dependency, decided when a first user needs
it (plan step 5).
"""
import base64
import csv
import io
import json
from pathlib import Path

TEXT_LIMIT = 8000
TABLE_MAX_ROWS = 100
TABLE_MAX_COLS = 20
HTML_LIMIT = 1_000_000
IMAGE_MAX_BYTES = 2_000_000
_READ_CAP = 1_000_000  # bytes read from disk at most, for text kinds

_SUFFIX_KIND = {
    ".csv": "table",
    ".tsv": "table",
    ".html": "html",
    ".htm": "html",
    ".json": "json",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".webp": "image",
    ".svg": "image",
}
_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


def classify(path) -> str:
    """table | html | json | image | text | binary, for one output file."""
    path = Path(path)
    kind = _SUFFIX_KIND.get(path.suffix.lower())
    if kind:
        return kind
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return "text"
    return "binary" if b"\x00" in head else "text"


def read_table(path, max_rows=TABLE_MAX_ROWS, max_cols=TABLE_MAX_COLS):
    """{header, rows, total_rows, truncated} for a CSV/TSV file.

    Rows are lists of strings, normalized to the header width (short
    rows padded, long rows cut to the shown column count). Counts are
    over data rows (the header is not a row). `truncated` is True when
    either rows or columns were capped.
    """
    path = Path(path)
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    text = path.read_text(encoding="utf-8", errors="replace")
    all_rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not all_rows:
        return {"header": [], "rows": [], "total_rows": 0, "truncated": False}
    header, data = all_rows[0], all_rows[1:]
    width = max([len(header)] + [len(r) for r in data], default=0)

    def fit(row):
        return (row + [""] * width)[:min(width, max_cols)]

    shown_header = fit(header)
    shown = [fit(r) for r in data[:max_rows]]
    return {
        "header": shown_header,
        "rows": shown,
        "total_rows": len(data),
        "truncated": len(data) > max_rows or width > max_cols,
    }


def read_text_preview(path, limit=TEXT_LIMIT):
    """(shown, total, truncated): the head of a text-like file.

    JSON files that parse are pretty-printed first (total is then the
    pretty length). At most _READ_CAP bytes are read; `total` is the
    file size, so truncation is always reported honestly.
    """
    path = Path(path)
    size = path.stat().st_size
    raw = path.read_bytes()[:_READ_CAP]
    text = raw.decode("utf-8", errors="replace")
    if path.suffix.lower() == ".json" and size <= _READ_CAP:
        try:
            text = json.dumps(json.loads(text), indent=2, default=str)
        except ValueError:
            pass
        return text[:limit], len(text), len(text) > limit
    return text[:limit], size, size > _READ_CAP or len(text) > limit


def read_html(path, limit=HTML_LIMIT):
    """(shown, total, truncated) for a sandboxed iframe preview."""
    path = Path(path)
    size = path.stat().st_size
    text = path.read_bytes()[:limit].decode("utf-8", errors="replace")
    return text, size, size > limit


def image_data_uri(path, max_bytes=IMAGE_MAX_BYTES):
    """data: URI for an image file, or None when too large/unknown."""
    path = Path(path)
    mime = _IMAGE_MIME.get(path.suffix.lower())
    if mime is None or path.stat().st_size > max_bytes:
        return None
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def text_note(shown_len, total, unit="characters"):
    """The honest-truncation sentence for a capped preview, or None."""
    if shown_len >= total:
        return None
    return f"Showing first {shown_len} of {total} {unit} (truncated)."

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
    ".parquet": "dataframe",
    ".feather": "dataframe",
    ".pkl": "object",
    ".pickle": "object",
    ".joblib": "object",
    ".npy": "object",
    ".npz": "object",
}

OBJECT_MAX_BYTES = 50_000_000  # pickle/numpy summaries refuse larger files
DF_MAX_ROWS = 5000             # rows loaded for an interactive data frame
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


def infer_dtypes(rows, sample=50):
    """A coarse per-column type guess ('int'/'float'/'bool'/'str') from
    the shown rows' cell strings — the static table's dtype line."""
    if not rows:
        return []
    width = max(len(r) for r in rows)
    kinds = []
    for c in range(width):
        values = [r[c] for r in rows[:sample] if c < len(r) and r[c] != ""]
        if not values:
            kinds.append("str")
            continue
        def is_int(v):
            try:
                int(v)
                return True
            except ValueError:
                return False

        def is_float(v):
            try:
                float(v)
                return True
            except ValueError:
                return False

        if all(v.lower() in ("true", "false") for v in values):
            kinds.append("bool")
        elif all(is_int(v) for v in values):
            kinds.append("int")
        elif all(is_float(v) for v in values):
            kinds.append("float")
        else:
            kinds.append("str")
    return kinds


def _pandas():
    try:
        import pandas
        return pandas
    except Exception:
        return None


def read_dataframe(path, max_rows=DF_MAX_ROWS):
    """A tabular file as data: {columns, dtypes, rows, total_rows,
    truncated, frame} — `frame` is a pandas DataFrame when pandas is
    available (the interactive path), else None with `rows` carrying
    the shown head as strings (the static path). CSV/TSV always read;
    parquet/feather/pickle-frames need pandas (and pyarrow for
    parquet). Returns None when the file cannot be read as a frame."""
    path = Path(path)
    suffix = path.suffix.lower()
    pd = _pandas()
    if suffix in (".csv", ".tsv"):
        tab = read_table(path, max_rows=max_rows)
        if pd is not None and path.stat().st_size <= 20_000_000:
            try:
                sep = "\t" if suffix == ".tsv" else ","
                frame = pd.read_csv(path, sep=sep)
                return {"columns": [str(c) for c in frame.columns],
                        "dtypes": [str(d) for d in frame.dtypes],
                        "rows": tab["rows"], "total_rows": len(frame),
                        "truncated": len(frame) > max_rows, "frame": frame}
            except Exception:
                pass
        return {"columns": tab["header"],
                "dtypes": infer_dtypes(tab["rows"]),
                "rows": tab["rows"], "total_rows": tab["total_rows"],
                "truncated": tab["truncated"], "frame": None}
    if pd is None or path.stat().st_size > OBJECT_MAX_BYTES:
        return None
    try:
        if suffix == ".parquet":
            frame = pd.read_parquet(path)
        elif suffix == ".feather":
            frame = pd.read_feather(path)
        elif suffix in (".pkl", ".pickle", ".joblib"):
            frame = pd.read_pickle(path)
        else:
            return None
    except Exception:
        return None
    if not hasattr(frame, "columns"):  # a pickled non-frame: not tabular
        return None
    shown = frame.head(max_rows)
    rows = [[str(v) for v in row] for row in shown.itertuples(index=False, name=None)]
    return {"columns": [str(c) for c in frame.columns],
            "dtypes": [str(d) for d in frame.dtypes],
            "rows": rows, "total_rows": len(frame),
            "truncated": len(frame) > max_rows, "frame": frame}


def summarize_object(path):
    """A structural summary of a pickled/numpy object, targetsboard
    `str()`-style: {type, shape, keys/len, head, frame}. Trust note:
    unpickling executes code — the board only ever loads outputs of
    the user's own workflow on a local board (the same trust as
    running the pipeline). Numpy arrays load with allow_pickle=False
    where possible. Returns None when unreadable/too large."""
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if size > OBJECT_MAX_BYTES:
        return None
    pd = _pandas()
    if suffix in (".pkl", ".pickle", ".joblib"):
        if pd is not None:
            try:
                obj = pd.read_pickle(path)
                return _describe(obj, pd)
            except Exception:
                pass
        try:
            import pickle
            with open(path, "rb") as f:
                obj = pickle.load(f)
        except Exception:
            return None
        return _describe(obj, pd)
    if suffix in (".npy", ".npz"):
        try:
            import numpy as np
        except Exception:
            return None
        try:
            loaded = np.load(path, allow_pickle=False)
            if suffix == ".npz":
                with loaded as data:
                    files = list(data.files)
                    return {"type": "npz", "keys": files,
                            "shape": {k: list(data[k].shape) for k in files},
                            "head": f"{len(files)} arrays", "frame": None}
            arr = loaded
            return {"type": f"ndarray {arr.dtype}",
                    "shape": list(arr.shape),
                    "head": _array_head(arr), "frame": None}
        except Exception:
            return None
    return None


def _array_head(arr, limit=5):
    try:
        flat = arr.reshape(-1)[:limit]
        return ", ".join(str(v) for v in flat)
    except Exception:
        return ""


def _describe(obj, pd):
    if pd is not None and isinstance(obj, pd.DataFrame):
        return {"type": "DataFrame", "shape": list(obj.shape),
                "columns": [str(c) for c in obj.columns],
                "dtypes": [str(d) for d in obj.dtypes],
                "head": "", "frame": obj}
    if pd is not None and isinstance(obj, pd.Series):
        return {"type": "Series", "shape": list(obj.shape),
                "head": ", ".join(str(v) for v in obj.head(5)), "frame": None}
    if isinstance(obj, dict):
        keys = list(obj)[:20]
        return {"type": "dict", "len": len(obj), "keys": [str(k) for k in keys],
                "head": ", ".join(f"{k}: {_short(obj[k])}" for k in keys[:5]),
                "frame": None}
    if isinstance(obj, (list, tuple)):
        return {"type": type(obj).__name__, "len": len(obj), "keys": [],
                "head": ", ".join(_short(v) for v in list(obj)[:5]),
                "frame": None}
    return {"type": type(obj).__name__, "head": _short(obj), "frame": None}


def _short(value, limit=60):
    text = repr(value)
    return text if len(text) <= limit else text[:limit - 3] + "..."


def read_json_value(path, limit=200_000):
    """The parsed JSON value of a file (small ones only), or None."""
    path = Path(path)
    try:
        if path.stat().st_size > limit:
            return None
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None


def text_note(shown_len, total, unit="characters"):
    """The honest-truncation sentence for a capped preview, or None."""
    if shown_len >= total:
        return None
    return f"Showing first {shown_len} of {total} {unit} (truncated)."

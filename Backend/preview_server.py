#!/usr/bin/env python3
"""
Pure-Python Data Storyteller Server (Port 3000).

Runs the unified Python Data Storyteller web application and REST API:
- GET  /                    Landing dataset upload view
- GET  /dashboard/          Insight dashboard (dual min-max sliders, chart builder, data table)
- POST /session/clear/      Clear active dataset session
- POST /api/upload/         Upload .csv or .xlsx and extract column metadata
- POST /api/analyze/        Apply dynamic filters and return matching rows (up to 5,000)
- POST /api/chart/generate/ Generate Plotly figure JSON for 7 chart types
- GET  /static/...          Serve Data Storyteller CSS, JS, and SVG assets

Uses only the Python standard library so it runs immediately in environments
without pip packages installed, while keeping full parity with the Django app.
"""

from __future__ import annotations

import csv
import email.parser
import email.policy
import hmac
import html
import io
import json
import math
import mimetypes
import os
import re
import secrets
import signal
import statistics
import sys
import threading
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections import OrderedDict
from functools import lru_cache
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from dashboard.ai_service import (
    GeminiServiceError,
    build_dataset_context_brief,
    call_gemini_text,
)
from dashboard.story_store import (
    ALLOWED_ROLES,
    SAMPLE_CATALOG,
    add_story_feedback,
    add_workspace_comment,
    append_audit_event,
    apply_data_prep,
    compute_ethics_and_integrity_report,
    compute_impact_summary,
    delete_workspace_annotation,
    delete_workspace_comment,
    delete_workspace_outcome,
    fetch_public_csv_url,
    list_stories_for_file,
    load_story,
    load_workspace_context,
    materialize_sample_dataset,
    record_story_telemetry,
    save_glossary_entry,
    save_story,
    save_workspace_annotation,
    save_workspace_ethics_notes,
    save_workspace_outcome,
    save_workspace_prep,
    update_workspace_lineage,
)

import tempfile

def _resolve_media_root() -> Path:
    preferred = BASE_DIR / "media"
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        if os.access(preferred, os.W_OK):
            return preferred
    except OSError:
        pass
    fallback = Path(tempfile.gettempdir()) / "data-storyteller-media"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback

MEDIA_ROOT = _resolve_media_root()
STATIC_ROOT = BASE_DIR / "dashboard" / "static"


def _load_dotenv_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


_load_dotenv_file(BASE_DIR / ".env")
_load_dotenv_file(BASE_DIR.parent / ".env")

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "3000"))

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_ANALYZE_RESPONSE_ROWS = 5000
ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.(csv|xlsx)$", re.IGNORECASE)
MISSING_TOKENS = {"", "nan", "none", "null", "na", "n/a"}

CHART_TYPE_OPTIONS = [
    {"value": "bar", "label": "Bar", "description": "Compare grouped values"},
    {"value": "line", "label": "Line", "description": "Track change across groups"},
    {"value": "scatter", "label": "Scatter", "description": "Inspect pairwise relationships"},
    {"value": "area", "label": "Area", "description": "Show cumulative magnitude"},
    {"value": "pie", "label": "Pie", "description": "Visualize share by category"},
    {"value": "box", "label": "Box", "description": "Show distribution and outliers"},
    {"value": "histogram", "label": "Histogram", "description": "Show frequency distribution"},
]

PIE_COLORS = ["#1D4ED8", "#F59E0B", "#F97316", "#0F766E", "#7C3AED", "#DC2626"]

# In-memory session store: session_id -> {"csrf_token": str, "file_session": dict | None}
SESSIONS: dict[str, dict] = {}
ORIGINAL_NAMES: dict[str, str] = {}


def resolve_safe_media_path(filename: str) -> Path:
    """Resolve filename strictly inside MEDIA_ROOT to block path traversal."""
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("A valid filename is required.")

    cleaned = filename.strip()
    if os.path.basename(cleaned) != cleaned or not SAFE_FILENAME_RE.match(cleaned):
        raise ValueError("Invalid filename format.")

    media_root_real = os.path.realpath(str(MEDIA_ROOT))
    resolved = os.path.realpath(os.path.join(media_root_real, cleaned))
    if not resolved.startswith(media_root_real + os.sep):
        raise ValueError("Access outside media directory is not allowed.")

    return Path(resolved)


def resolve_safe_static_path(rel_path: str) -> Path | None:
    """Resolve static asset strictly inside STATIC_ROOT."""
    cleaned = unquote(rel_path).lstrip("/")
    if not cleaned or ".." in cleaned.split("/"):
        return None
    static_root_real = os.path.realpath(str(STATIC_ROOT))
    resolved = os.path.realpath(os.path.join(static_root_real, cleaned))
    if not resolved.startswith(static_root_real + os.sep):
        return None
    path = Path(resolved)
    return path if path.is_file() else None


def _parse_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        fval = float(value)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval
    text = str(value).strip()
    if not text or text.lower() in MISSING_TOKENS:
        return None
    try:
        fval = float(text)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval
    except ValueError:
        return None


def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return True
    text = str(value).strip()
    return not text or text.lower() in MISSING_TOKENS


def _col_letters_to_index(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return max(0, index - 1)


def _read_csv_rows(file_path: Path) -> tuple[list[str], list[dict[str, object]]]:
    raw_bytes = file_path.read_bytes()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    reader = csv.reader(io.StringIO(text))
    rows_raw = list(reader)
    if not rows_raw:
        raise ValueError("CSV file is empty.")

    headers = [
        (col.strip() if col.strip() else f"Column_{idx + 1}")
        for idx, col in enumerate(rows_raw[0])
    ]
    records: list[dict[str, object]] = []
    for raw in rows_raw[1:]:
        if not any(cell.strip() for cell in raw):
            continue
        rec: dict[str, object] = {}
        for idx, col in enumerate(headers):
            val = raw[idx].strip() if idx < len(raw) else ""
            rec[col] = "" if val.lower() in MISSING_TOKENS else val
        records.append(rec)

    return headers, records


def _read_xlsx_rows(file_path: Path) -> tuple[list[str], list[dict[str, object]]]:
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(file_path, "r") as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall(f"{ns_main}si"):
                parts = [t.text or "" for t in si.iter(f"{ns_main}t")]
                shared_strings.append("".join(parts))

        sheet_names = sorted(
            name
            for name in zf.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        if not sheet_names:
            raise ValueError("Excel workbook contains no readable worksheets.")

        root_sheet = ET.fromstring(zf.read(sheet_names[0]))
        rows_raw: list[list[str]] = []

        for row_el in root_sheet.iter(f"{ns_main}row"):
            row_map: dict[int, str] = {}
            max_idx = -1
            for cell in row_el.findall(f"{ns_main}c"):
                ref = cell.attrib.get("r", "")
                col_idx = _col_letters_to_index(ref) if ref else (max_idx + 1)
                max_idx = max(max_idx, col_idx)
                cell_type = cell.attrib.get("t", "")
                value = ""
                if cell_type == "s":
                    v_el = cell.find(f"{ns_main}v")
                    if v_el is not None and v_el.text is not None:
                        s_idx = int(v_el.text)
                        if 0 <= s_idx < len(shared_strings):
                            value = shared_strings[s_idx]
                elif cell_type == "inlineStr":
                    is_el = cell.find(f"{ns_main}is")
                    if is_el is not None:
                        value = "".join(t.text or "" for t in is_el.iter(f"{ns_main}t"))
                else:
                    v_el = cell.find(f"{ns_main}v")
                    if v_el is not None and v_el.text is not None:
                        value = v_el.text
                row_map[col_idx] = value.strip()

            if max_idx >= 0:
                row_vals = [row_map.get(i, "") for i in range(max_idx + 1)]
                if any(v for v in row_vals):
                    rows_raw.append(row_vals)

    if not rows_raw:
        raise ValueError("Excel worksheet is empty.")

    headers = [
        (col.strip() if col.strip() else f"Column_{idx + 1}")
        for idx, col in enumerate(rows_raw[0])
    ]
    records: list[dict[str, object]] = []
    for raw in rows_raw[1:]:
        rec: dict[str, object] = {}
        for idx, col in enumerate(headers):
            val = raw[idx] if idx < len(raw) else ""
            rec[col] = "" if val.lower() in MISSING_TOKENS else val
        records.append(rec)

    return headers, records


@lru_cache(maxsize=16)
def load_dataset_cached(file_path_str: str) -> tuple[list[str], list[dict[str, object]], dict]:
    """Load CSV/XLSX dataset once and compute typed rows + column metadata."""
    file_path = Path(file_path_str)
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        columns, raw_records = _read_csv_rows(file_path)
    elif suffix == ".xlsx":
        columns, raw_records = _read_xlsx_rows(file_path)
    else:
        raise ValueError("Unsupported file format.")

    numerical_meta: dict[str, dict[str, float]] = {}
    categorical_meta: dict[str, list[str]] = {}
    numeric_col_set: set[str] = set()

    for col in columns:
        non_empty = [row[col] for row in raw_records if not _is_missing(row.get(col))]
        if non_empty:
            parsed = [_parse_float(v) for v in non_empty]
            if all(p is not None for p in parsed):
                numeric_col_set.add(col)
                nums = [p for p in parsed if p is not None]
                numerical_meta[col] = {
                    "min": float(min(nums)),
                    "max": float(max(nums)),
                }
                continue

        seen: OrderedDict[str, None] = OrderedDict()
        for val in non_empty:
            seen.setdefault(str(val), None)
        categorical_meta[col] = list(seen.keys())

    typed_records: list[dict[str, object]] = []
    for row in raw_records:
        typed: dict[str, object] = {}
        for col in columns:
            val = row.get(col, "")
            if col in numeric_col_set:
                num = _parse_float(val)
                if num is None:
                    typed[col] = ""
                else:
                    typed[col] = int(num) if num.is_integer() else num
            else:
                typed[col] = "" if _is_missing(val) else str(val)
        typed_records.append(typed)

    metadata = {
        "row_count": len(typed_records),
        "columns": columns,
        "categorical": categorical_meta,
        "numerical": numerical_meta,
    }
    return columns, typed_records, metadata


def apply_dynamic_filters(
    records: list[dict[str, object]], columns: list[str], filters: dict
) -> list[dict[str, object]]:
    if not isinstance(filters, dict) or not filters:
        return records

    col_set = set(columns)
    active_cat: list[tuple[str, set[str]]] = []
    active_num: list[tuple[str, float | None, float | None]] = []

    for col, condition in filters.items():
        if col not in col_set:
            continue
        if isinstance(condition, list) and condition:
            active_cat.append((col, {str(v) for v in condition}))
        elif isinstance(condition, dict):
            min_v = _parse_float(condition.get("min")) if condition.get("min") is not None else None
            max_v = _parse_float(condition.get("max")) if condition.get("max") is not None else None
            if min_v is not None or max_v is not None:
                active_num.append((col, min_v, max_v))

    if not active_cat and not active_num:
        return records

    matched: list[dict[str, object]] = []
    for row in records:
        ok = True
        for col, allowed in active_cat:
            val = row.get(col, "")
            if _is_missing(val) or str(val) not in allowed:
                ok = False
                break
        if not ok:
            continue
        for col, min_v, max_v in active_num:
            num = _parse_float(row.get(col))
            if num is None:
                ok = False
                break
            if min_v is not None and num < min_v:
                ok = False
                break
            if max_v is not None and num > max_v:
                ok = False
                break
        if ok:
            matched.append(row)

    return matched


def compute_numeric_summary(
    records: list[dict[str, object]], numerical_cols: list[str]
) -> dict[str, dict[str, float | int | None]]:
    """Compute exact average, median, and count across all filtered records for numeric columns."""
    summary: dict[str, dict[str, float | int | None]] = {}
    for col in numerical_cols:
        values: list[float] = []
        for row in records:
            num = _parse_float(row.get(col))
            if num is not None:
                values.append(num)
        count = len(values)
        if count == 0:
            summary[col] = {
                "count": 0,
                "average": None,
                "median": None,
                "min": None,
                "max": None,
            }
        else:
            summary[col] = {
                "count": count,
                "average": float(statistics.fmean(values)),
                "median": float(statistics.median(values)),
                "min": float(min(values)),
                "max": float(max(values)),
            }
    return summary


def _column_has_numeric(records: list[dict[str, object]], col: str) -> bool:
    for row in records:
        if _parse_float(row.get(col)) is not None:
            return True
    return False


def _group_x_y(
    records: list[dict[str, object]], x_col: str, y_col: str, sort_numeric_x: bool = False
) -> tuple[list[object], list[float]]:
    clean = [row for row in records if not _is_missing(row.get(x_col))]
    if not clean:
        raise ValueError(f"No valid data found in column '{x_col}'.")

    y_is_num = _column_has_numeric(clean, y_col)
    buckets: OrderedDict[object, float] = OrderedDict()

    for row in clean:
        x_val = row[x_col]
        if y_is_num:
            y_num = _parse_float(row.get(y_col))
            buckets[x_val] = buckets.get(x_val, 0.0) + (y_num if y_num is not None else 0.0)
        else:
            buckets[x_val] = buckets.get(x_val, 0.0) + 1.0

    items = list(buckets.items())
    if sort_numeric_x:
        parsed_keys = [(_parse_float(k), k, v) for k, v in items]
        if all(pk[0] is not None for pk in parsed_keys):
            parsed_keys.sort(key=lambda item: item[0] if item[0] is not None else 0.0)
            items = [(k, v) for _, k, v in parsed_keys]

    xs = [k for k, _ in items]
    ys = [round(v, 6) for _, v in items]
    return xs, ys


def generate_plotly_chart(
    records: list[dict[str, object]],
    columns: list[str],
    chart_type: str,
    x_col: str,
    y_col: str,
) -> dict:
    if x_col not in columns:
        raise ValueError(f"Column '{x_col}' not found in dataset.")
    if y_col not in columns:
        raise ValueError(f"Column '{y_col}' not found in dataset.")
    if not records:
        raise ValueError("No data available for chart generation.")

    if chart_type == "bar":
        xs, ys = _group_x_y(records, x_col, y_col)
        return {
            "data": [{"type": "bar", "x": xs, "y": ys, "marker": {"color": "#1D4ED8"}}],
            "layout": {
                "title": {"text": f"{y_col} by {x_col}"},
                "xaxis": {"title": {"text": x_col}},
                "yaxis": {"title": {"text": y_col}},
                "hovermode": "x unified",
                "height": 400,
            },
        }

    if chart_type == "line":
        xs, ys = _group_x_y(records, x_col, y_col, sort_numeric_x=True)
        return {
            "data": [
                {
                    "type": "scatter",
                    "mode": "lines+markers",
                    "x": xs,
                    "y": ys,
                    "line": {"color": "#F59E0B", "width": 2},
                    "marker": {"size": 6},
                }
            ],
            "layout": {
                "title": {"text": f"{y_col} by {x_col}"},
                "xaxis": {"title": {"text": x_col}},
                "yaxis": {"title": {"text": y_col}},
                "hovermode": "x unified",
                "height": 400,
            },
        }

    if chart_type == "scatter":
        xs: list[float] = []
        ys: list[float] = []
        for row in records:
            xv = _parse_float(row.get(x_col))
            yv = _parse_float(row.get(y_col))
            if xv is not None and yv is not None:
                xs.append(xv)
                ys.append(yv)
        if not xs:
            raise ValueError(f"No numeric data found in columns '{x_col}' and '{y_col}'.")
        return {
            "data": [
                {
                    "type": "scatter",
                    "mode": "markers",
                    "x": xs,
                    "y": ys,
                    "marker": {"size": 8, "color": "#F97316", "opacity": 0.65},
                }
            ],
            "layout": {
                "title": {"text": f"{y_col} vs {x_col}"},
                "xaxis": {"title": {"text": x_col}},
                "yaxis": {"title": {"text": y_col}},
                "hovermode": "closest",
                "height": 400,
            },
        }

    if chart_type == "pie":
        labels, values = _group_x_y(records, x_col, y_col)
        return {
            "data": [
                {
                    "type": "pie",
                    "labels": [str(lb) for lb in labels],
                    "values": values,
                    "marker": {"colors": PIE_COLORS},
                }
            ],
            "layout": {
                "title": {"text": f"{y_col} Distribution by {x_col}"},
                "height": 400,
            },
        }

    if chart_type == "area":
        xs, ys = _group_x_y(records, x_col, y_col, sort_numeric_x=True)
        return {
            "data": [
                {
                    "type": "scatter",
                    "mode": "lines",
                    "fill": "tozeroy",
                    "x": xs,
                    "y": ys,
                    "line": {"color": "#0F766E", "width": 2},
                    "marker": {"size": 6},
                }
            ],
            "layout": {
                "title": {"text": f"{y_col} by {x_col} (Area)"},
                "xaxis": {"title": {"text": x_col}},
                "yaxis": {"title": {"text": y_col}},
                "hovermode": "x unified",
                "height": 400,
            },
        }

    if chart_type == "box":
        vals = [_parse_float(row.get(y_col)) for row in records]
        clean_vals = [v for v in vals if v is not None]
        if not clean_vals:
            raise ValueError(
                f"Column '{y_col}' contains no numeric values. Box plots require numeric data."
            )
        return {
            "data": [
                {
                    "type": "box",
                    "y": clean_vals,
                    "name": y_col,
                    "marker": {"color": "#7C3AED"},
                }
            ],
            "layout": {
                "title": {"text": f"Distribution of {y_col}"},
                "yaxis": {"title": {"text": y_col}},
                "height": 400,
            },
        }

    if chart_type == "histogram":
        vals = [_parse_float(row.get(x_col)) for row in records]
        clean_vals = [v for v in vals if v is not None]
        if not clean_vals:
            raise ValueError(
                f"Column '{x_col}' contains no numeric values. Histograms require numeric data."
            )
        return {
            "data": [
                {
                    "type": "histogram",
                    "x": clean_vals,
                    "nbinsx": 30,
                    "marker": {"color": "#DC2626"},
                }
            ],
            "layout": {
                "title": {"text": f"Distribution of {x_col}"},
                "xaxis": {"title": {"text": x_col}},
                "yaxis": {"title": {"text": "Count"}},
                "height": 400,
            },
        }

    raise ValueError(f"Unsupported chart type: {chart_type}")


def _safe_json_for_script(data: object) -> str:
    """Serialize JSON safely for embedding inside a <script type='application/json'> tag."""
    raw = json.dumps(data)
    return (
        raw.replace("<", "\\u003C")
        .replace(">", "\\u003E")
        .replace("&", "\\u0026")
    )


def _compute_slider_step(min_val: float, max_val: float) -> float:
    span = max_val - min_val
    if span <= 0:
        return 1.0
    raw_step = span / 200.0
    if raw_step >= 1:
        return round(raw_step, 2)
    return max(raw_step, 0.000001)


def _build_default_chart(metadata: dict) -> dict:
    columns = metadata.get("columns", [])
    cat_cols = list(metadata.get("categorical", {}).keys())
    num_cols = list(metadata.get("numerical", {}).keys())
    if cat_cols and num_cols:
        x_axis, y_axis = cat_cols[0], num_cols[0]
    else:
        x_axis = columns[0] if columns else ""
        y_axis = columns[1] if len(columns) > 1 else x_axis
    return {"chart_type": "bar", "x_axis": x_axis, "y_axis": y_axis}


def _render_base(title: str, body_class: str, csrf_token: str, content: str, head_extra: str = "", scripts_extra: str = "") -> str:
    e = html.escape
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta name="theme-color" content="#0F172A" />
    <meta name="csrf-token" content="{e(csrf_token)}" />
    <meta
      name="description"
      content="Upload CSV or Excel datasets, slice rows with live filters, build interactive Plotly charts, and inspect filtered records in Data Storyteller."
    />
    <title>{e(title)}</title>
    <link rel="icon" type="image/svg+xml" href="/static/dashboard/favicon.svg" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link
      href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400;0,9..40,500;0,9..40,600;1,9..40,400&family=JetBrains+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap"
      rel="stylesheet"
    />
    <link rel="stylesheet" href="/static/dashboard/styles.css" />
    {head_extra}
  </head>
  <body class="{e(body_class)}">
    <a href="#main-content" class="skip-link">Skip to main content</a>
    {content}
    {scripts_extra}
  </body>
</html>
"""


def render_landing_html(csrf_token: str, active_session: dict | None) -> str:
    e = html.escape
    nav_dashboard = '<a href="/dashboard/" class="nav-link">Dashboard</a>' if active_session else ""
    top_action = (
        '<a href="/dashboard/" class="btn btn-primary">Open Dashboard</a>'
        if active_session
        else '<button type="button" id="header-browse-btn" class="btn btn-primary">Select Datasheet</button>'
    )
    resume_link = ""
    if active_session:
        name = active_session.get("original_name") or active_session.get("filename", "")
        resume_link = (
            f'<a href="/dashboard/" class="resume-session-link" title="Resume {e(name)}">'
            f'<span class="resume-session-prefix">Resume</span>'
            f'<span class="resume-session-filename">{e(name)}</span>'
            f'<span class="resume-session-arrow" aria-hidden="true">→</span></a>'
        )

    sample_items_html = "".join(
        f"""
            <div class="sample-item">
              <div class="sample-item-copy">
                <p class="sample-item-title">{e(item['title'])}</p>
                <p class="sample-item-sub">{e(item['subtitle'])}</p>
              </div>
              <button type="button" class="btn btn-secondary btn-sm sample-load-btn" data-sample-id="{e(item['id'])}">Load</button>
            </div>"""
        for item in SAMPLE_CATALOG
    )

    content = f"""
<div class="landing-shell">
  <header class="topbar">
    <a href="/" class="brand-wordmark">
      <img src="/static/dashboard/favicon.svg" alt="Data Storyteller mark" class="brand-icon" width="30" height="30" />
      <span>Data Storyteller</span>
    </a>

    <nav class="topbar-nav" aria-label="Workspace navigation">
      <a href="/" class="nav-link is-active">Upload</a>
      {nav_dashboard}
    </nav>

    <div class="topbar-actions">
      <button type="button" id="contrast-toggle-btn" class="btn btn-secondary btn-sm contrast-toggle-btn" aria-pressed="false" title="Toggle high contrast accessibility mode">
        Contrast
      </button>
      {top_action}
    </div>
  </header>

  <main id="main-content" class="landing-main">
    <section class="landing-split">
      <div class="landing-pitch">
        <p class="landing-kicker">Python Data Storytelling Workspace</p>
        <h1 class="landing-title">Turn live datasets into shareable visual stories.</h1>
        <p class="landing-subtitle">
          Connect local CSV/Excel files, public Google Sheets, or sample datasets—then build
          multi-slide narratives with interactive Plotly charts, team notes, a data glossary, and
          embeddable story links.
        </p>

        <figure class="hero-visual" aria-label="Analytical workspace preview illustration">
          <div class="hero-visual-head">
            <span class="hero-visual-title">Interactive Storytelling Studio</span>
            <span class="hero-visual-meta tabular-num">Story Deck · Glossary · Live Embeds</span>
          </div>
          <svg class="hero-visual-svg" viewBox="0 0 460 170" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Stylized bar and trend visualization">
            <line x1="20" y1="30" x2="440" y2="30" stroke="rgba(255,255,255,0.08)" stroke-width="1" />
            <line x1="20" y1="70" x2="440" y2="70" stroke="rgba(255,255,255,0.08)" stroke-width="1" />
            <line x1="20" y1="110" x2="440" y2="110" stroke="rgba(255,255,255,0.08)" stroke-width="1" />
            <line x1="20" y1="146" x2="440" y2="146" stroke="rgba(255,255,255,0.18)" stroke-width="1" />

            <rect x="38" y="96" width="32" height="50" rx="5" fill="#3B82F6" fill-opacity="0.72" />
            <rect x="92" y="68" width="32" height="78" rx="5" fill="#3B82F6" fill-opacity="0.86" />
            <rect x="146" y="84" width="32" height="62" rx="5" fill="#60A5FA" fill-opacity="0.78" />
            <rect x="200" y="42" width="32" height="104" rx="5" fill="#F59E0B" />
            <rect x="254" y="60" width="32" height="86" rx="5" fill="#3B82F6" fill-opacity="0.88" />
            <rect x="308" y="34" width="32" height="112" rx="5" fill="#2563EB" />
            <rect x="362" y="54" width="32" height="92" rx="5" fill="#F97316" fill-opacity="0.9" />
            <rect x="412" y="76" width="22" height="70" rx="5" fill="#60A5FA" fill-opacity="0.65" />

            <path d="M54 88 L108 60 L162 76 L216 36 L270 52 L324 26 L378 46 L423 68" stroke="#FBBF24" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx="216" cy="36" r="4.5" fill="#FFFFFF" stroke="#F59E0B" stroke-width="2.5" />
            <circle cx="324" cy="26" r="4.5" fill="#FFFFFF" stroke="#F59E0B" stroke-width="2.5" />
          </svg>
          <div class="hero-visual-foot tabular-num">
            <span>File &amp; URL connectors</span>
            <span class="hero-sep" aria-hidden="true">/</span>
            <span>Slide builder &amp; templates</span>
            <span class="hero-sep" aria-hidden="true">/</span>
            <span>Shareable links &amp; embeds</span>
          </div>
        </figure>
      </div>

      <section class="panel upload-panel" aria-labelledby="upload-heading">
        <div class="panel-header">
          <div>
            <h2 id="upload-heading" class="panel-title">Connect Your Data</h2>
            <p class="panel-description">
              Upload a datasheet, connect a public CSV / Google Sheet URL, or launch a curated sample
            </p>
          </div>
          {resume_link}
        </div>

        <div class="source-tabs" role="tablist" aria-label="Data source connectors">
          <button type="button" role="tab" class="source-tab is-active" data-source-tab="file" aria-selected="true">
            Upload File
          </button>
          <button type="button" role="tab" class="source-tab" data-source-tab="url" aria-selected="false">
            CSV / Sheet URL
          </button>
          <button type="button" role="tab" class="source-tab" data-source-tab="sample" aria-selected="false">
            Sample Datasets
          </button>
        </div>

        <div id="source-panel-file" class="source-panel" data-source-panel="file">
          <form id="upload-form" class="upload-form" action="/api/upload/" method="post" enctype="multipart/form-data" novalidate>
            <input type="hidden" name="csrfmiddlewaretoken" value="{e(csrf_token)}" />

            <div id="dropzone" class="dropzone" role="button" tabindex="0" aria-label="Select or drag a CSV or XLSX datasheet">
              <input id="file-input" name="file" type="file" accept=".csv,.xlsx" class="sr-only" />

              <div class="dropzone-mark" aria-hidden="true">
                <svg class="dropzone-icon" viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                  <polyline points="17 8 12 3 7 8" />
                  <line x1="12" y1="3" x2="12" y2="15" />
                </svg>
              </div>

              <p id="dropzone-primary" class="dropzone-primary">Drop your datasheet here, or click to browse</p>
              <p id="dropzone-meta" class="dropzone-meta">Comma-separated (.csv) or Excel workbook (.xlsx) up to 50 MB</p>
            </div>

            <div id="selected-file-bar" class="selected-file-bar" hidden>
              <div class="selected-file-info">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true" class="selected-file-icon">
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                  <polyline points="14 2 14 8 20 8" />
                </svg>
                <span id="selected-file-name" class="selected-file-name"></span>
                <span class="meta-sep" aria-hidden="true">·</span>
                <span id="selected-file-size" class="tabular-num"></span>
              </div>
              <button type="button" id="clear-file-btn" class="text-button">Remove</button>
            </div>

            <div class="upload-actions-vertical">
              <button type="submit" id="upload-submit" class="btn btn-primary btn-lg btn-block" disabled>
                <span id="upload-submit-label">Upload &amp; Analyze</span>
              </button>
              <p class="upload-hint">
                Your rows stay tied to this server workspace so stories stay reusable and up to date.
              </p>
            </div>
          </form>
        </div>

        <div id="source-panel-url" class="source-panel" data-source-panel="url" hidden>
          <form id="url-connect-form" class="upload-form" novalidate>
            <label class="field-stack">
              <span class="field-label">Public CSV or Google Sheets Link</span>
              <input id="remote-csv-url" type="url" class="text-input" placeholder="https://docs.google.com/spreadsheets/d/... or https://.../data.csv" autocomplete="off" required />
            </label>
            <p class="upload-hint">
              Supports direct public <strong>.csv</strong> URLs and publicly shared Google Sheets links (auto-converted to CSV export). Private network addresses are blocked.
            </p>
            <button type="submit" id="url-connect-submit" class="btn btn-primary btn-lg btn-block">
              <span id="url-connect-label">Connect Live CSV</span>
            </button>
          </form>
        </div>

        <div id="source-panel-sample" class="source-panel" data-source-panel="sample" hidden>
          <div class="sample-list">{sample_items_html}</div>
          <p class="upload-hint sample-hint">
            Launch any curated dataset to test Story Templates, Signal Spotlight, Team Notes, and Shareable Embeds right away.
          </p>
        </div>

        <div class="upload-error-wrap">
          <div id="upload-error" class="alert-error" role="alert" hidden>
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
            <span id="upload-error-text"></span>
          </div>
        </div>
      </section>
    </section>
  </main>
</div>
"""
    return _render_base(
        title="Data Storyteller — Upload Datasheet",
        body_class="page-landing",
        csrf_token=csrf_token,
        content=content,
        scripts_extra='<script src="/static/dashboard/upload.js" defer></script>',
    )


def render_dashboard_html(csrf_token: str, file_session: dict) -> str:
    e = html.escape
    metadata = file_session.get("metadata", {})
    columns = metadata.get("columns", [])
    numerical_meta = metadata.get("numerical", {})
    categorical_meta = metadata.get("categorical", {})
    original_name = file_session.get("original_name", file_session["filename"])
    row_count = metadata.get("row_count", 0)
    default_chart = _build_default_chart(metadata)
    default_desc = next(
        (opt["description"] for opt in CHART_TYPE_OPTIONS if opt["value"] == default_chart["chart_type"]),
        "",
    )

    num_blocks: list[str] = []
    for col, bounds in numerical_meta.items():
        min_v = float(bounds.get("min", 0.0))
        max_v = float(bounds.get("max", 0.0))
        step = _compute_slider_step(min_v, max_v)
        disabled_attr = " disabled" if min_v >= max_v else ""
        num_blocks.append(
            f"""
          <div class="filter-group" data-filter-kind="numerical" data-column="{e(col)}" data-min="{min_v}" data-max="{max_v}" data-step="{step}">
            <div class="filter-group-head">
              <span class="filter-label" title="{e(col)}">{e(col)}</span>
              <span class="range-readout tabular-num" data-range-readout>{min_v} – {max_v}</span>
            </div>
            <div class="dual-range">
              <div class="dual-range-track"></div>
              <div class="dual-range-fill" data-range-fill></div>
              <input type="range" class="dual-range-input dual-range-min" data-role="min" min="{min_v}" max="{max_v}" step="{step}" value="{min_v}" aria-label="Minimum {e(col)}"{disabled_attr} />
              <input type="range" class="dual-range-input dual-range-max" data-role="max" min="{min_v}" max="{max_v}" step="{step}" value="{max_v}" aria-label="Maximum {e(col)}"{disabled_attr} />
            </div>
            <div class="range-bounds tabular-num">
              <span data-bound-min>{min_v}</span>
              <span data-bound-max>{max_v}</span>
            </div>
          </div>"""
        )

    num_section = ""
    if num_blocks:
        num_section = (
            '<section class="filter-section" data-filter-section="numerical" aria-label="Numerical range filters">'
            '<h3 class="filter-section-heading">Numerical Ranges</h3>'
            + "".join(num_blocks)
            + "</section>"
        )

    max_sidebar_options = 50
    cat_blocks: list[str] = []
    for col, values in categorical_meta.items():
        total_uniques = len(values)
        capped_vals = [str(v) for v in values[:max_sidebar_options]]
        initial_items = "".join(
            f'<label class="checkbox-item"><input type="checkbox" value="{e(v)}" data-category-checkbox /><span class="checkbox-text" title="{e(v)}">{e(v)}</span></label>'
            for v in capped_vals[:10]
        )
        extra_block = ""
        if len(capped_vals) > 10:
            extra_items = "".join(
                f'<label class="checkbox-item"><input type="checkbox" value="{e(v)}" data-category-checkbox /><span class="checkbox-text" title="{e(v)}">{e(v)}</span></label>'
                for v in capped_vals[10:]
            )
            extra_count = len(capped_vals) - 10
            overflow_note = (
                f'<p class="sidebar-note">Showing top {max_sidebar_options} of {total_uniques:,} values</p>'
                if total_uniques > max_sidebar_options
                else ""
            )
            extra_block = (
                f'<div class="checkbox-extra" data-extra-list hidden>{extra_items}{overflow_note}</div>'
                f'<button type="button" class="text-button expand-toggle" data-expand-toggle data-extra-count="{extra_count}">Show {extra_count} more</button>'
            )

        cat_blocks.append(
            f"""
          <div class="filter-group" data-filter-kind="categorical" data-column="{e(col)}">
            <div class="filter-group-head">
              <span class="filter-label" title="{e(col)}">{e(col)}</span>
              <span class="category-count tabular-num" data-category-count>All</span>
            </div>
            <div class="checkbox-list">{initial_items}{extra_block}</div>
          </div>"""
        )

    cat_section = ""
    if cat_blocks:
        cat_section = (
            '<section class="filter-section" data-filter-section="categorical" aria-label="Categorical filters">'
            '<h3 class="filter-section-heading">Categories</h3>'
            + "".join(cat_blocks)
            + "</section>"
        )

    sidebar_search_html = ""
    if num_blocks or cat_blocks:
        sidebar_search_html = """
      <div class="sidebar-search-wrap">
        <label class="sr-only" for="sidebar-column-search">Filter columns</label>
        <div class="search-field search-field-compact">
          <svg class="search-icon" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
          </svg>
          <input id="sidebar-column-search" type="search" class="text-input search-input-compact" placeholder="Find a column..." autocomplete="off" />
        </div>
      </div>"""

    empty_sidebar = (
        '<p class="sidebar-empty">No filterable columns were detected in this dataset.</p>'
        if not num_blocks and not cat_blocks
        else ""
    )

    chart_tabs_html = "".join(
        f'<button type="button" role="tab" class="chart-tab{" is-active" if opt["value"] == default_chart["chart_type"] else ""}" data-chart-tab="{e(opt["value"])}" aria-selected="{"true" if opt["value"] == default_chart["chart_type"] else "false"}">{e(opt["label"])}</button>'
        for opt in CHART_TYPE_OPTIONS
    )
    chart_opts_html = "".join(
        f'<option value="{e(opt["value"])}"{" selected" if opt["value"] == default_chart["chart_type"] else ""}>{e(opt["label"])}</option>'
        for opt in CHART_TYPE_OPTIONS
    )
    x_opts_html = "".join(
        f'<option value="{e(col)}"{" selected" if col == default_chart["x_axis"] else ""}>{e(col)}</option>'
        for col in columns
    )
    y_opts_html = "".join(
        f'<option value="{e(col)}"{" selected" if col == default_chart["y_axis"] else ""}>{e(col)}</option>'
        for col in columns
    )

    glossary_col_opts_html = "".join(
        f'<option value="{e(col)}">{e(col)}</option>'
        for col in columns
    )

    client_config = {
        "file_id": file_session["file_id"],
        "filename": file_session["filename"],
        "original_name": original_name,
        "metadata": {
            "row_count": row_count,
            "columns": columns,
            "numerical": numerical_meta,
            "categorical_columns": list(categorical_meta.keys()),
        },
        "default_chart": default_chart,
        "chart_descriptions": {opt["value"]: opt["description"] for opt in CHART_TYPE_OPTIONS},
        "chart_labels": {opt["value"]: opt["label"] for opt in CHART_TYPE_OPTIONS},
    }

    content = f"""
<div class="app-shell">
  <header class="topbar topbar-dashboard">
    <div class="topbar-left">
      <button type="button" id="sidebar-toggle" class="icon-btn mobile-only" aria-label="Toggle data filters" aria-expanded="false" aria-controls="filter-sidebar">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <line x1="4" y1="6" x2="20" y2="6" />
          <line x1="4" y1="12" x2="14" y2="12" />
          <line x1="4" y1="18" x2="18" y2="18" />
        </svg>
      </button>
      <a href="/" class="brand-wordmark">
        <img src="/static/dashboard/favicon.svg" alt="Data Storyteller mark" class="brand-icon" width="28" height="28" />
        <span>Data Storyteller</span>
      </a>
    </div>

    <nav class="topbar-nav" aria-label="Dashboard sections">
      <a href="#chart-viewport-section" class="nav-link is-active" data-nav-target="chart-viewport-section">Studio</a>
      <a href="#story-deck-section" class="nav-link" data-nav-target="story-deck-section">Story Deck</a>
      <a href="#context-hub-section" class="nav-link" data-nav-target="context-hub-section">Toolkit</a>
      <a href="#summary-stats-section" class="nav-link" data-nav-target="summary-stats-section">Summary</a>
      <a href="#data-table-section" class="nav-link" data-nav-target="data-table-section">Data Table</a>
    </nav>

    <div class="topbar-actions">
      <button type="button" id="contrast-toggle-btn" class="btn btn-secondary btn-sm contrast-toggle-btn" aria-pressed="false" title="Toggle high contrast accessibility mode">
        Contrast
      </button>
      <button type="button" id="open-share-modal-btn" class="btn btn-secondary btn-sm">
        Share &amp; Embed
      </button>
      <form action="/session/clear/" method="post">
        <input type="hidden" name="csrfmiddlewaretoken" value="{e(csrf_token)}" />
        <button type="submit" class="btn btn-primary btn-sm">Upload New File</button>
      </form>
    </div>
  </header>

  <div id="sidebar-backdrop" class="sidebar-backdrop" hidden></div>

  <div class="workspace-body">
    <aside id="filter-sidebar" class="sidebar" aria-label="Dataset filters">
      <div class="sidebar-header">
        <div>
          <h2 class="sidebar-title">Data Filters</h2>
          <p id="active-filter-summary" class="sidebar-subtitle">All rows included</p>
        </div>
        <button type="button" id="reset-filters-btn" class="text-button" disabled>Reset</button>
      </div>
      {sidebar_search_html}
      <div class="sidebar-scroll">
        {num_section}
        {cat_section}
        <p id="sidebar-search-empty" class="sidebar-empty" hidden>No columns match your search.</p>
        {empty_sidebar}
      </div>
    </aside>

    <main id="main-content" class="workspace-main">
      <section class="dataset-hero" aria-label="Active dataset summary">
        <div class="dataset-hero-info">
          <p class="dataset-eyebrow">Active Datasheet</p>
          <h1 class="dataset-name" title="{e(original_name)}">{e(original_name)}</h1>
          <p id="dataset-filter-note" class="dataset-filter-note">
            All rows included · Adjust sliders or categories on the left to slice the dataset live
          </p>
        </div>

        <div class="dataset-kpis tabular-num" aria-label="Dataset overview">
          <div class="dataset-kpi dataset-kpi-rows">
            <span class="dataset-kpi-label">Filtered Rows</span>
            <span class="dataset-kpi-value">
              <strong id="meta-filtered-rows">{row_count:,}</strong>
              <span class="dataset-kpi-denom">/ <span id="meta-total-rows">{row_count:,}</span></span>
            </span>
            <div class="coverage-track" aria-hidden="true">
              <div id="row-coverage-fill" class="coverage-fill" style="width: 100%"></div>
            </div>
          </div>
          <div class="dataset-kpi">
            <span class="dataset-kpi-label">Columns</span>
            <span class="dataset-kpi-value"><strong>{len(columns)}</strong></span>
          </div>
          <div class="dataset-kpi">
            <span class="dataset-kpi-label">Numeric</span>
            <span class="dataset-kpi-value"><strong>{len(numerical_meta)}</strong></span>
          </div>
          <div class="dataset-kpi">
            <span class="dataset-kpi-label">Categorical</span>
            <span class="dataset-kpi-value"><strong>{len(categorical_meta)}</strong></span>
          </div>
        </div>
      </section>

      <section id="chart-viewport-section" class="panel studio-panel" aria-labelledby="chart-heading">
        <div id="chart-builder-section" class="panel-header studio-header">
          <div class="studio-title-group">
            <h2 id="chart-heading" class="panel-title">Bar Chart</h2>
            <p id="chart-subtitle" class="panel-description">{e(default_chart['y_axis'])} by {e(default_chart['x_axis'])}</p>
          </div>
          <div class="chart-type-tabs" role="tablist" aria-label="Visualization type">
            {chart_tabs_html}
          </div>
        </div>

        <form id="chart-builder-form" class="studio-controls" novalidate>
          <select id="chart-type-select" name="chart_type" class="sr-only" aria-label="Chart Type">{chart_opts_html}</select>
          <div class="studio-axis-group">
            <label class="axis-field">
              <span class="axis-label">X Axis</span>
              <select id="x-axis-select" name="x_axis" class="select-input select-studio">{x_opts_html}</select>
            </label>
            <button type="button" id="swap-axes-btn" class="icon-btn swap-btn" title="Swap X and Y axes" aria-label="Swap X and Y axes">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <polyline points="17 1 21 5 17 9" />
                <path d="M3 11V9a4 4 0 0 1 4-4h14" />
                <polyline points="7 23 3 19 7 15" />
                <path d="M21 13v2a4 4 0 0 1-4 4H3" />
              </svg>
            </button>
            <label class="axis-field">
              <span class="axis-label">Y Axis</span>
              <select id="y-axis-select" name="y_axis" class="select-input select-studio">{y_opts_html}</select>
            </label>
          </div>
          <div class="studio-controls-right">
            <span id="chart-type-description" class="studio-hint">{e(default_desc)}</span>
            <button type="button" id="highlight-signal-btn" class="btn btn-secondary btn-sm spotlight-btn is-active" aria-pressed="true" title="Highlight the key signal directly on the chart">
              Focus Signal
            </button>
            <button type="button" id="toggle-annotation-bar-btn" class="btn btn-secondary btn-sm" aria-expanded="false" aria-controls="annotation-composer" title="Pin a callout annotation onto this chart">
              Pin Note
            </button>
            <button type="submit" id="create-chart-btn" class="btn btn-primary btn-sm">Apply Chart</button>
          </div>
        </form>

        <div id="annotation-composer" class="annotation-bar" hidden>
          <form id="annotation-form" class="annotation-form" novalidate>
            <label class="field-stack ann-point-field">
              <span class="field-label">Data Point / X Label</span>
              <input id="annotation-x-input" type="text" list="annotation-x-options" class="text-input select-studio" placeholder="Pick or type a chart label..." maxlength="140" required />
              <datalist id="annotation-x-options"></datalist>
            </label>
            <label class="field-stack ann-text-field">
              <span class="field-label">Callout Text</span>
              <input id="annotation-text-input" type="text" class="text-input select-studio" placeholder="e.g. Q4 Enterprise launch drove 42% jump" maxlength="240" required />
            </label>
            <button type="submit" id="annotation-submit-btn" class="btn btn-primary btn-sm">Pin to Chart</button>
          </form>
          <div id="active-annotations-list" class="annotations-strip" hidden></div>
        </div>

        <div class="chart-stage">
          <div id="chart-loading" class="chart-skeleton" aria-live="polite">
            <div class="skeleton-bars">
              <span class="skeleton-bar" style="height: 44%"></span>
              <span class="skeleton-bar" style="height: 76%"></span>
              <span class="skeleton-bar" style="height: 58%"></span>
              <span class="skeleton-bar" style="height: 88%"></span>
              <span class="skeleton-bar" style="height: 64%"></span>
              <span class="skeleton-bar" style="height: 36%"></span>
            </div>
            <p class="state-caption">Generating Plotly visualization...</p>
          </div>

          <div id="chart-error" class="chart-state-box" role="alert" hidden>
            <p class="state-title">Unable to render this chart configuration</p>
            <p id="chart-error-message" class="state-caption"></p>
            <button type="button" id="chart-reset-filters-btn" class="btn btn-secondary">Reset Filters</button>
          </div>

          <div id="plotly-chart" class="plotly-canvas" aria-describedby="chart-sr-summary" hidden></div>
          <p id="chart-sr-summary" class="sr-only" aria-live="polite"></p>
        </div>

        <div id="chart-summary-section" class="chart-summary-band" aria-live="polite" hidden>
          <div class="chart-summary-head">
            <div class="story-heading-group">
              <h3 class="chart-summary-title">Data Story</h3>
              <span class="meta-sep" aria-hidden="true">·</span>
              <span id="chart-summary-meta" class="chart-summary-meta tabular-num"></span>
            </div>

            <div class="story-toolbar">
              <div class="lens-switcher" role="group" aria-label="Audience profile">
                <button type="button" class="lens-btn is-active" data-story-lens="executive" aria-pressed="true">Executive</button>
                <button type="button" class="lens-btn" data-story-lens="analyst" aria-pressed="false">Analyst</button>
                <button type="button" class="lens-btn" data-story-lens="operations" aria-pressed="false">Operations</button>
                <button type="button" class="lens-btn" data-story-lens="board" aria-pressed="false">Board</button>
              </div>
              <div class="lens-switcher" role="group" aria-label="Narrative detail level">
                <button type="button" class="lens-btn" data-detail-level="brief" aria-pressed="false">Brief</button>
                <button type="button" class="lens-btn is-active" data-detail-level="standard" aria-pressed="true">Standard</button>
                <button type="button" class="lens-btn" data-detail-level="deep" aria-pressed="false">Deep</button>
              </div>
              <button type="button" id="add-slide-btn" class="btn btn-primary btn-sm add-slide-btn" title="Capture this chart, filters, annotations, and narrative as a Story Slide">
                + Add to Story
              </button>
              <button type="button" id="copy-story-btn" class="btn btn-secondary btn-sm copy-story-btn" title="Copy formatted story brief to clipboard">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                  <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                </svg>
                <span id="copy-story-label">Copy Brief</span>
              </button>
            </div>
          </div>

          <p id="story-headline" class="story-headline"></p>

          <div id="story-arc-grid" class="story-arc-grid">
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">01.</span> Signal</p>
              <p id="story-signal" class="story-beat-copy"></p>
            </div>
            <div class="story-beat" data-detail-beat="tension">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">02.</span> Tension &amp; Context</p>
              <p id="story-tension" class="story-beat-copy"></p>
            </div>
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">03.</span> So What &amp; Next Action</p>
              <p id="story-action" class="story-beat-copy"></p>
            </div>
          </div>

          <p id="story-deep-note" class="story-deep-note" hidden></p>
          <div id="chart-summary-metrics" class="chart-summary-metrics tabular-num"></div>
        </div>
      </section>

      <section id="story-deck-section" class="panel" aria-labelledby="deck-heading">
        <div class="panel-header deck-header">
          <div class="deck-title-wrap">
            <label class="sr-only" for="story-deck-title">Story title</label>
            <input id="story-deck-title" type="text" class="deck-title-input" value="{e(original_name)} — Data Story" maxlength="140" aria-label="Story title" />
            <p id="story-deck-meta" class="panel-description tabular-num">
              0 slides · Capture charts above or apply a starter template to build a reusable story
            </p>
          </div>

          <div class="deck-actions">
            <button type="button" id="deck-save-btn" class="btn btn-secondary btn-sm">Save Story</button>
            <button type="button" id="deck-present-btn" class="btn btn-secondary btn-sm" disabled>Present</button>
            <button type="button" id="deck-share-btn" class="btn btn-primary btn-sm">Share &amp; Embed</button>
          </div>
        </div>

        <div class="deck-template-bar">
          <span class="deck-template-label">Starter Templates:</span>
          <div class="deck-template-actions">
            <button type="button" class="template-btn" data-story-template="executive_brief">Executive Brief (3 slides)</button>
            <button type="button" class="template-btn" data-story-template="distribution_review">Distribution Deep-Dive (3 slides)</button>
            <button type="button" class="template-btn" data-story-template="driver_mix">Drivers &amp; Share Mix (3 slides)</button>
          </div>
          <span id="deck-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
        </div>

        <div id="saved-stories-bar" class="saved-stories-bar" hidden>
          <span class="saved-stories-label">Saved Stories:</span>
          <div id="saved-stories-list" class="saved-stories-list"></div>
        </div>

        <div id="story-slides-empty" class="deck-empty-state">
          <p class="state-title">Build a sequenced visual story</p>
          <p class="state-caption">
            Click <strong>+ Add to Story</strong> on any chart above—or pick a Starter Template—to sequence multiple slides, drag to reorder, present full-screen, and publish a shareable embed link.
          </p>
        </div>

        <div id="story-slides-grid" class="story-slides-grid" hidden></div>
      </section>

      <section id="context-hub-section" class="panel" aria-labelledby="context-hub-heading">
        <div class="panel-header context-hub-header">
          <div>
            <h2 id="context-hub-heading" class="panel-title">Storytelling Toolkit</h2>
            <p id="toolkit-role-subtitle" class="panel-description">
              AI Q&amp;A, data prep &amp; live refresh, integrity checks, glossary, governance, and impact tracking
            </p>
          </div>

          <div class="lens-switcher toolkit-tabs" role="tablist" aria-label="Storytelling toolkit panels">
            <button type="button" role="tab" class="lens-btn is-active" data-context-tab="ai" aria-selected="true">AI Analyst</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="prep" aria-selected="false">Data Prep</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="ethics" aria-selected="false">Ethics &amp; Checks</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="glossary" aria-selected="false">Glossary &amp; Notes (<span id="notes-count-badge" class="tabular-num">0</span>)</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="governance" aria-selected="false">Governance</button>
            <button type="button" role="tab" class="lens-btn" data-context-tab="impact" aria-selected="false">Impact</button>
          </div>
        </div>

        <!-- 1. AI Analyst (Auto-Insights, Summaries, Natural Language Q&A) -->
        <div id="context-panel-ai" class="context-panel" data-context-panel="ai">
          <div class="ai-toolbar">
            <div class="ai-quick-actions">
              <button type="button" id="ai-insights-btn" class="btn btn-primary btn-sm">Generate Auto-Insights</button>
              <button type="button" id="ai-summary-btn" class="btn btn-secondary btn-sm">Draft Story Summary</button>
            </div>
            <span id="ai-audience-readout" class="panel-description">Tailored for Executive · Standard detail</span>
          </div>

          <form id="ai-qa-form" class="ai-qa-form" novalidate>
            <label class="sr-only" for="ai-question-input">Ask a natural language question about your filtered data</label>
            <input id="ai-question-input" type="text" class="text-input select-studio" placeholder="Ask a question about this dataset (e.g. Which segment drives the biggest gap or risk?)" maxlength="800" required />
            <button type="submit" id="ai-ask-btn" class="btn btn-primary btn-sm">Ask AI</button>
          </form>

          <div id="ai-suggestions" class="ai-suggestions"></div>

          <div id="ai-loading" class="inline-status-box" hidden>
            <p class="state-caption">Analyzing filtered dataset statistics with Gemini...</p>
          </div>

          <div id="ai-error-box" class="alert-error" role="alert" hidden>
            <span id="ai-error-text"></span>
          </div>

          <div id="ai-response-box" class="ai-response-box" hidden>
            <div class="ai-response-head">
              <span id="ai-response-meta" class="field-label"></span>
              <div class="ai-response-actions">
                <button type="button" id="ai-copy-btn" class="btn btn-secondary btn-sm">Copy</button>
                <button type="button" id="ai-save-note-btn" class="btn btn-secondary btn-sm">Save as Team Note</button>
              </div>
            </div>
            <div id="ai-response-text" class="ai-response-text"></div>
          </div>
        </div>

        <!-- 2. Data Prep & Live Refresh -->
        <div id="context-panel-prep" class="context-panel" data-context-panel="prep" hidden>
          <div class="toolkit-split">
            <form id="prep-form" class="toolkit-block" novalidate>
              <h3 class="toolkit-subhead">Data Preparation Pipeline</h3>
              <p class="panel-description">Non-destructive cleaning rules applied consistently to charts, stats, and table exports.</p>

              <label class="prep-checkbox">
                <input type="checkbox" id="prep-dedup" />
                <span>Remove exact duplicate rows before aggregating</span>
              </label>
              <label class="prep-checkbox">
                <input type="checkbox" id="prep-trim" />
                <span>Trim leading/trailing whitespace and collapse extra spaces</span>
              </label>
              <label class="field-stack">
                <span class="field-label">Missing Value Handling</span>
                <select id="prep-missing-strategy" class="select-input select-studio">
                  <option value="keep">Keep missing cells as blank</option>
                  <option value="drop_rows">Drop rows containing blank values</option>
                  <option value="fill_zero">Fill numeric blanks with 0 (text with Unknown)</option>
                  <option value="fill_median">Impute numeric blanks with column median</option>
                </select>
              </label>
              <div class="toolkit-form-actions">
                <button type="submit" id="prep-save-btn" class="btn btn-primary btn-sm">Apply Prep Rules</button>
                <span id="prep-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
              </div>
              <p id="prep-impact-bar" class="prep-impact-bar tabular-num">No active cleaning transforms — using original rows.</p>
            </form>

            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Live Data Refresh</h3>
              <p id="refresh-source-summary" class="panel-description">Source origin and refresh history for this dataset.</p>
              <dl class="lineage-kv tabular-num">
                <div><dt>Source Type</dt><dd id="refresh-source-type">Upload</dd></div>
                <div><dt>Last Synced</dt><dd id="refresh-last-synced">Initial load</dd></div>
                <div><dt>Refresh Count</dt><dd id="refresh-count-val">0</dd></div>
              </dl>
              <div class="toolkit-form-actions">
                <button type="button" id="live-refresh-btn" class="btn btn-secondary btn-sm">Refresh Live Data</button>
                <span id="refresh-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
              </div>
            </div>
          </div>
        </div>

        <!-- 3. Ethics, Integrity Checks & Source Notes -->
        <div id="context-panel-ethics" class="context-panel" data-context-panel="ethics" hidden>
          <div id="ethics-kpi-strip" class="ethics-kpi-strip tabular-num"></div>

          <div class="ethics-warnings-wrap">
            <h3 class="toolkit-subhead">Automated Integrity &amp; Bias Warnings</h3>
            <div id="ethics-warnings-list" class="ethics-warnings-list"></div>
          </div>

          <form id="ethics-notes-form" class="ethics-notes-form" novalidate>
            <h3 class="toolkit-subhead">Source Provenance &amp; Disclosure Notes</h3>
            <p class="panel-description">Published automatically on shareable story pages so readers see sources and caveats.</p>
            <div class="ethics-form-grid">
              <label class="field-stack">
                <span class="field-label">Primary Data Source / Citation</span>
                <input id="ethics-source-input" type="text" class="text-input select-studio" placeholder="e.g. Internal CRM Q1 Export · Finance Warehouse" maxlength="300" />
              </label>
              <label class="field-stack">
                <span class="field-label">Collection Period</span>
                <input id="ethics-period-input" type="text" class="text-input select-studio" placeholder="e.g. Jan 2024 – Mar 2025" maxlength="120" />
              </label>
              <label class="field-stack">
                <span class="field-label">Known Limitations / Scope Exclusions</span>
                <input id="ethics-limitations-input" type="text" class="text-input select-studio" placeholder="e.g. Excludes pilot accounts under 30 days old" maxlength="600" />
              </label>
              <label class="field-stack">
                <span class="field-label">Bias / Sampling Considerations</span>
                <input id="ethics-bias-input" type="text" class="text-input select-studio" placeholder="e.g. North America accounts represent 45% of sample" maxlength="600" />
              </label>
            </div>
            <div class="toolkit-form-actions">
              <button type="submit" id="ethics-save-btn" class="btn btn-primary btn-sm">Save Disclosure Notes</button>
              <span id="ethics-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
            </div>
          </form>
        </div>

        <!-- 4. Glossary & Team Collaboration Notes -->
        <div id="context-panel-glossary" class="context-panel" data-context-panel="glossary" hidden>
          <div class="subtab-bar">
            <div class="lens-switcher" role="tablist" aria-label="Glossary and team notes">
              <button type="button" role="tab" class="lens-btn is-active" data-collab-subtab="glossary-sub" aria-selected="true">Data Glossary</button>
              <button type="button" role="tab" class="lens-btn" data-collab-subtab="notes-sub" aria-selected="false">Team Notes</button>
            </div>
            <div class="share-quick-links">
              <button type="button" id="copy-slack-btn" class="btn btn-secondary btn-sm"><span id="copy-slack-label">Copy for Slack</span></button>
              <button type="button" id="copy-teams-btn" class="btn btn-secondary btn-sm"><span id="copy-teams-label">Copy for Teams</span></button>
              <a id="share-email-link" href="#" class="btn btn-secondary btn-sm">Email Brief</a>
            </div>
          </div>

          <div id="collab-panel-glossary" data-collab-panel="glossary-sub">
            <form id="glossary-form" class="glossary-form" novalidate>
              <label class="field-stack glossary-col-field">
                <span class="field-label">Column / Metric</span>
                <select id="glossary-column-select" class="select-input select-studio">{glossary_col_opts_html}</select>
              </label>
              <label class="field-stack glossary-def-field">
                <span class="field-label">Plain-language definition</span>
                <input id="glossary-definition-input" type="text" class="text-input select-studio" placeholder="e.g. Annualized recurring contract revenue excluding one-time fees" maxlength="600" />
              </label>
              <label class="field-stack glossary-formula-field">
                <span class="field-label">Formula / Source (optional)</span>
                <input id="glossary-formula-input" type="text" class="text-input select-studio" placeholder="e.g. MRR × 12" maxlength="240" />
              </label>
              <button type="submit" id="glossary-save-btn" class="btn btn-primary btn-sm glossary-submit-btn">Save Term</button>
            </form>
            <div id="glossary-list" class="glossary-grid"></div>
          </div>

          <div id="collab-panel-notes" data-collab-panel="notes-sub" hidden>
            <form id="comment-form" class="comment-form" novalidate>
              <div class="comment-form-row">
                <label class="field-stack comment-author-field">
                  <span class="field-label">Your Name</span>
                  <input id="comment-author-input" type="text" class="text-input select-studio" placeholder="e.g. Priya (Analytics)" maxlength="60" />
                </label>
                <label class="field-stack comment-tag-field">
                  <span class="field-label">Note Type</span>
                  <select id="comment-tag-select" class="select-input select-studio">
                    <option value="Insight">Insight</option>
                    <option value="Action Item">Action Item</option>
                    <option value="Question">Question</option>
                    <option value="Decision">Decision</option>
                  </select>
                </label>
                <label class="field-stack comment-text-field">
                  <span class="field-label">Discussion Note</span>
                  <input id="comment-text-input" type="text" class="text-input select-studio" placeholder="Share an observation, decision, or follow-up for the team..." maxlength="1000" required />
                </label>
                <button type="submit" id="comment-submit-btn" class="btn btn-primary btn-sm comment-submit-btn">Post Note</button>
              </div>
            </form>

            <div id="comments-empty" class="deck-empty-state deck-empty-compact">
              <p class="state-caption">No team notes yet. Post an insight or action item above to align stakeholders.</p>
            </div>
            <div id="comments-list" class="comments-list" hidden></div>
          </div>
        </div>

        <!-- 5. Governance (Role-Based Access, Data Lineage, Audit Log) -->
        <div id="context-panel-governance" class="context-panel" data-context-panel="governance" hidden>
          <div class="toolkit-split">
            <form id="governance-role-form" class="toolkit-block" novalidate>
              <h3 class="toolkit-subhead">Role-Based Access Control</h3>
              <p id="gov-role-notice" class="panel-description">Current session role controls edit and publish permissions server-side.</p>
              <div class="gov-form-grid">
                <label class="field-stack">
                  <span class="field-label">Actor Name</span>
                  <input id="gov-actor-input" type="text" class="text-input select-studio" value="Workspace Owner" maxlength="60" />
                </label>
                <label class="field-stack">
                  <span class="field-label">Workspace Role</span>
                  <select id="gov-role-select" class="select-input select-studio">
                    <option value="admin">Admin (Full Access)</option>
                    <option value="editor">Editor (Edit &amp; Publish)</option>
                    <option value="viewer">Viewer (Read-Only)</option>
                  </select>
                </label>
              </div>
              <label id="gov-passcode-wrap" class="field-stack" hidden>
                <span class="field-label">Admin Passcode</span>
                <input id="gov-passcode-input" type="password" class="text-input select-studio" placeholder="Required to switch to Editor/Admin" autocomplete="off" />
              </label>
              <div class="toolkit-form-actions">
                <button type="submit" id="gov-role-submit" class="btn btn-primary btn-sm">Update Role</button>
                <span id="gov-status-msg" class="deck-status-msg" role="status" aria-live="polite"></span>
              </div>
            </form>

            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Data Lineage</h3>
              <p class="panel-description">End-to-end provenance from source ingestion through prep transforms and published stories.</p>
              <ol id="lineage-trail" class="lineage-trail tabular-num"></ol>
            </div>
          </div>

          <div class="audit-section">
            <div class="audit-header">
              <h3 class="toolkit-subhead">Activity Audit Log</h3>
              <button type="button" id="export-audit-btn" class="btn btn-secondary btn-sm">Export Audit CSV</button>
            </div>
            <div id="audit-log-list" class="audit-log-list tabular-num"></div>
          </div>
        </div>

        <!-- 6. Impact (Reader Analytics, Feedback, Outcome Tracking) -->
        <div id="context-panel-impact" class="context-panel" data-context-panel="impact" hidden>
          <div id="impact-kpi-strip" class="ethics-kpi-strip tabular-num"></div>

          <div class="toolkit-split">
            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Published Story Engagement</h3>
              <div id="impact-stories-list" class="impact-list tabular-num"></div>
            </div>

            <div class="toolkit-block">
              <h3 class="toolkit-subhead">Reader Feedback</h3>
              <div id="impact-feedback-list" class="impact-list"></div>
            </div>
          </div>

          <div class="outcomes-section">
            <h3 class="toolkit-subhead">Decision &amp; Outcome Tracker</h3>
            <form id="outcome-form" class="outcome-form" novalidate>
              <label class="field-stack">
                <span class="field-label">Decision / Initiative</span>
                <input id="outcome-title-input" type="text" class="text-input select-studio" placeholder="e.g. Shift Q2 marketing spend to Enterprise NA" maxlength="180" required />
              </label>
              <label class="field-stack">
                <span class="field-label">Owner</span>
                <input id="outcome-owner-input" type="text" class="text-input select-studio" placeholder="e.g. RevOps Lead" maxlength="60" />
              </label>
              <label class="field-stack">
                <span class="field-label">Target Metric</span>
                <input id="outcome-metric-input" type="text" class="text-input select-studio" placeholder="e.g. +12% Net Retention" maxlength="120" />
              </label>
              <label class="field-stack">
                <span class="field-label">Status</span>
                <select id="outcome-status-select" class="select-input select-studio">
                  <option value="Proposed">Proposed</option>
                  <option value="In Progress">In Progress</option>
                  <option value="Achieved">Achieved</option>
                  <option value="Paused">Paused</option>
                </select>
              </label>
              <label class="field-stack">
                <span class="field-label">Measured Result</span>
                <input id="outcome-result-input" type="text" class="text-input select-studio" placeholder="e.g. Tracking +8.4% QoQ" maxlength="240" />
              </label>
              <button type="submit" id="outcome-submit-btn" class="btn btn-primary btn-sm">Log Outcome</button>
            </form>
            <div id="outcomes-list" class="outcomes-list"></div>
          </div>
        </div>
      </section>

      <section id="summary-stats-section" class="panel" aria-labelledby="stats-heading">
        <div class="panel-header stats-panel-header">
          <div>
            <h2 id="stats-heading" class="panel-title">Summary Statistics</h2>
            <p id="stats-subtitle" class="panel-description tabular-num">
              Average, median, and total count across filtered rows
            </p>
          </div>
          <div id="stats-column-picker" class="stats-picker" role="group" aria-label="Select numeric columns for summary statistics"></div>
        </div>

        <div id="stats-loading" class="stats-skeleton" aria-live="polite">
          <div class="skeleton-stat"></div>
          <div class="skeleton-stat"></div>
          <div class="skeleton-stat"></div>
        </div>

        <div id="stats-empty" class="stats-empty-state" hidden>
          <p id="stats-empty-title" class="state-title">No numeric columns selected</p>
          <p id="stats-empty-caption" class="state-caption">
            Choose one or more numeric columns above to compute average, median, and count.
          </p>
        </div>

        <div id="stats-grid" class="stats-grid" hidden></div>
      </section>

      <section id="data-table-section" class="panel" aria-labelledby="table-heading">
        <div class="panel-header table-panel-header">
          <div>
            <h2 id="table-heading" class="panel-title">Filtered Data</h2>
            <p id="table-summary" class="panel-description tabular-num">Loading filtered records...</p>
          </div>

          <div class="table-toolbar">
            <label class="sr-only" for="table-search">Search filtered rows</label>
            <div class="search-field">
              <svg class="search-icon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="11" cy="11" r="8" />
                <line x1="21" y1="21" x2="16.65" y2="16.65" />
              </svg>
              <input id="table-search" type="search" class="text-input table-search" placeholder="Search rows..." autocomplete="off" />
            </div>
            <div class="column-dropdown" id="column-dropdown">
              <button type="button" id="column-toggle-btn" class="btn btn-secondary btn-sm column-toggle-btn" aria-haspopup="true" aria-expanded="false" aria-controls="column-toggle-menu">
                <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <rect x="3" y="3" width="18" height="18" rx="2" />
                  <line x1="9" y1="3" x2="9" y2="21" />
                  <line x1="15" y1="3" x2="15" y2="21" />
                </svg>
                <span id="column-toggle-label">Columns</span>
              </button>
              <div id="column-toggle-menu" class="column-menu" role="dialog" aria-label="Toggle table columns" hidden>
                <div class="column-menu-head">
                  <span class="column-menu-title">Visible Columns</span>
                  <button type="button" id="columns-show-all-btn" class="text-button" disabled>Show all</button>
                </div>
                <div id="column-toggle-list" class="column-menu-list"></div>
              </div>
            </div>
            <label class="rows-per-page">
              <span class="sr-only">Rows per page</span>
              <select id="page-size-select" class="select-input select-compact">
                <option value="25" selected>25 rows</option>
                <option value="50">50 rows</option>
                <option value="100">100 rows</option>
              </select>
            </label>
            <button type="button" id="export-csv-btn" class="btn btn-secondary btn-sm" title="Download visible filtered rows as CSV" disabled>
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="7 10 12 15 17 10" />
                <line x1="12" y1="15" x2="12" y2="3" />
              </svg>
              <span>Export CSV</span>
            </button>
          </div>
        </div>

        <div id="table-truncated-note" class="inline-notice" hidden>
          Showing the first 5,000 matching rows returned by the analysis API. Apply filters to narrow down further.
        </div>

        <div id="table-loading" class="table-skeleton" aria-live="polite">
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
          <div class="skeleton-row"></div>
        </div>

        <div id="table-error" class="chart-state-box" role="alert" hidden>
          <p class="state-title">Could not load filtered rows</p>
          <p id="table-error-message" class="state-caption"></p>
        </div>

        <div id="table-empty" class="chart-state-box" hidden>
          <p class="state-title">No rows match the current filter or search</p>
          <p class="state-caption">Clear your search query or reset sidebar filters to view dataset records.</p>
          <button type="button" id="table-reset-btn" class="btn btn-secondary">Clear Search &amp; Filters</button>
        </div>

        <div id="table-scroll" class="table-scroll" hidden>
          <table class="data-table">
            <thead id="table-head"></thead>
            <tbody id="table-body"></tbody>
          </table>
        </div>

        <div id="table-pagination" class="pagination-bar" hidden>
          <span id="pagination-status" class="pagination-status tabular-num"></span>
          <div class="pagination-controls">
            <button type="button" id="prev-page-btn" class="btn btn-secondary btn-sm">Previous</button>
            <button type="button" id="next-page-btn" class="btn btn-secondary btn-sm">Next</button>
          </div>
        </div>
      </section>
    </main>
  </div>
</div>

<!-- Share & Embed Modal -->
<div id="share-story-modal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="share-modal-title" hidden>
  <div class="modal-dialog">
    <div class="modal-header">
      <div>
        <h2 id="share-modal-title" class="panel-title">Share &amp; Embed Story</h2>
        <p class="panel-description">Publish a live link or responsive iframe embed tied directly to this dataset</p>
      </div>
      <button type="button" class="icon-btn" data-close-modal="share-story-modal" aria-label="Close share dialog">
        <span aria-hidden="true">&times;</span>
      </button>
    </div>

    <div class="modal-body">
      <label class="field-stack">
        <span class="field-label">Story Subtitle / Context (optional)</span>
        <input id="share-story-subtitle" type="text" class="text-input" placeholder="e.g. Q1 Executive Readout · Prepared for Leadership Review" maxlength="300" />
      </label>

      <div id="share-publish-row" class="share-publish-row">
        <button type="button" id="publish-story-btn" class="btn btn-primary">Publish / Update Snapshot</button>
        <span id="share-status-text" class="panel-description" role="status" aria-live="polite"></span>
      </div>

      <div id="share-output-area" class="share-output-area" hidden>
        <div class="share-field-block">
          <div class="share-field-head">
            <span class="field-label">Shareable Story Microsite Link</span>
            <div class="share-field-actions">
              <a id="share-open-link" href="#" target="_blank" rel="noopener noreferrer" class="text-link">Open Story</a>
              <button type="button" id="copy-share-url-btn" class="btn btn-secondary btn-sm">Copy Link</button>
            </div>
          </div>
          <input id="share-url-input" type="text" class="text-input tabular-num" readonly />
        </div>

        <div class="share-field-block">
          <div class="share-field-head">
            <span class="field-label">Responsive Embed Code (Notion, Confluence, Web)</span>
            <button type="button" id="copy-embed-code-btn" class="btn btn-secondary btn-sm">Copy Embed</button>
          </div>
          <textarea id="share-embed-input" class="text-input embed-textarea tabular-num" rows="3" readonly></textarea>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- Full-Screen Presentation Mode Modal -->
<div id="present-story-modal" class="modal-backdrop modal-backdrop-present" role="dialog" aria-modal="true" aria-labelledby="present-slide-title" hidden>
  <div class="present-dialog">
    <div class="present-topbar">
      <div class="present-meta">
        <span id="present-story-name" class="present-story-name"></span>
        <span class="meta-sep" aria-hidden="true">·</span>
        <span id="present-progress" class="tabular-num">Slide 1 of 1</span>
      </div>
      <div class="present-controls">
        <button type="button" id="present-prev-btn" class="btn btn-secondary btn-sm">Previous (←)</button>
        <button type="button" id="present-next-btn" class="btn btn-primary btn-sm">Next (→)</button>
        <button type="button" class="btn btn-secondary btn-sm" data-close-modal="present-story-modal">Exit (Esc)</button>
      </div>
    </div>

    <div class="present-body">
      <div class="present-head">
        <h2 id="present-slide-title" class="present-slide-title"></h2>
        <p id="present-slide-subtitle" class="panel-description tabular-num"></p>
      </div>
      <div class="present-chart-wrap">
        <div id="present-chart-loading" class="chart-skeleton" hidden>
          <p class="state-caption">Rendering live slide visual...</p>
        </div>
        <div id="present-plotly-chart" class="plotly-canvas"></div>
      </div>
      <div class="present-narrative">
        <p id="present-headline" class="story-headline"></p>
        <div class="story-arc-grid">
          <div class="story-beat">
            <p class="story-beat-label"><span class="story-beat-num tabular-num">01.</span> Signal</p>
            <p id="present-signal" class="story-beat-copy"></p>
          </div>
          <div class="story-beat">
            <p class="story-beat-label"><span class="story-beat-num tabular-num">02.</span> Tension &amp; Context</p>
            <p id="present-tension" class="story-beat-copy"></p>
          </div>
          <div class="story-beat">
            <p class="story-beat-label"><span class="story-beat-num tabular-num">03.</span> So What &amp; Next Action</p>
            <p id="present-action" class="story-beat-copy"></p>
          </div>
        </div>
        <div id="present-note-box" class="reader-note-box" hidden>
          <p class="reader-note-label">Presenter Note</p>
          <p id="present-note-text" class="story-beat-copy"></p>
        </div>
      </div>
    </div>
  </div>
</div>

<script id="dashboard-config" type="application/json">{_safe_json_for_script(client_config)}</script>
"""
    return _render_base(
        title="Data Storyteller — Insight Dashboard",
        body_class="page-dashboard",
        csrf_token=csrf_token,
        content=content,
        head_extra='<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" defer></script>',
        scripts_extra='<script src="/static/dashboard/dashboard.js" defer></script>',
    )


def render_story_reader_html(
    csrf_token: str,
    story: dict,
    glossary: dict,
    is_embed: bool,
    ethics_notes: dict | None = None,
    lineage: dict | None = None,
) -> str:
    e = html.escape
    slides = story.get("slides") or []
    ethics_notes = ethics_notes or {}
    lineage = lineage or {}
    header_html = ""
    if not is_embed:
        dash_href = f"/dashboard/?file={quote(str(story.get('filename', '')))}"
        header_html = f"""
  <header class="topbar">
    <a href="/" class="brand-wordmark">
      <img src="/static/dashboard/favicon.svg" alt="Data Storyteller mark" class="brand-icon" width="28" height="28" />
      <span>Data Storyteller</span>
    </a>
    <div class="reader-header-meta">
      <span class="reader-source-label">Live Dataset: {e(str(story.get('original_name', '')))}</span>
    </div>
    <div class="topbar-actions">
      <button type="button" id="contrast-toggle-btn" class="btn btn-secondary btn-sm contrast-toggle-btn" aria-pressed="false">Contrast</button>
      <a href="{e(dash_href)}" class="btn btn-primary btn-sm">Explore in Dashboard</a>
    </div>
  </header>"""

    subtitle_html = f'<p class="reader-subtitle">{e(str(story.get("subtitle", "")))}</p>' if story.get("subtitle") else ""

    glossary_html = ""
    if not is_embed and glossary:
        items_html = "".join(
            f"""
        <div class="reader-glossary-item">
          <dt class="glossary-term">{e(str(col))}</dt>
          <dd class="glossary-def">{e(str(info.get('definition', '')))}</dd>
          {f'<dd class="glossary-formula tabular-num">{e(str(info.get("formula", "")))}</dd>' if info.get('formula') else ''}
        </div>"""
            for col, info in glossary.items()
            if isinstance(info, dict)
        )
        glossary_html = f"""
    <section class="panel reader-glossary-panel" aria-labelledby="reader-glossary-title">
      <div class="panel-header">
        <div>
          <h2 id="reader-glossary-title" class="panel-title">Data Glossary</h2>
          <p class="panel-description">Key definitions and formulas referenced in this story</p>
        </div>
      </div>
      <dl class="reader-glossary-grid">{items_html}</dl>
    </section>"""

    ethics_html = ""
    has_ethics = any(
        bool(ethics_notes.get(k))
        for k in ("source_citation", "collection_period", "limitations", "bias_notes")
    )
    if not is_embed and (has_ethics or lineage.get("source_type")):
        rows_eth = []
        if ethics_notes.get("source_citation"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Source Citation</dt><dd class="glossary-def">{e(str(ethics_notes["source_citation"]))}</dd></div>')
        if ethics_notes.get("collection_period"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Collection Period</dt><dd class="glossary-def">{e(str(ethics_notes["collection_period"]))}</dd></div>')
        if ethics_notes.get("limitations"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Known Limitations</dt><dd class="glossary-def">{e(str(ethics_notes["limitations"]))}</dd></div>')
        if ethics_notes.get("bias_notes"):
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Bias &amp; Sampling Notes</dt><dd class="glossary-def">{e(str(ethics_notes["bias_notes"]))}</dd></div>')
        if lineage.get("source_type"):
            src_lbl = str(lineage.get("source_type", "upload")).replace("_", " ").title()
            ref_lbl = f" · Last refreshed {lineage.get('last_refreshed_at', '')[:10]}" if lineage.get("last_refreshed_at") else ""
            rows_eth.append(f'<div class="reader-glossary-item"><dt class="glossary-term">Provenance</dt><dd class="glossary-def tabular-num">{e(src_lbl)}{e(ref_lbl)}</dd></div>')
        ethics_html = f"""
    <section class="panel reader-glossary-panel" aria-labelledby="reader-ethics-title">
      <div class="panel-header">
        <div>
          <h2 id="reader-ethics-title" class="panel-title">Source Notes &amp; Transparency</h2>
          <p class="panel-description">Dataset provenance, limitations, and methodology context</p>
        </div>
      </div>
      <dl class="reader-glossary-grid">{''.join(rows_eth)}</dl>
    </section>"""

    feedback_html = ""
    if not is_embed:
        feedback_html = """
    <section class="panel reader-feedback-panel" aria-labelledby="reader-feedback-title">
      <div class="panel-header">
        <div>
          <h2 id="reader-feedback-title" class="panel-title">Reader Feedback</h2>
          <p class="panel-description">Let the story author know if these insights were clear and actionable</p>
        </div>
      </div>
      <form id="reader-feedback-form" class="reader-feedback-form" novalidate>
        <div class="feedback-sentiment-group" role="group" aria-label="Story clarity rating">
          <button type="button" class="btn btn-secondary btn-sm feedback-choice is-active" data-feedback-sentiment="helpful" aria-pressed="true">Clear &amp; Actionable</button>
          <button type="button" class="btn btn-secondary btn-sm feedback-choice" data-feedback-sentiment="needs_context" aria-pressed="false">Needs More Context</button>
        </div>
        <input id="reader-feedback-name" type="text" class="text-input select-studio" placeholder="Your name (optional)" maxlength="60" />
        <input id="reader-feedback-comment" type="text" class="text-input select-studio" placeholder="Optional takeaway, question, or decision triggered by this story..." maxlength="600" />
        <button type="submit" id="reader-feedback-submit" class="btn btn-primary btn-sm">Submit Feedback</button>
        <span id="reader-feedback-status" class="deck-status-msg" role="status" aria-live="polite"></span>
      </form>
    </section>"""

    story_payload = {
        "story": story,
        "glossary": glossary,
        "ethics_notes": ethics_notes,
        "lineage": lineage,
        "is_embed": is_embed,
    }
    content = f"""
<div class="reader-shell{" is-embed" if is_embed else ""}">
  {header_html}
  <main id="main-content" class="reader-main">
    <section class="reader-hero">
      <div>
        <p class="dataset-eyebrow">Published Data Story</p>
        <h1 class="reader-title">{e(str(story.get('title', 'Data Story')))}</h1>
        {subtitle_html}
      </div>
      <div class="reader-controls">
        <span id="reader-progress" class="reader-progress tabular-num">Slide 1 of {len(slides)}</span>
        <div class="reader-nav-group">
          <button type="button" id="reader-prev-btn" class="btn btn-secondary btn-sm">Previous</button>
          <button type="button" id="reader-next-btn" class="btn btn-primary btn-sm">Next Slide</button>
        </div>
      </div>
    </section>

    <div id="reader-slide-tabs" class="reader-slide-tabs" role="tablist" aria-label="Story slides"></div>

    <section class="panel reader-stage-panel" aria-live="polite">
      <div class="panel-header reader-slide-header">
        <div>
          <h2 id="reader-slide-title" class="panel-title">Loading slide...</h2>
          <p id="reader-slide-meta" class="panel-description tabular-num"></p>
        </div>
        <span id="reader-slide-lens" class="reader-lens-label"></span>
      </div>

      <div class="reader-stage-body">
        <div class="reader-chart-wrap">
          <div id="reader-chart-loading" class="chart-skeleton">
            <div class="skeleton-bars">
              <span class="skeleton-bar" style="height: 45%"></span>
              <span class="skeleton-bar" style="height: 78%"></span>
              <span class="skeleton-bar" style="height: 60%"></span>
              <span class="skeleton-bar" style="height: 85%"></span>
            </div>
            <p class="state-caption">Loading live chart from dataset...</p>
          </div>
          <div id="reader-chart-error" class="chart-state-box" role="alert" hidden>
            <p class="state-title">Unable to load slide chart</p>
            <p id="reader-chart-error-msg" class="state-caption"></p>
          </div>
          <div id="reader-plotly-chart" class="plotly-canvas" hidden></div>
        </div>

        <div class="reader-narrative-band">
          <p id="reader-headline" class="story-headline"></p>
          <div class="story-arc-grid">
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">01.</span> Signal</p>
              <p id="reader-signal" class="story-beat-copy"></p>
            </div>
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">02.</span> Tension &amp; Context</p>
              <p id="reader-tension" class="story-beat-copy"></p>
            </div>
            <div class="story-beat">
              <p class="story-beat-label"><span class="story-beat-num tabular-num">03.</span> So What &amp; Next Action</p>
              <p id="reader-action" class="story-beat-copy"></p>
            </div>
          </div>
          <div id="reader-note-box" class="reader-note-box" hidden>
            <p class="reader-note-label">Author Note</p>
            <p id="reader-note-text" class="story-beat-copy"></p>
          </div>
        </div>
      </div>
    </section>
    {glossary_html}
    {ethics_html}
    {feedback_html}
  </main>
</div>
<script id="story-reader-config" type="application/json">{_safe_json_for_script(story_payload)}</script>
"""
    return _render_base(
        title=f"{story.get('title', 'Data Story')} — Data Storyteller",
        body_class="page-story-embed" if is_embed else "page-story-reader",
        csrf_token=csrf_token,
        content=content,
        head_extra='<script src="https://cdn.plot.ly/plotly-2.35.2.min.js" defer></script>',
        scripts_extra='<script src="/static/dashboard/story_reader.js" defer></script>',
    )


def _extract_multipart_file(content_type: str, body: bytes) -> tuple[str | None, bytes | None]:
    raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_msg)
    if not msg.is_multipart():
        return None, None
    for part in msg.iter_parts():
        if part.get_param("name", header="content-disposition") == "file":
            filename = part.get_filename()
            payload = part.get_payload(decode=True)
            return filename, payload
    return None, None


class DataStorytellerHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        return

    def _is_https(self) -> bool:
        proto = self.headers.get("X-Forwarded-Proto", "")
        return proto.lower() == "https"

    def _get_or_create_session(self) -> tuple[str, dict, bool]:
        cookie_header = self.headers.get("Cookie", "")
        sid = None
        if cookie_header:
            jar = SimpleCookie()
            try:
                jar.load(cookie_header)
                if "ds_sid" in jar:
                    sid = jar["ds_sid"].value
            except Exception:
                sid = None

        if sid and sid in SESSIONS:
            return sid, SESSIONS[sid], False

        new_sid = secrets.token_urlsafe(32)
        session = {
            "csrf_token": secrets.token_urlsafe(24),
            "file_session": None,
            "role": "admin",
            "actor": "Workspace Owner",
            "is_owner": True,
        }
        SESSIONS[new_sid] = session
        return new_sid, session, True

    def _get_governance_state(self, session: dict) -> dict:
        role = session.get("role", "admin")
        if role not in ALLOWED_ROLES:
            role = "admin"
            session["role"] = role
        actor = str(session.get("actor") or "Workspace Owner")
        passcode_required = bool((os.environ.get("ADMIN_PASSCODE") or "").strip())
        return {
            "role": role,
            "actor": actor,
            "can_edit": role in ("editor", "admin"),
            "is_admin": role == "admin",
            "passcode_required": passcode_required,
        }

    def _require_editor(self, session: dict, sid: str, is_new: bool) -> dict | None:
        gov = self._get_governance_state(session)
        if not gov["can_edit"]:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {
                    "error": (
                        "Read-only Viewer role is active. Switch to Editor or Admin in the Governance tab to make changes."
                    )
                },
                sid,
                is_new,
            )
            return None
        return gov

    def _send_session_cookie(self, sid: str) -> None:
        if self._is_https():
            cookie_val = f"ds_sid={sid}; Path=/; HttpOnly; Secure; SameSite=None; Partitioned"
        else:
            cookie_val = f"ds_sid={sid}; Path=/; HttpOnly; SameSite=Lax"
        self.send_header("Set-Cookie", cookie_val)

    def _send_html(self, status_code: int, html_body: str, sid: str, is_new: bool) -> None:
        encoded = html_body.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if is_new:
            self._send_session_cookie(sid)
        self.end_headers()
        self.wfile.write(encoded)

    def _send_json(self, status_code: int, payload: dict, sid: str | None = None, is_new: bool = False) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        if sid and is_new:
            self._send_session_cookie(sid)
        self.end_headers()
        self.wfile.write(encoded)

    def _send_redirect(self, location: str, sid: str | None = None, is_new: bool = False) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        if sid and is_new:
            self._send_session_cookie(sid)
        self.end_headers()

    def _read_body(self) -> bytes:
        length_header = self.headers.get("Content-Length", "0")
        try:
            length = int(length_header)
        except ValueError:
            raise ValueError("Invalid Content-Length.")
        if length < 0 or length > MAX_UPLOAD_BYTES:
            raise ValueError("Request payload exceeds size limit.")
        return self.rfile.read(length) if length > 0 else b""

    def _get_valid_file_session(self, session: dict, query_filename: str | None = None) -> dict | None:
        file_session = session.get("file_session")
        if isinstance(file_session, dict) and file_session.get("filename"):
            try:
                path = resolve_safe_media_path(file_session["filename"])
                if path.exists():
                    return file_session
            except ValueError:
                pass
            session["file_session"] = None

        if query_filename:
            try:
                path = resolve_safe_media_path(query_filename)
                if path.exists():
                    _, _, metadata = load_dataset_cached(str(path))
                    file_id = path.stem
                    fallback = {
                        "file_id": file_id,
                        "filename": path.name,
                        "original_name": ORIGINAL_NAMES.get(path.name, path.name),
                        "metadata": metadata,
                    }
                    session["file_session"] = fallback
                    return fallback
            except Exception:
                return None

        return None

    def _load_prepared_dataset(self, full_path: Path, file_id: str):
        columns, raw_records, metadata = load_dataset_cached(str(full_path))
        prep_cfg = {}
        try:
            prep_cfg = load_workspace_context(MEDIA_ROOT, file_id).get("prep", {})
        except ValueError:
            prep_cfg = {}
        numeric_cols = set(metadata.get("numerical", {}).keys())
        prepared_records, prep_stats = apply_data_prep(raw_records, columns, numeric_cols, prep_cfg)
        return columns, prepared_records, metadata, prep_stats

    def do_HEAD(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/health", "/healthz"):
            body = b'{"status":"ok"}'
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return
        if path in ("/", "/dashboard", "/dashboard/"):
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            return
        self.send_response(HTTPStatus.OK)
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/health", "/healthz"):
            body = json.dumps({"status": "ok"}).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            asset = resolve_safe_static_path(rel)
            if not asset:
                self.send_error(HTTPStatus.NOT_FOUND, "Static asset not found")
                return
            mime, _ = mimetypes.guess_type(str(asset))
            if asset.suffix == ".svg":
                mime = "image/svg+xml"
            elif asset.suffix == ".css":
                mime = "text/css; charset=utf-8"
            elif asset.suffix == ".js":
                mime = "application/javascript; charset=utf-8"
            data = asset.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/favicon.ico":
            self._send_redirect("/static/dashboard/favicon.svg")
            return

        sid, session, is_new = self._get_or_create_session()

        if path == "/":
            active = self._get_valid_file_session(session)
            page = render_landing_html(session["csrf_token"], active)
            self._send_html(HTTPStatus.OK, page, sid, is_new)
            return

        if path in ("/dashboard", "/dashboard/"):
            qs = parse_qs(parsed.query)
            query_file = qs.get("file", [None])[0]
            active = self._get_valid_file_session(session, query_filename=query_file)
            if not active:
                self._send_redirect("/", sid, is_new)
                return
            page = render_dashboard_html(session["csrf_token"], active)
            self._send_html(HTTPStatus.OK, page, sid, is_new)
            return

        if path.startswith("/story/") or path.startswith("/embed/"):
            is_embed = path.startswith("/embed/")
            prefix = "/embed/" if is_embed else "/story/"
            story_id = unquote(path[len(prefix):]).strip("/")
            story = load_story(MEDIA_ROOT, story_id)
            if not story:
                self.send_error(HTTPStatus.NOT_FOUND, "Story not found")
                return
            glossary = {}
            ethics_notes = {}
            lineage = {}
            if story.get("file_id"):
                try:
                    ws = load_workspace_context(MEDIA_ROOT, story["file_id"])
                    glossary = ws.get("glossary", {})
                    ethics_notes = ws.get("ethics_notes", {})
                    lineage = ws.get("lineage", {})
                except ValueError:
                    glossary = {}
            page = render_story_reader_html(
                session["csrf_token"],
                story,
                glossary,
                is_embed=is_embed,
                ethics_notes=ethics_notes,
                lineage=lineage,
            )
            self._send_html(HTTPStatus.OK, page, sid, is_new)
            return

        if path in ("/api/stories", "/api/stories/"):
            qs = parse_qs(parsed.query)
            file_id = qs.get("file_id", [""])[0]
            stories = list_stories_for_file(MEDIA_ROOT, file_id)
            self._send_json(HTTPStatus.OK, {"stories": stories}, sid, is_new)
            return

        if path.startswith("/api/stories/"):
            story_id = unquote(path[len("/api/stories/"):]).strip("/")
            story = load_story(MEDIA_ROOT, story_id)
            if not story:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Story not found."}, sid, is_new)
                return
            self._send_json(HTTPStatus.OK, {"story": story}, sid, is_new)
            return

        if path.startswith("/api/workspace/"):
            parts = [p for p in unquote(path[len("/api/workspace/"):]).split("/") if p]
            if len(parts) == 1:
                try:
                    ctx = load_workspace_context(MEDIA_ROOT, parts[0])
                    ctx["impact"] = compute_impact_summary(MEDIA_ROOT, parts[0])
                    ctx["governance"] = self._get_governance_state(session)
                    self._send_json(HTTPStatus.OK, ctx, sid, is_new)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
                return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        sid, session, is_new = self._get_or_create_session()

        if path in ("/session/clear", "/session/clear/"):
            try:
                self._read_body()
            except ValueError:
                pass
            session["file_session"] = None
            self._send_redirect("/", sid, is_new)
            return

        if path in ("/api/upload", "/api/upload/"):
            self._handle_upload(sid, session, is_new)
            return

        if path in ("/api/connect/url", "/api/connect/url/"):
            self._handle_connect_url(sid, session, is_new)
            return

        if path in ("/api/connect/sample", "/api/connect/sample/"):
            self._handle_connect_sample(sid, session, is_new)
            return

        if path in ("/api/analyze", "/api/analyze/"):
            self._handle_analyze(sid, is_new)
            return

        if path in ("/api/chart/generate", "/api/chart/generate/"):
            self._handle_generate_chart(sid, is_new)
            return

        if path in ("/api/ai/ask", "/api/ai/ask/"):
            self._handle_ai_ask(sid, session, is_new)
            return

        if path in ("/api/governance/role", "/api/governance/role/"):
            self._handle_governance_role(sid, session, is_new)
            return

        if path in ("/api/stories", "/api/stories/"):
            self._handle_save_story(sid, session, is_new)
            return

        if path.startswith("/api/stories/"):
            parts = [p for p in unquote(path[len("/api/stories/"):]).split("/") if p]
            if len(parts) == 2 and parts[1] == "telemetry":
                self._handle_story_telemetry(parts[0], sid, is_new)
                return
            if len(parts) == 2 and parts[1] == "feedback":
                self._handle_story_feedback(parts[0], sid, is_new)
                return

        if path.startswith("/api/workspace/"):
            parts = [p for p in unquote(path[len("/api/workspace/"):]).split("/") if p]
            if len(parts) == 2:
                fid, sub = parts[0], parts[1]
                if sub == "glossary":
                    self._handle_save_glossary(fid, sid, session, is_new)
                    return
                if sub == "comments":
                    self._handle_workspace_comments(fid, sid, session, is_new)
                    return
                if sub == "annotations":
                    self._handle_workspace_annotations(fid, sid, session, is_new)
                    return
                if sub == "prep":
                    self._handle_workspace_prep(fid, sid, session, is_new)
                    return
                if sub == "ethics":
                    self._handle_workspace_ethics(fid, sid, session, is_new)
                    return
                if sub == "outcomes":
                    self._handle_workspace_outcomes(fid, sid, session, is_new)
                    return
                if sub == "refresh":
                    self._handle_workspace_refresh(fid, sid, session, is_new)
                    return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    def _handle_upload(self, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            body = self._read_body()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
            return

        content_type = self.headers.get("Content-Type", "")
        orig_name, file_bytes = _extract_multipart_file(content_type, body)
        if not orig_name or file_bytes is None:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "No file uploaded."}, sid, is_new)
            return

        clean_orig = os.path.basename(orig_name)
        ext = os.path.splitext(clean_orig)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "Only .csv and .xlsx files are allowed."},
                sid,
                is_new,
            )
            return

        file_id = str(uuid.uuid4())
        saved_filename = f"{file_id}{ext}"
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
        full_path = resolve_safe_media_path(saved_filename)
        full_path.write_bytes(file_bytes)

        try:
            _, _, metadata = load_dataset_cached(str(full_path))
        except Exception as exc:
            if full_path.exists():
                full_path.unlink()
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"Could not parse dataset: {exc}"},
                sid,
                is_new,
            )
            return

        update_workspace_lineage(
            MEDIA_ROOT,
            file_id,
            source_type="upload",
            original_name=clean_orig,
            original_rows=metadata.get("row_count", 0),
            original_cols=len(metadata.get("columns", [])),
        )
        append_audit_event(
            MEDIA_ROOT,
            file_id,
            action="dataset.upload",
            detail=f"Uploaded {clean_orig} ({metadata.get('row_count', 0)} rows)",
            actor=gov["actor"],
            role=gov["role"],
        )

        ORIGINAL_NAMES[saved_filename] = clean_orig
        payload = {
            "file_id": file_id,
            "filename": saved_filename,
            "original_name": clean_orig,
            "metadata": metadata,
        }
        session["file_session"] = payload
        self._send_json(HTTPStatus.CREATED, payload, sid, is_new)

    def _parse_json_body(self) -> dict:
        body = self._read_body()
        if not body:
            return {}
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Request body must be a JSON object.")
        return data

    def _handle_analyze(self, sid: str, is_new: bool) -> None:
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        file_id = data.get("file_id")
        filename = data.get("filename")
        filters = data.get("filters", {})

        if not file_id or not filename:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "file_id and filename are required."},
                sid,
                is_new,
            )
            return

        try:
            full_path = resolve_safe_media_path(filename)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
            return

        if not full_path.exists():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found."}, sid, is_new)
            return

        try:
            columns, records, metadata, prep_stats = self._load_prepared_dataset(full_path, str(file_id))
            filtered = apply_dynamic_filters(records, columns, filters)
            sliced = filtered[:MAX_ANALYZE_RESPONSE_ROWS]
            numerical_cols = list(metadata.get("numerical", {}).keys())
            categorical_cols = list(metadata.get("categorical", {}).keys())
            summary_stats = compute_numeric_summary(filtered, numerical_cols)
            ethics_report = compute_ethics_and_integrity_report(
                records, filtered, columns, numerical_cols, categorical_cols
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "total_rows": len(records),
                    "filtered_rows": len(filtered),
                    "returned_rows": len(sliced),
                    "truncated": len(filtered) > MAX_ANALYZE_RESPONSE_ROWS,
                    "columns": columns,
                    "summary_stats": summary_stats,
                    "prep_stats": prep_stats,
                    "ethics_report": ethics_report,
                    "data": sliced,
                },
                sid,
                is_new,
            )
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_generate_chart(self, sid: str, is_new: bool) -> None:
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        file_id = data.get("file_id")
        filename = data.get("filename")
        filters = data.get("filters", {})
        chart_type = data.get("chart_type")
        x_axis = data.get("x_axis")
        y_axis = data.get("y_axis")

        if not all([file_id, filename, chart_type, x_axis, y_axis]):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "file_id, filename, chart_type, x_axis, and y_axis are required."},
                sid,
                is_new,
            )
            return

        try:
            full_path = resolve_safe_media_path(filename)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
            return

        if not full_path.exists():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found."}, sid, is_new)
            return

        try:
            columns, records, _, _ = self._load_prepared_dataset(full_path, str(file_id))
            filtered = apply_dynamic_filters(records, columns, filters)
            if not filtered:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": (
                            "No data matches your active filters. "
                            "Try widening a range slider or clearing category filters."
                        )
                    },
                    sid,
                    is_new,
                )
                return

            chart_data = generate_plotly_chart(filtered, columns, chart_type, x_axis, y_axis)
            self._send_json(
                HTTPStatus.OK,
                {"success": True, "chart_data": chart_data},
                sid,
                is_new,
            )
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_ai_ask(self, sid: str, session: dict, is_new: bool) -> None:
        gov = self._get_governance_state(session)
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        file_id = str(data.get("file_id", "")).strip()
        filename = str(data.get("filename", "")).strip()
        filters = data.get("filters", {})
        mode = str(data.get("mode", "qa")).strip().lower()
        question = str(data.get("question", "")).strip()
        audience = str(data.get("audience", "executive")).strip().lower()
        detail_level = str(data.get("detail_level", "standard")).strip().lower()
        active_chart = data.get("active_chart") if isinstance(data.get("active_chart"), dict) else {}

        if not file_id or not filename:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "file_id and filename are required."}, sid, is_new)
            return

        try:
            full_path = resolve_safe_media_path(filename)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
            return

        if not full_path.exists():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found."}, sid, is_new)
            return

        try:
            columns, records, metadata, _ = self._load_prepared_dataset(full_path, file_id)
            filtered = apply_dynamic_filters(records, columns, filters)
            num_cols = list(metadata.get("numerical", {}).keys())
            cat_cols = list(metadata.get("categorical", {}).keys())
            summary_stats = compute_numeric_summary(filtered, num_cols)
            ethics = compute_ethics_and_integrity_report(records, filtered, columns, num_cols, cat_cols)
            ws_ctx = load_workspace_context(MEDIA_ROOT, file_id)
            dataset_name = ORIGINAL_NAMES.get(filename) or ws_ctx.get("lineage", {}).get("original_name") or filename

            brief = build_dataset_context_brief(
                dataset_name=dataset_name,
                total_rows=len(records),
                filtered_rows=len(filtered),
                columns=columns,
                summary_stats=summary_stats,
                category_snapshots=ethics.get("category_snapshots", {}),
                active_chart=active_chart,
                active_filters=filters if isinstance(filters, dict) else {},
                glossary=ws_ctx.get("glossary", {}),
                ethics_summary=ethics,
            )
            result = call_gemini_text(
                prompt=question,
                context_brief=brief,
                audience=audience,
                detail_level=detail_level,
                mode=mode,
            )
            append_audit_event(
                MEDIA_ROOT,
                file_id,
                action=f"ai.{mode}",
                detail=f"AI {mode} ({audience}/{detail_level})" + (f": {question[:90]}" if question else ""),
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, result, sid, is_new)
        except GeminiServiceError as exc:
            self._send_json(exc.status_code, {"error": str(exc)}, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_governance_role(self, sid: str, session: dict, is_new: bool) -> None:
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        requested_role = str(data.get("role", "")).strip().lower()
        actor = str(data.get("actor", "")).strip()[:60]
        passcode = str(data.get("passcode", ""))
        file_id = str(data.get("file_id", "")).strip()

        if requested_role not in ALLOWED_ROLES:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Role must be viewer, editor, or admin."}, sid, is_new)
            return

        env_passcode = (os.environ.get("ADMIN_PASSCODE") or "").strip()
        is_owner = bool(session.get("is_owner", False))
        if requested_role in ("editor", "admin"):
            if env_passcode:
                if not hmac.compare_digest(passcode, env_passcode):
                    self._send_json(
                        HTTPStatus.FORBIDDEN,
                        {"error": "Admin passcode required to elevate to Editor or Admin."},
                        sid,
                        is_new,
                    )
                    return
            elif not is_owner:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "Only the workspace owner can elevate roles."},
                    sid,
                    is_new,
                )
                return

        session["role"] = requested_role
        if actor:
            session["actor"] = actor
        gov = self._get_governance_state(session)
        if file_id:
            try:
                append_audit_event(
                    MEDIA_ROOT,
                    file_id,
                    action="governance.role_change",
                    detail=f"Active workspace role set to {requested_role.upper()}",
                    actor=gov["actor"],
                    role=gov["role"],
                )
            except ValueError:
                pass
        self._send_json(HTTPStatus.OK, {"governance": gov}, sid, is_new)

    def _handle_connect_url(self, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        raw_url = str(data.get("url", "")).strip()
        try:
            orig_name, raw_bytes = fetch_public_csv_url(raw_url)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
            return

        file_id = str(uuid.uuid4())
        saved_filename = f"{file_id}.csv"
        MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
        full_path = resolve_safe_media_path(saved_filename)
        full_path.write_bytes(raw_bytes)

        try:
            _, _, metadata = load_dataset_cached(str(full_path))
        except Exception as exc:
            if full_path.exists():
                full_path.unlink()
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"Could not parse remote CSV: {exc}"},
                sid,
                is_new,
            )
            return

        update_workspace_lineage(
            MEDIA_ROOT,
            file_id,
            source_type="live_url",
            original_name=orig_name,
            source_url=raw_url,
            original_rows=metadata.get("row_count", 0),
            original_cols=len(metadata.get("columns", [])),
        )
        append_audit_event(
            MEDIA_ROOT,
            file_id,
            action="dataset.connect_url",
            detail=f"Connected public URL ({orig_name}, {metadata.get('row_count', 0)} rows)",
            actor=gov["actor"],
            role=gov["role"],
        )

        ORIGINAL_NAMES[saved_filename] = orig_name
        payload = {
            "file_id": file_id,
            "filename": saved_filename,
            "original_name": orig_name,
            "metadata": metadata,
        }
        session["file_session"] = payload
        self._send_json(HTTPStatus.CREATED, payload, sid, is_new)

    def _handle_connect_sample(self, sid: str, session: dict, is_new: bool) -> None:
        gov = self._get_governance_state(session)
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        sample_id = str(data.get("sample_id", "")).strip()
        try:
            file_id, saved_filename, orig_name = materialize_sample_dataset(sample_id, MEDIA_ROOT)
            full_path = resolve_safe_media_path(saved_filename)
            _, _, metadata = load_dataset_cached(str(full_path))
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)
            return

        update_workspace_lineage(
            MEDIA_ROOT,
            file_id,
            source_type="sample",
            original_name=orig_name,
            original_rows=metadata.get("row_count", 0),
            original_cols=len(metadata.get("columns", [])),
        )
        append_audit_event(
            MEDIA_ROOT,
            file_id,
            action="dataset.connect_sample",
            detail=f"Loaded sample dataset '{orig_name}'",
            actor=gov["actor"],
            role=gov["role"],
        )

        ORIGINAL_NAMES[saved_filename] = orig_name
        payload = {
            "file_id": file_id,
            "filename": saved_filename,
            "original_name": orig_name,
            "metadata": metadata,
        }
        session["file_session"] = payload
        self._send_json(HTTPStatus.OK, payload, sid, is_new)

    def _handle_save_story(self, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"}, sid, is_new)
            return

        file_id = str(data.get("file_id", "")).strip()
        filename = str(data.get("filename", "")).strip()
        if not file_id or not filename:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "file_id and filename are required."},
                sid,
                is_new,
            )
            return

        try:
            full_path = resolve_safe_media_path(filename)
            if not full_path.exists():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Dataset file not found."}, sid, is_new)
                return
            saved = save_story(
                MEDIA_ROOT,
                story_id=data.get("story_id"),
                file_id=file_id,
                filename=filename,
                original_name=str(data.get("original_name", filename)),
                title=str(data.get("title", "Untitled Data Story")),
                subtitle=str(data.get("subtitle", "")),
                slides=data.get("slides", []),
            )
            append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="story.publish",
                detail=f"Saved story '{saved['title']}' ({len(saved['slides'])} slides)",
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, {"story": saved}, sid, is_new)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_story_telemetry(self, story_id: str, sid: str, is_new: bool) -> None:
        try:
            data = self._parse_json_body()
            analytics = record_story_telemetry(
                MEDIA_ROOT,
                story_id,
                event=str(data.get("event", "view")),
                is_embed=bool(data.get("is_embed", False)),
                slide_index=data.get("slide_index"),
            )
            if analytics is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Story not found."}, sid, is_new)
                return
            self._send_json(HTTPStatus.OK, {"analytics": analytics}, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_story_feedback(self, story_id: str, sid: str, is_new: bool) -> None:
        try:
            data = self._parse_json_body()
            entry = add_story_feedback(
                MEDIA_ROOT,
                story_id,
                sentiment=str(data.get("sentiment", "")),
                comment=str(data.get("comment", "")),
                slide_index=data.get("slide_index", 0),
                reader_name=str(data.get("reader_name", "")),
            )
            self._send_json(HTTPStatus.CREATED, {"feedback": entry}, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_save_glossary(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            col = str(data.get("column", ""))
            ctx = save_glossary_entry(
                MEDIA_ROOT,
                file_id,
                column=col,
                definition=str(data.get("definition", "")),
                formula=str(data.get("formula", "")),
            )
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="glossary.update",
                detail=f"Updated glossary term '{col}'",
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, ctx, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_workspace_comments(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            action = str(data.get("action", "add"))
            if action == "delete":
                ctx = delete_workspace_comment(
                    MEDIA_ROOT,
                    file_id,
                    comment_id=str(data.get("comment_id", "")),
                )
                detail = "Deleted a team note"
            else:
                ctx = add_workspace_comment(
                    MEDIA_ROOT,
                    file_id,
                    author=str(data.get("author", gov["actor"])),
                    tag=str(data.get("tag", "Insight")),
                    text=str(data.get("text", "")),
                    context_label=str(data.get("context_label", "")),
                )
                detail = f"Posted [{data.get('tag', 'Insight')}] note"
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="notes.update",
                detail=detail,
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, ctx, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_workspace_annotations(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            action = str(data.get("action", "add"))
            if action == "delete":
                ctx = delete_workspace_annotation(
                    MEDIA_ROOT,
                    file_id,
                    annotation_id=str(data.get("annotation_id", "")),
                )
                detail = "Removed chart annotation"
            else:
                ctx = save_workspace_annotation(
                    MEDIA_ROOT,
                    file_id,
                    chart_type=str(data.get("chart_type", "bar")),
                    x_axis=str(data.get("x_axis", "")),
                    y_axis=str(data.get("y_axis", "")),
                    x_value=str(data.get("x_value", "")),
                    y_value=str(data.get("y_value", "")),
                    text=str(data.get("text", "")),
                    author=gov["actor"],
                )
                detail = f"Pinned annotation on {data.get('x_value', 'chart')}"
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="annotation.update",
                detail=detail,
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, ctx, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_workspace_prep(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            dedup = bool(data.get("deduplicate", False))
            trim = bool(data.get("trim_whitespace", False))
            strategy = str(data.get("missing_strategy", "keep"))
            ctx = save_workspace_prep(
                MEDIA_ROOT,
                file_id,
                deduplicate=dedup,
                trim_whitespace=trim,
                missing_strategy=strategy,
            )
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="prep.update",
                detail=f"Prep rules updated (dedup={dedup}, trim={trim}, missing={strategy})",
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, ctx, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_workspace_ethics(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            ctx = save_workspace_ethics_notes(
                MEDIA_ROOT,
                file_id,
                source_citation=str(data.get("source_citation", "")),
                collection_period=str(data.get("collection_period", "")),
                limitations=str(data.get("limitations", "")),
                bias_notes=str(data.get("bias_notes", "")),
            )
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="ethics.update",
                detail="Updated source citation and ethics disclosure notes",
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(HTTPStatus.OK, ctx, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_workspace_outcomes(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            action = str(data.get("action", "save"))
            if action == "delete":
                ctx = delete_workspace_outcome(
                    MEDIA_ROOT,
                    file_id,
                    outcome_id=str(data.get("outcome_id", "")),
                )
                detail = "Removed tracked outcome"
            else:
                ctx = save_workspace_outcome(
                    MEDIA_ROOT,
                    file_id,
                    outcome_id=data.get("outcome_id"),
                    title=str(data.get("title", "")),
                    owner=str(data.get("owner", gov["actor"])),
                    metric=str(data.get("metric", "")),
                    status=str(data.get("status", "Proposed")),
                    result=str(data.get("result", "")),
                )
                detail = f"Tracked outcome '{data.get('title', '')}' ({data.get('status', 'Proposed')})"
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="impact.outcome",
                detail=detail,
                actor=gov["actor"],
                role=gov["role"],
            )
            ctx["impact"] = compute_impact_summary(MEDIA_ROOT, file_id)
            self._send_json(HTTPStatus.OK, ctx, sid, is_new)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)

    def _handle_workspace_refresh(self, file_id: str, sid: str, session: dict, is_new: bool) -> None:
        gov = self._require_editor(session, sid, is_new)
        if not gov:
            return
        try:
            data = self._parse_json_body()
            filename = str(data.get("filename", "")).strip()
            if not filename:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "filename is required."}, sid, is_new)
                return

            full_path = resolve_safe_media_path(filename)
            ws_ctx = load_workspace_context(MEDIA_ROOT, file_id)
            source_url = (ws_ctx.get("lineage") or {}).get("source_url", "").strip()

            if source_url:
                orig_name, raw_bytes = fetch_public_csv_url(source_url)
                full_path.write_bytes(raw_bytes)
                load_dataset_cached.cache_clear()
                _, _, metadata = load_dataset_cached(str(full_path))
                ctx = update_workspace_lineage(
                    MEDIA_ROOT,
                    file_id,
                    source_type="live_url",
                    original_name=orig_name,
                    source_url=source_url,
                    original_rows=metadata.get("row_count", 0),
                    original_cols=len(metadata.get("columns", [])),
                    is_refresh=True,
                )
                ctx = append_audit_event(
                    MEDIA_ROOT,
                    file_id,
                    action="dataset.live_refresh",
                    detail=f"Refreshed live CSV from remote source ({metadata.get('row_count', 0)} rows)",
                    actor=gov["actor"],
                    role=gov["role"],
                )
                self._send_json(
                    HTTPStatus.OK,
                    {"refreshed": True, "mode": "live_url", "metadata": metadata, "workspace": ctx},
                    sid,
                    is_new,
                )
                return

            if not full_path.exists():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Dataset file not found."}, sid, is_new)
                return

            load_dataset_cached.cache_clear()
            _, _, metadata = load_dataset_cached(str(full_path))
            ctx = update_workspace_lineage(
                MEDIA_ROOT,
                file_id,
                source_type=(ws_ctx.get("lineage") or {}).get("source_type", "upload"),
                original_name=(ws_ctx.get("lineage") or {}).get("original_name") or filename,
                original_rows=metadata.get("row_count", 0),
                original_cols=len(metadata.get("columns", [])),
                is_refresh=True,
            )
            ctx = append_audit_event(
                MEDIA_ROOT,
                file_id,
                action="dataset.resync",
                detail=f"Re-synced dataset cache & prep pipeline ({metadata.get('row_count', 0)} rows)",
                actor=gov["actor"],
                role=gov["role"],
            )
            self._send_json(
                HTTPStatus.OK,
                {"refreshed": True, "mode": "resync", "metadata": metadata, "workspace": ctx},
                sid,
                is_new,
            )
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, sid, is_new)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    if os.environ.get("DATA_STORYTELLER_CHECK_ONLY") == "1":
        print("Python server syntax and module check passed.", flush=True)
        return

    MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    server = ReusableThreadingHTTPServer((HOST, PORT), DataStorytellerHandler)

    def _shutdown_handler(_signum, _frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    try:
        signal.signal(signal.SIGTERM, _shutdown_handler)
    except (ValueError, OSError):
        pass

    print(f"Data Storyteller Python server listening on http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

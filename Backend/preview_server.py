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
from dashboard.ui import (
    CHART_TYPE_OPTIONS,
    get_ui_asset,
    render_dashboard_html,
    render_landing_html,
    render_story_reader_html,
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
            asset = get_ui_asset(rel)
            if not asset:
                self.send_error(HTTPStatus.NOT_FOUND, "Static asset not found")
                return
            data, mime = asset
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime)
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

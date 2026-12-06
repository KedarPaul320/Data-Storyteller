"""
Pure-Python standard-library persistence, data prep, ethics/integrity, governance,
impact telemetry, and connector utilities for Data Storyteller.

Provides:
- Safe server-side storage for reusable Story Decks (/media/stories/<story_id>.json)
  including reader analytics and reader feedback
- Safe server-side storage for dataset Context Workspaces (/media/workspaces/<file_id>.json)
  including: Data Glossary, Team Notes, Chart Annotations, Data Prep rules,
  Ethics & Source Notes, Governance Audit Logs & Lineage, and Impact Outcome Tracking
- Pure-Python Data Prep pipeline (deduplication, whitespace trimming, missing-value handling)
- Automatic Data Integrity & Bias/Ethics auditing on filtered slices
- Hardened public CSV / Google Sheets URL connector (scheme, IP/SSRF, redirect, and size checks)
- Built-in sample datasets so users can explore Data Storyteller immediately
"""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import math
import os
import re
import secrets
import socket
import statistics
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SAFE_STORY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SAFE_FILE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,80}$")
ALLOWED_COMMENT_TAGS = {"Insight", "Question", "Action Item", "Decision"}
ALLOWED_CHART_TYPES = {"bar", "line", "scatter", "area", "pie", "box", "histogram"}
ALLOWED_LENSES = {"executive", "analyst", "operations", "board"}
ALLOWED_DETAIL_LEVELS = {"brief", "standard", "deep"}
ALLOWED_MISSING_STRATEGIES = {"keep", "drop_rows", "fill_zero", "fill_median"}
ALLOWED_ROLES = {"viewer", "editor", "admin"}
ALLOWED_OUTCOME_STATUSES = {"Proposed", "In Progress", "Achieved", "Paused"}
ALLOWED_FEEDBACK_SENTIMENTS = {"helpful", "needs_context"}

SENSITIVE_COLUMN_HINTS = (
    "gender",
    "sex",
    "age",
    "race",
    "ethnicity",
    "income",
    "region",
    "country",
    "zip",
    "postal",
    "demographic",
    "segment",
)

MAX_REMOTE_CSV_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_SLIDES_PER_STORY = 24
MAX_COMMENTS_PER_WORKSPACE = 200
MAX_GLOSSARY_ENTRIES = 200
MAX_ANNOTATIONS_PER_WORKSPACE = 80
MAX_AUDIT_LOG_ENTRIES = 300
MAX_OUTCOMES_PER_WORKSPACE = 100
MAX_FEEDBACK_PER_STORY = 200


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_confined_json(base_dir: Path, safe_id: str, pattern: re.Pattern[str], label: str) -> Path:
    if not isinstance(safe_id, str) or not pattern.match(safe_id.strip()):
        raise ValueError(f"Invalid {label} identifier.")
    cleaned = safe_id.strip()
    base_dir.mkdir(parents=True, exist_ok=True)
    root_real = os.path.realpath(str(base_dir))
    target_real = os.path.realpath(os.path.join(root_real, f"{cleaned}.json"))
    if not target_real.startswith(root_real + os.sep):
        raise ValueError(f"Access outside {label} storage is not allowed.")
    return Path(target_real)


def _clean_text(value: object, max_len: int) -> str:
    if value is None:
        return ""
    return str(value).strip()[:max_len]


def _default_prep() -> dict:
    return {
        "deduplicate": False,
        "trim_whitespace": False,
        "missing_strategy": "keep",
        "updated_at": "",
    }


def _default_ethics_notes() -> dict:
    return {
        "source_citation": "",
        "collection_period": "",
        "limitations": "",
        "bias_notes": "",
        "updated_at": "",
    }


def _default_lineage() -> dict:
    return {
        "source_type": "upload",
        "source_url": "",
        "original_name": "",
        "ingested_at": "",
        "last_refreshed_at": "",
        "refresh_count": 0,
        "original_rows": 0,
        "original_cols": 0,
    }


def _default_story_analytics() -> dict:
    return {
        "views": 0,
        "embed_views": 0,
        "slide_views": {},
        "last_viewed_at": "",
    }


# ---------------------------------------------------------------------------
# Reusable Story Deck Persistence + Reader Analytics & Feedback
# ---------------------------------------------------------------------------

def sanitize_annotations_list(raw_list: object, limit: int = 20) -> list[dict]:
    if not isinstance(raw_list, list):
        return []
    cleaned: list[dict] = []
    for item in raw_list[:limit]:
        if not isinstance(item, dict):
            continue
        text = _clean_text(item.get("text"), 240)
        if not text:
            continue
        ann_id = _clean_text(item.get("id"), 40)
        if not ann_id or not re.match(r"^[A-Za-z0-9_-]{3,40}$", ann_id):
            ann_id = f"ann_{secrets.token_hex(4)}"
        chart_type = _clean_text(item.get("chart_type", "bar"), 20).lower()
        if chart_type not in ALLOWED_CHART_TYPES:
            chart_type = "bar"
        cleaned.append(
            {
                "id": ann_id,
                "chart_type": chart_type,
                "x_axis": _clean_text(item.get("x_axis"), 140),
                "y_axis": _clean_text(item.get("y_axis"), 140),
                "x_value": _clean_text(item.get("x_value"), 140),
                "y_value": _clean_text(item.get("y_value"), 60),
                "text": text,
                "author": _clean_text(item.get("author"), 60) or "Storyteller",
                "created_at": _clean_text(item.get("created_at"), 40) or _utc_now_iso(),
            }
        )
    return cleaned


def sanitize_story_slides(slides_raw: object) -> list[dict]:
    if not isinstance(slides_raw, list):
        raise ValueError("Story slides must be a list.")

    cleaned_slides: list[dict] = []
    for idx, item in enumerate(slides_raw[:MAX_SLIDES_PER_STORY]):
        if not isinstance(item, dict):
            continue
        chart_type = _clean_text(item.get("chart_type", "bar"), 20).lower()
        if chart_type not in ALLOWED_CHART_TYPES:
            chart_type = "bar"
        lens = _clean_text(item.get("lens", "executive"), 20).lower()
        if lens not in ALLOWED_LENSES:
            lens = "executive"
        detail_level = _clean_text(item.get("detail_level", "standard"), 20).lower()
        if detail_level not in ALLOWED_DETAIL_LEVELS:
            detail_level = "standard"

        raw_filters = item.get("filters")
        safe_filters: dict = {}
        if isinstance(raw_filters, dict):
            for col_key, cond in list(raw_filters.items())[:40]:
                col_name = _clean_text(col_key, 120)
                if not col_name:
                    continue
                if isinstance(cond, list):
                    safe_filters[col_name] = [_clean_text(v, 160) for v in cond[:100]]
                elif isinstance(cond, dict):
                    num_cond: dict[str, float] = {}
                    for bound_key in ("min", "max"):
                        val = cond.get(bound_key)
                        if isinstance(val, (int, float)) and not isinstance(val, bool):
                            num_cond[bound_key] = float(val)
                    if num_cond:
                        safe_filters[col_name] = num_cond

        slide_id = _clean_text(item.get("id"), 48)
        if not slide_id or not re.match(r"^[A-Za-z0-9_-]{3,48}$", slide_id):
            slide_id = f"slide_{idx + 1}_{secrets.token_hex(3)}"

        cleaned_slides.append(
            {
                "id": slide_id,
                "title": _clean_text(item.get("title"), 160) or f"Slide {idx + 1}",
                "chart_type": chart_type,
                "x_axis": _clean_text(item.get("x_axis"), 140),
                "y_axis": _clean_text(item.get("y_axis"), 140),
                "highlight_signal": bool(item.get("highlight_signal", True)),
                "lens": lens,
                "detail_level": detail_level,
                "filters": safe_filters,
                "annotations": sanitize_annotations_list(item.get("annotations"), limit=12),
                "headline": _clean_text(item.get("headline"), 260),
                "signal": _clean_text(item.get("signal"), 500),
                "tension": _clean_text(item.get("tension"), 500),
                "action": _clean_text(item.get("action"), 500),
                "note": _clean_text(item.get("note"), 800),
            }
        )

    return cleaned_slides


def save_story(
    media_root: Path,
    *,
    story_id: str | None,
    file_id: str,
    filename: str,
    original_name: str,
    title: str,
    subtitle: str,
    slides: list[dict],
) -> dict:
    stories_dir = media_root / "stories"
    if story_id and SAFE_STORY_ID_RE.match(story_id.strip()):
        resolved_id = story_id.strip()
    else:
        resolved_id = f"st_{secrets.token_urlsafe(9).replace('-', '_')}"[:24]

    target_path = _resolve_confined_json(stories_dir, resolved_id, SAFE_STORY_ID_RE, "story")
    now = _utc_now_iso()

    existing_created = now
    existing_analytics = _default_story_analytics()
    existing_feedback: list[dict] = []
    if target_path.exists():
        try:
            prev = json.loads(target_path.read_text(encoding="utf-8"))
            existing_created = prev.get("created_at", now)
            if isinstance(prev.get("analytics"), dict):
                existing_analytics = prev["analytics"]
            if isinstance(prev.get("feedback"), list):
                existing_feedback = prev["feedback"]
        except Exception:
            pass

    payload = {
        "story_id": resolved_id,
        "file_id": _clean_text(file_id, 80),
        "filename": _clean_text(filename, 140),
        "original_name": _clean_text(original_name, 160) or _clean_text(filename, 140),
        "title": _clean_text(title, 160) or "Untitled Data Story",
        "subtitle": _clean_text(subtitle, 320),
        "slides": sanitize_story_slides(slides),
        "analytics": existing_analytics,
        "feedback": existing_feedback,
        "created_at": existing_created,
        "updated_at": now,
    }
    target_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def load_story(media_root: Path, story_id: str) -> dict | None:
    stories_dir = media_root / "stories"
    try:
        target_path = _resolve_confined_json(stories_dir, story_id, SAFE_STORY_ID_RE, "story")
    except ValueError:
        return None
    if not target_path.exists():
        return None
    try:
        data = json.loads(target_path.read_text(encoding="utf-8"))
        if not isinstance(data.get("analytics"), dict):
            data["analytics"] = _default_story_analytics()
        if not isinstance(data.get("feedback"), list):
            data["feedback"] = []
        return data
    except Exception:
        return None


def record_story_telemetry(
    media_root: Path,
    story_id: str,
    *,
    event: str = "view",
    is_embed: bool = False,
    slide_index: int | None = None,
) -> dict | None:
    stories_dir = media_root / "stories"
    target_path = _resolve_confined_json(stories_dir, story_id, SAFE_STORY_ID_RE, "story")
    if not target_path.exists():
        return None
    data = json.loads(target_path.read_text(encoding="utf-8"))
    analytics = data.get("analytics")
    if not isinstance(analytics, dict):
        analytics = _default_story_analytics()
    slide_views = analytics.get("slide_views")
    if not isinstance(slide_views, dict):
        slide_views = {}

    if event == "view":
        analytics["views"] = int(analytics.get("views", 0)) + 1
        if is_embed:
            analytics["embed_views"] = int(analytics.get("embed_views", 0)) + 1
    if isinstance(slide_index, int) and 0 <= slide_index < MAX_SLIDES_PER_STORY:
        key = str(slide_index)
        slide_views[key] = int(slide_views.get(key, 0)) + 1

    analytics["slide_views"] = slide_views
    analytics["last_viewed_at"] = _utc_now_iso()
    data["analytics"] = analytics
    target_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return analytics


def add_story_feedback(
    media_root: Path,
    story_id: str,
    *,
    sentiment: str,
    comment: str = "",
    slide_index: int = 0,
    reader_name: str = "",
) -> dict:
    stories_dir = media_root / "stories"
    target_path = _resolve_confined_json(stories_dir, story_id, SAFE_STORY_ID_RE, "story")
    if not target_path.exists():
        raise ValueError("Story not found.")

    clean_sentiment = _clean_text(sentiment, 24).lower()
    if clean_sentiment not in ALLOWED_FEEDBACK_SENTIMENTS:
        raise ValueError("Feedback sentiment must be 'helpful' or 'needs_context'.")

    data = json.loads(target_path.read_text(encoding="utf-8"))
    feedback_list = data.get("feedback")
    if not isinstance(feedback_list, list):
        feedback_list = []

    entry = {
        "id": f"fb_{secrets.token_hex(5)}",
        "sentiment": clean_sentiment,
        "comment": _clean_text(comment, 600),
        "reader_name": _clean_text(reader_name, 60) or "Stakeholder",
        "slide_index": max(0, min(MAX_SLIDES_PER_STORY, int(slide_index) if isinstance(slide_index, int) else 0)),
        "created_at": _utc_now_iso(),
    }
    feedback_list.insert(0, entry)
    data["feedback"] = feedback_list[:MAX_FEEDBACK_PER_STORY]
    target_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return entry


def list_stories_for_file(media_root: Path, file_id: str) -> list[dict]:
    stories_dir = media_root / "stories"
    if not stories_dir.exists():
        return []
    cleaned_fid = _clean_text(file_id, 80)
    results: list[dict] = []
    for path in stories_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not cleaned_fid or data.get("file_id") == cleaned_fid:
                if not isinstance(data.get("analytics"), dict):
                    data["analytics"] = _default_story_analytics()
                if not isinstance(data.get("feedback"), list):
                    data["feedback"] = []
                results.append(data)
        except Exception:
            continue
    results.sort(key=lambda s: s.get("updated_at", ""), reverse=True)
    return results[:25]


# ---------------------------------------------------------------------------
# Workspace Context (Glossary, Notes, Annotations, Prep, Ethics, Governance, Impact)
# ---------------------------------------------------------------------------

def _write_workspace_context(media_root: Path, file_id: str, ctx: dict) -> dict:
    ws_dir = media_root / "workspaces"
    target_path = _resolve_confined_json(ws_dir, file_id, SAFE_FILE_ID_RE, "workspace")
    target_path.write_text(json.dumps(ctx, indent=2), encoding="utf-8")
    return ctx


def load_workspace_context(media_root: Path, file_id: str) -> dict:
    ws_dir = media_root / "workspaces"
    target_path = _resolve_confined_json(ws_dir, file_id, SAFE_FILE_ID_RE, "workspace")
    base = {
        "file_id": file_id,
        "glossary": {},
        "comments": [],
        "annotations": [],
        "prep": _default_prep(),
        "ethics_notes": _default_ethics_notes(),
        "lineage": _default_lineage(),
        "audit_log": [],
        "outcomes": [],
    }
    if not target_path.exists():
        return base
    try:
        data = json.loads(target_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return base
        prep = _default_prep()
        if isinstance(data.get("prep"), dict):
            prep.update(data["prep"])
        ethics_notes = _default_ethics_notes()
        if isinstance(data.get("ethics_notes"), dict):
            ethics_notes.update(data["ethics_notes"])
        lineage = _default_lineage()
        if isinstance(data.get("lineage"), dict):
            lineage.update(data["lineage"])

        return {
            "file_id": file_id,
            "glossary": data.get("glossary", {}) if isinstance(data.get("glossary"), dict) else {},
            "comments": data.get("comments", []) if isinstance(data.get("comments"), list) else [],
            "annotations": data.get("annotations", []) if isinstance(data.get("annotations"), list) else [],
            "prep": prep,
            "ethics_notes": ethics_notes,
            "lineage": lineage,
            "audit_log": data.get("audit_log", []) if isinstance(data.get("audit_log"), list) else [],
            "outcomes": data.get("outcomes", []) if isinstance(data.get("outcomes"), list) else [],
        }
    except Exception:
        return base


def append_audit_event(
    media_root: Path,
    file_id: str,
    *,
    action: str,
    detail: str,
    actor: str = "Workspace User",
    role: str = "admin",
) -> dict:
    ctx = load_workspace_context(media_root, file_id)
    entry = {
        "id": f"aud_{secrets.token_hex(5)}",
        "timestamp": _utc_now_iso(),
        "actor": _clean_text(actor, 60) or "Workspace User",
        "role": _clean_text(role, 20).lower() if _clean_text(role, 20).lower() in ALLOWED_ROLES else "editor",
        "action": _clean_text(action, 80),
        "detail": _clean_text(detail, 320),
    }
    ctx["audit_log"].insert(0, entry)
    ctx["audit_log"] = ctx["audit_log"][:MAX_AUDIT_LOG_ENTRIES]
    return _write_workspace_context(media_root, file_id, ctx)


def update_workspace_lineage(
    media_root: Path,
    file_id: str,
    *,
    source_type: str,
    original_name: str,
    source_url: str = "",
    original_rows: int = 0,
    original_cols: int = 0,
    is_refresh: bool = False,
) -> dict:
    ctx = load_workspace_context(media_root, file_id)
    now = _utc_now_iso()
    lin = ctx["lineage"]
    if not lin.get("ingested_at"):
        lin["ingested_at"] = now
    lin["source_type"] = _clean_text(source_type, 32) or "upload"
    lin["original_name"] = _clean_text(original_name, 160)
    if source_url:
        lin["source_url"] = _clean_text(source_url, 600)
    lin["original_rows"] = int(original_rows or 0)
    lin["original_cols"] = int(original_cols or 0)
    if is_refresh:
        lin["last_refreshed_at"] = now
        lin["refresh_count"] = int(lin.get("refresh_count", 0)) + 1
    ctx["lineage"] = lin
    return _write_workspace_context(media_root, file_id, ctx)


def save_workspace_prep(
    media_root: Path,
    file_id: str,
    *,
    deduplicate: bool,
    trim_whitespace: bool,
    missing_strategy: str,
) -> dict:
    strategy = _clean_text(missing_strategy, 24).lower()
    if strategy not in ALLOWED_MISSING_STRATEGIES:
        raise ValueError("Invalid missing-value strategy.")
    ctx = load_workspace_context(media_root, file_id)
    ctx["prep"] = {
        "deduplicate": bool(deduplicate),
        "trim_whitespace": bool(trim_whitespace),
        "missing_strategy": strategy,
        "updated_at": _utc_now_iso(),
    }
    return _write_workspace_context(media_root, file_id, ctx)


def save_workspace_ethics_notes(
    media_root: Path,
    file_id: str,
    *,
    source_citation: str,
    collection_period: str,
    limitations: str,
    bias_notes: str,
) -> dict:
    ctx = load_workspace_context(media_root, file_id)
    ctx["ethics_notes"] = {
        "source_citation": _clean_text(source_citation, 300),
        "collection_period": _clean_text(collection_period, 120),
        "limitations": _clean_text(limitations, 600),
        "bias_notes": _clean_text(bias_notes, 600),
        "updated_at": _utc_now_iso(),
    }
    return _write_workspace_context(media_root, file_id, ctx)


def save_workspace_annotation(
    media_root: Path,
    file_id: str,
    *,
    chart_type: str,
    x_axis: str,
    y_axis: str,
    x_value: str,
    y_value: str,
    text: str,
    author: str = "Storyteller",
) -> dict:
    clean_text = _clean_text(text, 240)
    if not clean_text:
        raise ValueError("Annotation text cannot be empty.")
    ct = _clean_text(chart_type, 20).lower()
    if ct not in ALLOWED_CHART_TYPES:
        ct = "bar"

    ctx = load_workspace_context(media_root, file_id)
    entry = {
        "id": f"ann_{secrets.token_hex(5)}",
        "chart_type": ct,
        "x_axis": _clean_text(x_axis, 140),
        "y_axis": _clean_text(y_axis, 140),
        "x_value": _clean_text(x_value, 140),
        "y_value": _clean_text(y_value, 60),
        "text": clean_text,
        "author": _clean_text(author, 60) or "Storyteller",
        "created_at": _utc_now_iso(),
    }
    ctx["annotations"].insert(0, entry)
    ctx["annotations"] = ctx["annotations"][:MAX_ANNOTATIONS_PER_WORKSPACE]
    return _write_workspace_context(media_root, file_id, ctx)


def delete_workspace_annotation(media_root: Path, file_id: str, annotation_id: str) -> dict:
    aid = _clean_text(annotation_id, 40)
    ctx = load_workspace_context(media_root, file_id)
    ctx["annotations"] = [a for a in ctx["annotations"] if a.get("id") != aid]
    return _write_workspace_context(media_root, file_id, ctx)


def save_workspace_outcome(
    media_root: Path,
    file_id: str,
    *,
    outcome_id: str | None = None,
    title: str,
    owner: str,
    metric: str,
    status: str,
    result: str,
) -> dict:
    clean_title = _clean_text(title, 180)
    if not clean_title:
        raise ValueError("Outcome title is required.")
    clean_status = _clean_text(status, 32)
    if clean_status not in ALLOWED_OUTCOME_STATUSES:
        clean_status = "Proposed"

    ctx = load_workspace_context(media_root, file_id)
    outcomes = ctx["outcomes"]
    now = _utc_now_iso()

    if outcome_id:
        for item in outcomes:
            if item.get("id") == outcome_id:
                item["title"] = clean_title
                item["owner"] = _clean_text(owner, 60) or "Team"
                item["metric"] = _clean_text(metric, 120)
                item["status"] = clean_status
                item["result"] = _clean_text(result, 240)
                item["updated_at"] = now
                return _write_workspace_context(media_root, file_id, ctx)

    entry = {
        "id": f"out_{secrets.token_hex(5)}",
        "title": clean_title,
        "owner": _clean_text(owner, 60) or "Team",
        "metric": _clean_text(metric, 120),
        "status": clean_status,
        "result": _clean_text(result, 240),
        "created_at": now,
        "updated_at": now,
    }
    outcomes.insert(0, entry)
    ctx["outcomes"] = outcomes[:MAX_OUTCOMES_PER_WORKSPACE]
    return _write_workspace_context(media_root, file_id, ctx)


def delete_workspace_outcome(media_root: Path, file_id: str, outcome_id: str) -> dict:
    oid = _clean_text(outcome_id, 40)
    ctx = load_workspace_context(media_root, file_id)
    ctx["outcomes"] = [o for o in ctx["outcomes"] if o.get("id") != oid]
    return _write_workspace_context(media_root, file_id, ctx)


def save_glossary_entry(
    media_root: Path,
    file_id: str,
    column: str,
    definition: str,
    formula: str = "",
) -> dict:
    col_clean = _clean_text(column, 120)
    if not col_clean:
        raise ValueError("Column name is required.")

    ctx = load_workspace_context(media_root, file_id)
    glossary = ctx["glossary"]
    def_clean = _clean_text(definition, 600)
    formula_clean = _clean_text(formula, 240)

    if not def_clean and not formula_clean:
        glossary.pop(col_clean, None)
    else:
        if col_clean not in glossary and len(glossary) >= MAX_GLOSSARY_ENTRIES:
            raise ValueError("Glossary entry limit reached for this dataset.")
        glossary[col_clean] = {
            "definition": def_clean,
            "formula": formula_clean,
            "updated_at": _utc_now_iso(),
        }

    return _write_workspace_context(media_root, file_id, ctx)


def add_workspace_comment(
    media_root: Path,
    file_id: str,
    *,
    author: str,
    tag: str,
    text: str,
    context_label: str = "",
) -> dict:
    clean_text = _clean_text(text, 1000)
    if not clean_text:
        raise ValueError("Note text cannot be empty.")

    clean_author = _clean_text(author, 60) or "Team Member"
    clean_tag = _clean_text(tag, 32)
    if clean_tag not in ALLOWED_COMMENT_TAGS:
        clean_tag = "Insight"
    clean_context = _clean_text(context_label, 120)

    ctx = load_workspace_context(media_root, file_id)
    comments = ctx["comments"]
    entry = {
        "id": f"c_{secrets.token_hex(6)}",
        "author": clean_author,
        "tag": clean_tag,
        "text": clean_text,
        "context_label": clean_context,
        "created_at": _utc_now_iso(),
    }
    comments.insert(0, entry)
    ctx["comments"] = comments[:MAX_COMMENTS_PER_WORKSPACE]
    return _write_workspace_context(media_root, file_id, ctx)


def delete_workspace_comment(media_root: Path, file_id: str, comment_id: str) -> dict:
    cid = _clean_text(comment_id, 40)
    ctx = load_workspace_context(media_root, file_id)
    ctx["comments"] = [c for c in ctx["comments"] if c.get("id") != cid]
    return _write_workspace_context(media_root, file_id, ctx)


# ---------------------------------------------------------------------------
# Data Prep Pipeline & Ethics / Integrity Auditing (Pure Python)
# ---------------------------------------------------------------------------

def _is_empty_cell(val: object) -> bool:
    if val is None or val == "":
        return True
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return True
    return str(val).strip().lower() in {"", "nan", "none", "null", "na", "n/a"}


def _to_float_or_none(val: object) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    text = str(val).strip()
    if not text:
        return None
    try:
        f = float(text)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except ValueError:
        return None


def apply_data_prep(
    records: list[dict[str, object]],
    columns: list[str],
    numeric_cols: set[str],
    prep_config: dict | None,
) -> tuple[list[dict[str, object]], dict]:
    """Apply non-destructive server-side data preparation transforms and return impact stats."""
    cfg = prep_config or _default_prep()
    deduplicate = bool(cfg.get("deduplicate", False))
    trim_whitespace = bool(cfg.get("trim_whitespace", False))
    strategy = str(cfg.get("missing_strategy", "keep")).lower()
    if strategy not in ALLOWED_MISSING_STRATEGIES:
        strategy = "keep"

    if not deduplicate and not trim_whitespace and strategy == "keep":
        return records, {
            "active": False,
            "original_rows": len(records),
            "prepared_rows": len(records),
            "duplicates_removed": 0,
            "rows_dropped_missing": 0,
            "cells_imputed": 0,
            "cells_trimmed": 0,
        }

    medians: dict[str, float] = {}
    if strategy == "fill_median":
        for col in numeric_cols:
            vals = [_to_float_or_none(r.get(col)) for r in records]
            nums = [v for v in vals if v is not None]
            medians[col] = float(statistics.median(nums)) if nums else 0.0

    seen_rows: set[tuple] = set()
    prepared: list[dict[str, object]] = []
    duplicates_removed = 0
    rows_dropped_missing = 0
    cells_imputed = 0
    cells_trimmed = 0

    for row in records:
        new_row: dict[str, object] = {}
        has_missing = False
        for col in columns:
            val = row.get(col, "")
            if trim_whitespace and isinstance(val, str):
                trimmed = " ".join(val.split())
                if trimmed != val:
                    cells_trimmed += 1
                val = trimmed

            if _is_empty_cell(val):
                has_missing = True
                if strategy == "fill_zero":
                    val = 0 if col in numeric_cols else "Unknown"
                    cells_imputed += 1
                elif strategy == "fill_median":
                    if col in numeric_cols:
                        med_v = medians.get(col, 0.0)
                        val = int(med_v) if float(med_v).is_integer() else round(med_v, 4)
                    else:
                        val = "Unknown"
                    cells_imputed += 1
            new_row[col] = val

        if strategy == "drop_rows" and has_missing:
            rows_dropped_missing += 1
            continue

        if deduplicate:
            key = tuple(str(new_row.get(c, "")) for c in columns)
            if key in seen_rows:
                duplicates_removed += 1
                continue
            seen_rows.add(key)

        prepared.append(new_row)

    return prepared, {
        "active": True,
        "original_rows": len(records),
        "prepared_rows": len(prepared),
        "duplicates_removed": duplicates_removed,
        "rows_dropped_missing": rows_dropped_missing,
        "cells_imputed": cells_imputed,
        "cells_trimmed": cells_trimmed,
    }


def compute_ethics_and_integrity_report(
    all_records: list[dict[str, object]],
    filtered_records: list[dict[str, object]],
    columns: list[str],
    numeric_cols: list[str],
    categorical_cols: list[str],
) -> dict:
    """Run automated integrity checks and representation/bias warnings on the active slice."""
    total_rows = len(all_records)
    slice_rows = len(filtered_records)
    total_cells = max(1, slice_rows * max(1, len(columns)))

    missing_cells = 0
    cols_with_missing: list[dict] = []
    for col in columns:
        col_missing = sum(1 for row in filtered_records if _is_empty_cell(row.get(col)))
        missing_cells += col_missing
        if col_missing > 0:
            pct = (col_missing / max(1, slice_rows)) * 100.0
            cols_with_missing.append({"column": col, "missing": col_missing, "pct": round(pct, 1)})
    cols_with_missing.sort(key=lambda x: x["missing"], reverse=True)

    completeness_pct = round(((total_cells - missing_cells) / total_cells) * 100.0, 1) if slice_rows > 0 else 0.0

    # Duplicate check (sampled up to 10,000 rows for speed)
    sample_for_dup = filtered_records[:10000]
    seen: set[tuple] = set()
    duplicate_rows = 0
    for row in sample_for_dup:
        sig = tuple(str(row.get(c, "")) for c in columns)
        if sig in seen:
            duplicate_rows += 1
        else:
            seen.add(sig)

    warnings: list[dict] = []

    if slice_rows == 0:
        warnings.append(
            {
                "severity": "high",
                "category": "Sample Size",
                "title": "Empty filtered slice",
                "detail": "Zero rows match the current filters. Avoid drawing conclusions until filters are widened.",
            }
        )
    elif slice_rows < 30:
        warnings.append(
            {
                "severity": "medium",
                "category": "Sample Size",
                "title": f"Small sample size ({slice_rows} rows)",
                "detail": "Fewer than 30 records are included in this view. Percentages and averages may fluctuate sharply.",
            }
        )

    if total_rows > 0 and 0 < slice_rows < total_rows:
        coverage = (slice_rows / total_rows) * 100.0
        if coverage < 25.0:
            warnings.append(
                {
                    "severity": "medium",
                    "category": "Selection Bias",
                    "title": f"Narrow filtered subset ({coverage:.1f}% of dataset)",
                    "detail": f"Active filters exclude {total_rows - slice_rows:,} of {total_rows:,} rows. Disclose filter scope when presenting.",
                }
            )

    if duplicate_rows > 0:
        warnings.append(
            {
                "severity": "medium",
                "category": "Integrity",
                "title": f"{duplicate_rows:,} exact duplicate row{'s' if duplicate_rows != 1 else ''} detected",
                "detail": "Duplicate rows can double-count totals and skew averages. Enable Deduplicate in Data Prep to clean them.",
            }
        )

    if cols_with_missing and cols_with_missing[0]["pct"] >= 10.0:
        top_m = cols_with_missing[0]
        warnings.append(
            {
                "severity": "high" if top_m["pct"] >= 25.0 else "medium",
                "category": "Completeness",
                "title": f"Missing data in '{top_m['column']}' ({top_m['pct']}%)",
                "detail": f"{top_m['missing']:,} blank entries in '{top_m['column']}' may introduce non-response bias if ignored.",
            }
        )

    # Representation / concentration bias check on categorical columns
    for col in categorical_cols[:8]:
        vals = [str(r.get(col)) for r in filtered_records if not _is_empty_cell(r.get(col))]
        if len(vals) < 10:
            continue
        counts = Counter(vals)
        if len(counts) < 2:
            continue
        top_val, top_cnt = counts.most_common(1)[0]
        share = (top_cnt / len(vals)) * 100.0
        is_sensitive = any(hint in col.lower() for hint in SENSITIVE_COLUMN_HINTS)
        if share >= 75.0 or (is_sensitive and share >= 60.0):
            warnings.append(
                {
                    "severity": "medium" if share < 85.0 else "high",
                    "category": "Representation Bias",
                    "title": f"Heavy skew in '{col}' ({top_val}: {share:.1f}%)",
                    "detail": (
                        f"'{top_val}' makes up {share:.1f}% of non-empty records in '{col}'. "
                        "Headline averages will heavily reflect this dominant group rather than minority segments."
                    ),
                }
            )
            if len(warnings) >= 6:
                break

    # Category frequency snapshots for AI context
    category_snapshots: dict[str, list[tuple[str, int]]] = {}
    for col in categorical_cols[:6]:
        vals = [str(r.get(col)) for r in filtered_records if not _is_empty_cell(r.get(col))]
        if vals:
            category_snapshots[col] = Counter(vals).most_common(6)

    return {
        "total_rows": total_rows,
        "filtered_rows": slice_rows,
        "completeness_pct": completeness_pct,
        "missing_cells": missing_cells,
        "duplicate_rows": duplicate_rows,
        "columns_with_missing": cols_with_missing[:8],
        "warnings": warnings,
        "category_snapshots": category_snapshots,
        "numeric_col_count": len(numeric_cols),
        "categorical_col_count": len(categorical_cols),
    }


def compute_impact_summary(media_root: Path, file_id: str) -> dict:
    """Aggregate real reader analytics, feedback sentiment, and tracked outcomes for a dataset."""
    stories = list_stories_for_file(media_root, file_id)
    ctx = load_workspace_context(media_root, file_id)

    total_views = 0
    total_embeds = 0
    helpful_count = 0
    needs_context_count = 0
    recent_feedback: list[dict] = []
    story_stats: list[dict] = []

    for st in stories:
        an = st.get("analytics") or {}
        views = int(an.get("views", 0))
        embeds = int(an.get("embed_views", 0))
        total_views += views
        total_embeds += embeds
        fb_list = st.get("feedback") or []
        st_helpful = sum(1 for f in fb_list if f.get("sentiment") == "helpful")
        st_needs = sum(1 for f in fb_list if f.get("sentiment") == "needs_context")
        helpful_count += st_helpful
        needs_context_count += st_needs

        story_stats.append(
            {
                "story_id": st.get("story_id"),
                "title": st.get("title"),
                "slides_count": len(st.get("slides") or []),
                "views": views,
                "embed_views": embeds,
                "helpful": st_helpful,
                "needs_context": st_needs,
                "last_viewed_at": an.get("last_viewed_at", ""),
            }
        )
        for f in fb_list[:10]:
            recent_feedback.append(
                {
                    "story_id": st.get("story_id"),
                    "story_title": st.get("title"),
                    "sentiment": f.get("sentiment"),
                    "comment": f.get("comment", ""),
                    "reader_name": f.get("reader_name", "Stakeholder"),
                    "created_at": f.get("created_at", ""),
                }
            )

    recent_feedback.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total_fb = helpful_count + needs_context_count
    helpful_pct = round((helpful_count / total_fb) * 100.0, 1) if total_fb > 0 else None

    return {
        "published_stories": len(stories),
        "total_views": total_views,
        "total_embed_views": total_embeds,
        "total_feedback": total_fb,
        "helpful_count": helpful_count,
        "needs_context_count": needs_context_count,
        "helpful_pct": helpful_pct,
        "story_stats": story_stats,
        "recent_feedback": recent_feedback[:25],
        "outcomes": ctx.get("outcomes", []),
    }


# ---------------------------------------------------------------------------
# Hardened Public CSV / Google Sheets URL Connector
# ---------------------------------------------------------------------------

def _normalize_public_csv_url(raw_url: str) -> str:
    """Convert standard Google Sheets share URLs into CSV export URLs when applicable."""
    cleaned = raw_url.strip()
    parsed = urllib.parse.urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if host == "docs.google.com" and "/spreadsheets/d/" in parsed.path:
        match = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", parsed.path)
        if match and "/export" not in parsed.path:
            sheet_id = match.group(1)
            gid_match = re.search(r"gid=(\d+)", parsed.fragment or parsed.query or "")
            gid_param = f"&gid={gid_match.group(1)}" if gid_match else ""
            return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv{gid_param}"
    return cleaned


def _validate_public_http_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// URLs are supported.")
    if not parsed.hostname:
        raise ValueError("Please enter a complete URL with a valid hostname.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not allowed.")

    host = parsed.hostname.lower().rstrip(".")
    if host in ("localhost", "ip6-localhost", "metadata.google.internal"):
        raise ValueError("Local or internal hostnames are not allowed.")

    try:
        addr_infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve host '{host}'.") from exc

    if not addr_infos:
        raise ValueError(f"Host '{host}' did not resolve to any address.")

    for info in addr_infos:
        ip_str = info[4][0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError("Private, loopback, or link-local network addresses are blocked.")

    return parsed


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_public_http_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def fetch_public_csv_url(raw_url: str) -> tuple[str, bytes]:
    """Fetch a public CSV URL with strict network validation and size caps."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError("Please provide a public CSV or Google Sheets URL.")

    normalized = _normalize_public_csv_url(raw_url)
    parsed = _validate_public_http_url(normalized)

    opener = urllib.request.build_opener(_SafeRedirectHandler())
    request = urllib.request.Request(
        normalized,
        headers={
            "User-Agent": "DataStoryteller-CSVConnector/1.0",
            "Accept": "text/csv, text/plain, */*;q=0.5",
        },
    )

    try:
        with opener.open(request, timeout=10) as response:
            final_url = response.geturl()
            _validate_public_http_url(final_url)

            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_REMOTE_CSV_BYTES:
                    raise ValueError("Remote CSV exceeds the 15 MB download limit.")
                chunks.append(chunk)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Remote server returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        raise ValueError(f"Unable to reach remote URL: {exc.reason}.") from exc

    raw_bytes = b"".join(chunks)
    if not raw_bytes.strip():
        raise ValueError("The remote URL returned an empty file.")

    head_sample = raw_bytes[:512].lstrip().lower()
    if head_sample.startswith(b"<!doctype html") or head_sample.startswith(b"<html"):
        raise ValueError(
            "The URL returned an HTML webpage instead of CSV data. Make sure the file or Google Sheet is shared publicly."
        )

    base_name = os.path.basename(parsed.path.rstrip("/")) or "remote_dataset"
    base_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name).strip("._") or "remote_dataset"
    if not base_name.lower().endswith(".csv"):
        base_name = f"{base_name}.csv"

    return base_name, raw_bytes


# ---------------------------------------------------------------------------
# Built-in Sample Datasets (Instant Zero-Friction Exploration)
# ---------------------------------------------------------------------------

SAMPLE_CATALOG = [
    {
        "id": "saas_growth",
        "title": "SaaS Revenue & Retention",
        "subtitle": "60 quarterly segment records · ARR, Net Retention, Churn & Deal Size",
        "filename": "saas_revenue_retention.csv",
        "rows_label": "60 rows · 8 cols",
    },
    {
        "id": "ecommerce_ops",
        "title": "E-Commerce Regional Ops",
        "subtitle": "48 fulfillment & margin records · Revenue, Orders, Margin % & Delivery Days",
        "filename": "ecommerce_regional_ops.csv",
        "rows_label": "48 rows · 8 cols",
    },
    {
        "id": "marketing_funnel",
        "title": "Marketing Funnel & ROI",
        "subtitle": "36 channel campaign records · Spend, Leads, Conversions, Revenue & CAC",
        "filename": "marketing_funnel_roi.csv",
        "rows_label": "36 rows · 8 cols",
    },
]


def _generate_saas_growth_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Quarter",
            "Region",
            "Segment",
            "ARR_USD",
            "New_Pipeline_USD",
            "Net_Retention_Pct",
            "Churn_Pct",
            "Active_Accounts",
        ]
    )
    quarters = ["2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4", "2025-Q1"]
    regions = [
        ("North America", 1.38, 1.04),
        ("Europe", 1.02, 0.99),
        ("Asia Pacific", 0.84, 1.07),
        ("Latin America", 0.52, 0.94),
    ]
    segments = [
        ("Enterprise", 420000, 118.5, 2.8, 34),
        ("Mid-Market", 215000, 108.2, 5.1, 112),
        ("SMB", 98000, 96.4, 9.6, 410),
    ]
    for q_idx, quarter in enumerate(quarters):
        growth = 1.0 + q_idx * 0.085
        for r_idx, (region, r_mult, ret_mod) in enumerate(regions):
            for s_idx, (segment, base_arr, base_nrr, base_churn, base_accts) in enumerate(segments):
                seasonal = 1.12 if quarter.endswith("Q4") else (0.97 if quarter.endswith("Q1") else 1.02)
                spike = 1.42 if (quarter == "2024-Q4" and region == "North America" and segment == "Enterprise") else 1.0
                arr = round(base_arr * r_mult * growth * seasonal * spike)
                pipeline = round(arr * (0.44 + 0.05 * ((q_idx + r_idx) % 3)))
                nrr = round(base_nrr * ret_mod + (q_idx * 0.6) - (s_idx * 0.3), 1)
                churn = round(max(1.2, base_churn - q_idx * 0.18 + (0.9 if region == "Latin America" else 0.0)), 1)
                accts = round(base_accts * r_mult * (1.0 + q_idx * 0.06))
                writer.writerow([quarter, region, segment, arr, pipeline, nrr, churn, accts])
    return buf.getvalue().encode("utf-8")


def _generate_ecommerce_ops_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Month",
            "Region",
            "Category",
            "Revenue_USD",
            "Orders",
            "Gross_Margin_Pct",
            "Avg_Delivery_Days",
            "Return_Rate_Pct",
        ]
    )
    months = ["2025-01", "2025-02", "2025-03", "2025-04"]
    regions = [("West", 1.24, 2.4), ("Northeast", 1.16, 2.7), ("Midwest", 0.88, 3.1), ("South", 0.96, 3.4)]
    categories = [
        ("Electronics", 185000, 920, 26.5, 6.2),
        ("Home & Living", 132000, 1280, 41.2, 3.4),
        ("Apparel", 118000, 1740, 48.0, 9.8),
    ]
    for m_idx, month in enumerate(months):
        trend = 1.0 + m_idx * 0.06
        for r_idx, (region, r_mult, base_days) in enumerate(regions):
            for c_idx, (cat, base_rev, base_orders, base_margin, base_ret) in enumerate(categories):
                promo = 1.28 if (month == "2025-03" and cat == "Electronics" and region == "West") else 1.0
                rev = round(base_rev * r_mult * trend * promo)
                orders = round(base_orders * r_mult * trend * (1.15 if promo > 1 else 1.0))
                margin = round(base_margin - (1.8 if promo > 1 else 0.0) + (m_idx * 0.4), 1)
                days = round(base_days + (0.6 if cat == "Home & Living" else 0.0) - (m_idx * 0.1), 1)
                ret = round(base_ret + (0.8 if region == "South" and cat == "Apparel" else 0.0), 1)
                writer.writerow([month, region, cat, rev, orders, margin, days, ret])
    return buf.getvalue().encode("utf-8")


def _generate_marketing_funnel_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Month",
            "Channel",
            "Region",
            "Ad_Spend_USD",
            "Qualified_Leads",
            "Conversions",
            "Attributed_Revenue_USD",
            "CAC_USD",
        ]
    )
    months = ["2025-01", "2025-02", "2025-03"]
    channels = [
        ("Organic Search", 18000, 520, 0.14, 1850),
        ("Paid Search", 46000, 610, 0.11, 1720),
        ("Partner Referrals", 14000, 240, 0.24, 2400),
        ("Paid Social", 38000, 490, 0.06, 1340),
    ]
    regions = [("North America", 1.25), ("Europe", 0.98), ("Asia Pacific", 0.82)]
    for m_idx, month in enumerate(months):
        lift = 1.0 + m_idx * 0.07
        for ch_name, base_spend, base_leads, conv_rate, acv in channels:
            for reg_name, reg_mult in regions:
                spend = round(base_spend * reg_mult * (1.0 + m_idx * 0.04))
                leads = round(base_leads * reg_mult * lift)
                conversions = max(1, round(leads * conv_rate))
                revenue = round(conversions * acv * (1.18 if ch_name == "Partner Referrals" and m_idx == 2 else 1.0))
                cac = round(spend / conversions, 2)
                writer.writerow([month, ch_name, reg_name, spend, leads, conversions, revenue, cac])
    return buf.getvalue().encode("utf-8")


def materialize_sample_dataset(sample_id: str, media_root: Path) -> tuple[str, str, str]:
    """Ensure sample dataset exists inside media_root and return (file_id, saved_filename, original_name)."""
    media_root.mkdir(parents=True, exist_ok=True)
    if sample_id == "saas_growth":
        file_id = "sample_saas_growth"
        saved_name = f"{file_id}.csv"
        target = media_root / saved_name
        if not target.exists():
            target.write_bytes(_generate_saas_growth_csv())
        return file_id, saved_name, "SaaS_Revenue_and_Retention.csv"

    if sample_id == "ecommerce_ops":
        file_id = "sample_ecommerce_ops"
        saved_name = f"{file_id}.csv"
        target = media_root / saved_name
        if not target.exists():
            target.write_bytes(_generate_ecommerce_ops_csv())
        return file_id, saved_name, "Ecommerce_Regional_Ops.csv"

    if sample_id == "marketing_funnel":
        file_id = "sample_marketing_funnel"
        saved_name = f"{file_id}.csv"
        target = media_root / saved_name
        if not target.exists():
            target.write_bytes(_generate_marketing_funnel_csv())
        return file_id, saved_name, "Marketing_Funnel_and_ROI.csv"

    raise ValueError("Unknown sample dataset identifier.")

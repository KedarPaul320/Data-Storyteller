"""
Pure-Python UI package for Data Storyteller.

Centralizes all page templates, stylesheet tokens, SVG marks, and browser
controllers inside Python modules so the entire repository stays 100% Python
while serving the full custom interactive UI from both preview_server.py and Django.
"""

from __future__ import annotations

from urllib.parse import unquote

from .assets import FAVICON_SVG
from .client_dashboard import DASHBOARD_CLIENT_SCRIPT
from .client_story_reader import STORY_READER_CLIENT_SCRIPT
from .client_upload import UPLOAD_CLIENT_SCRIPT
from .pages import (
    CHART_TYPE_OPTIONS,
    render_dashboard_html,
    render_landing_html,
    render_story_reader_html,
)
from .styles import STYLESHEET

_UI_ASSET_REGISTRY: dict[str, tuple[bytes, str]] = {
    "dashboard/favicon.svg": (FAVICON_SVG.encode("utf-8"), "image/svg+xml"),
    "dashboard/styles.css": (STYLESHEET.encode("utf-8"), "text/css; charset=utf-8"),
    "dashboard/upload.js": (UPLOAD_CLIENT_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "dashboard/dashboard.js": (DASHBOARD_CLIENT_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
    "dashboard/story_reader.js": (STORY_READER_CLIENT_SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8"),
}


def get_ui_asset(rel_path: str) -> tuple[bytes, str] | None:
    """Resolve a static UI asset path from the pure-Python asset registry."""
    cleaned = unquote(rel_path).lstrip("/")
    if not cleaned or ".." in cleaned.split("/"):
        return None
    if cleaned in _UI_ASSET_REGISTRY:
        return _UI_ASSET_REGISTRY[cleaned]
    prefixed = f"dashboard/{cleaned}"
    return _UI_ASSET_REGISTRY.get(prefixed)


__all__ = [
    "CHART_TYPE_OPTIONS",
    "get_ui_asset",
    "render_dashboard_html",
    "render_landing_html",
    "render_story_reader_html",
]

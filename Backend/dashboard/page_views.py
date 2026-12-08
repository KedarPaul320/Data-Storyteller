import os
from pathlib import Path

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST

from .pandas_utils import extract_dataframe_metadata
from .story_store import load_story, load_workspace_context
from .ui import (
    CHART_TYPE_OPTIONS,
    get_ui_asset,
    render_dashboard_html,
    render_landing_html,
    render_story_reader_html,
)
from .views import resolve_safe_media_path


@require_GET
def health_check_view(_request):
    """Lightweight health check endpoint."""
    return JsonResponse({"status": "ok"})


@require_GET
def ui_asset_view(_request, asset_path: str):
    """Serve UI stylesheets, SVG marks, and controllers directly from Python modules."""
    asset = get_ui_asset(asset_path)
    if not asset:
        raise Http404("UI asset not found.")
    data, mime = asset
    response = HttpResponse(data, content_type=mime)
    response["Cache-Control"] = "no-cache"
    return response


@require_GET
def favicon_view(_request):
    """Redirect /favicon.ico to the Python-served SVG brand mark."""
    return redirect("/static/dashboard/favicon.svg")


def _get_valid_session(request) -> dict | None:
    """Return active dataset session if its uploaded file still exists inside MEDIA_ROOT."""
    file_session = request.session.get("file_session")
    if isinstance(file_session, dict) and file_session.get("filename"):
        try:
            full_path = resolve_safe_media_path(file_session["filename"])
            if os.path.exists(full_path):
                return file_session
        except ValueError:
            pass
        request.session.pop("file_session", None)

    query_filename = request.GET.get("file")
    if query_filename:
        try:
            full_path = resolve_safe_media_path(query_filename)
            if os.path.exists(full_path):
                metadata = extract_dataframe_metadata(full_path, query_filename)
                hydrated = {
                    "file_id": os.path.splitext(query_filename)[0],
                    "filename": query_filename,
                    "original_name": query_filename,
                    "metadata": metadata,
                }
                request.session["file_session"] = hydrated
                return hydrated
        except Exception:
            return None

    return None


@require_GET
def landing_view(request):
    """Render the dataset upload landing page from Python."""
    active_session = _get_valid_session(request)
    html_body = render_landing_html(get_token(request), active_session)
    return HttpResponse(html_body, content_type="text/html; charset=utf-8")


@require_GET
def dashboard_view(request):
    """Render the interactive Data Storyteller analysis dashboard from Python."""
    file_session = _get_valid_session(request)
    if not file_session:
        return redirect("landing")

    html_body = render_dashboard_html(get_token(request), file_session)
    return HttpResponse(html_body, content_type="text/html; charset=utf-8")


def _render_published_story(request, story_id: str, is_embed: bool):
    story = load_story(Path(settings.MEDIA_ROOT), story_id)
    if not story:
        raise Http404("Story not found.")

    glossary = {}
    ethics_notes = {}
    lineage = {}
    if story.get("file_id"):
        try:
            ctx = load_workspace_context(Path(settings.MEDIA_ROOT), story["file_id"])
            glossary = ctx.get("glossary", {})
            ethics_notes = ctx.get("ethics_notes", {})
            lineage = ctx.get("lineage", {})
        except ValueError:
            glossary = {}

    html_body = render_story_reader_html(
        get_token(request),
        story,
        glossary,
        is_embed=is_embed,
        ethics_notes=ethics_notes,
        lineage=lineage,
    )
    return HttpResponse(html_body, content_type="text/html; charset=utf-8")


@require_GET
def story_reader_view(request, story_id: str):
    """Render a shareable read-only Story Deck microsite."""
    return _render_published_story(request, story_id, is_embed=False)


@require_GET
def story_embed_view(request, story_id: str):
    """Render a responsive frameless embed view for external sites and docs."""
    return _render_published_story(request, story_id, is_embed=True)


@require_POST
def clear_session_view(request):
    """Clear the active dataset session and return to the upload page."""
    request.session.pop("file_session", None)
    return redirect("landing")

import os

from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from .pandas_utils import extract_dataframe_metadata
from .views import resolve_safe_media_path

CHART_TYPE_OPTIONS = [
    {"value": "bar", "label": "Bar", "description": "Compare grouped values"},
    {"value": "line", "label": "Line", "description": "Track change across groups"},
    {"value": "scatter", "label": "Scatter", "description": "Inspect pairwise relationships"},
    {"value": "area", "label": "Area", "description": "Show cumulative magnitude"},
    {"value": "pie", "label": "Pie", "description": "Visualize share by category"},
    {"value": "box", "label": "Box", "description": "Show distribution and outliers"},
    {"value": "histogram", "label": "Histogram", "description": "Show frequency distribution"},
]


@require_GET
def health_check_view(_request):
    """Lightweight health check endpoint."""
    return JsonResponse({"status": "ok"})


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


def _build_default_chart_config(metadata: dict) -> dict:
    columns = metadata.get("columns", [])
    categorical_cols = list(metadata.get("categorical", {}).keys())
    numerical_cols = list(metadata.get("numerical", {}).keys())

    if categorical_cols and numerical_cols:
        x_axis = categorical_cols[0]
        y_axis = numerical_cols[0]
    else:
        x_axis = columns[0] if columns else ""
        y_axis = columns[1] if len(columns) > 1 else x_axis

    return {
        "chart_type": "bar",
        "x_axis": x_axis,
        "y_axis": y_axis,
    }


def _compute_slider_step(min_val: float, max_val: float) -> float:
    span = max_val - min_val
    if span <= 0:
        return 1.0
    raw_step = span / 200.0
    if raw_step >= 1:
        return round(raw_step, 2)
    return max(raw_step, 0.000001)


@require_GET
def landing_view(request):
    """Render the dataset upload landing page."""
    from .story_store import SAMPLE_CATALOG

    active_session = _get_valid_session(request)
    return render(
        request,
        "dashboard/landing.html",
        {
            "active_session": active_session,
            "sample_datasets": SAMPLE_CATALOG,
        },
    )


@require_GET
def dashboard_view(request):
    """Render the interactive Data Storyteller analysis dashboard."""
    file_session = _get_valid_session(request)
    if not file_session:
        return redirect("landing")

    metadata = file_session.get("metadata", {})
    columns = metadata.get("columns", [])
    numerical_meta = metadata.get("numerical", {})
    categorical_meta = metadata.get("categorical", {})

    numerical_filters = []
    for col, bounds in numerical_meta.items():
        min_val = float(bounds.get("min", 0.0))
        max_val = float(bounds.get("max", 0.0))
        numerical_filters.append(
            {
                "column": col,
                "min": min_val,
                "max": max_val,
                "step": _compute_slider_step(min_val, max_val),
                "disabled": min_val >= max_val,
            }
        )

    max_sidebar_options = 50
    categorical_filters = []
    for col, values in categorical_meta.items():
        total_uniques = len(values)
        capped_values = [str(v) for v in values[:max_sidebar_options]]
        categorical_filters.append(
            {
                "column": col,
                "values": capped_values,
                "initial_values": capped_values[:10],
                "extra_values": capped_values[10:],
                "has_more": len(capped_values) > 10,
                "extra_count": max(0, len(capped_values) - 10),
                "total_uniques": total_uniques,
                "is_capped": total_uniques > max_sidebar_options,
            }
        )

    default_chart = _build_default_chart_config(metadata)
    default_chart_description = next(
        (
            opt["description"]
            for opt in CHART_TYPE_OPTIONS
            if opt["value"] == default_chart["chart_type"]
        ),
        "",
    )

    client_config = {
        "file_id": file_session["file_id"],
        "filename": file_session["filename"],
        "original_name": file_session.get("original_name", file_session["filename"]),
        "metadata": {
            "row_count": metadata.get("row_count", 0),
            "columns": columns,
            "numerical": numerical_meta,
            "categorical_columns": list(categorical_meta.keys()),
        },
        "default_chart": default_chart,
        "chart_descriptions": {
            opt["value"]: opt["description"] for opt in CHART_TYPE_OPTIONS
        },
        "chart_labels": {opt["value"]: opt["label"] for opt in CHART_TYPE_OPTIONS},
    }

    return render(
        request,
        "dashboard/dashboard.html",
        {
            "file_session": file_session,
            "original_name": file_session.get("original_name", file_session["filename"]),
            "columns": columns,
            "row_count": metadata.get("row_count", 0),
            "column_count": len(columns),
            "numerical_filters": numerical_filters,
            "categorical_filters": categorical_filters,
            "chart_type_options": CHART_TYPE_OPTIONS,
            "default_chart": default_chart,
            "default_chart_description": default_chart_description,
            "client_config": client_config,
        },
    )


def _render_published_story(request, story_id: str, is_embed: bool):
    from pathlib import Path

    from django.conf import settings
    from django.http import Http404

    from .story_store import load_story, load_workspace_context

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

    return render(
        request,
        "dashboard/story_reader.html",
        {
            "story": story,
            "is_embed": is_embed,
            "glossary_items": list(glossary.items()),
            "ethics_notes": ethics_notes,
            "lineage": lineage,
            "story_payload": {
                "story": story,
                "glossary": glossary,
                "ethics_notes": ethics_notes,
                "lineage": lineage,
                "is_embed": is_embed,
            },
        },
    )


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

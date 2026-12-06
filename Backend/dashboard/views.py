import hmac
import math
import os
import re
import uuid
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .ai_service import (
    GeminiServiceError,
    build_dataset_context_brief,
    call_gemini_text,
)
from .chart_generator import generate_chart
from .pandas_utils import (
    apply_dynamic_filters,
    compute_numeric_summary,
    extract_dataframe_metadata,
    load_dataframe_cached,
)
from .story_store import (
    ALLOWED_ROLES,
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

MAX_ANALYZE_RESPONSE_ROWS = 5000
ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.(csv|xlsx)$", re.IGNORECASE)


def resolve_safe_media_path(filename: str) -> str:
    """Resolve filename strictly inside MEDIA_ROOT to block path traversal."""
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("A valid filename is required.")

    cleaned = filename.strip()
    if os.path.basename(cleaned) != cleaned or not SAFE_FILENAME_RE.match(cleaned):
        raise ValueError("Invalid filename format.")

    media_root = os.path.realpath(settings.MEDIA_ROOT)
    resolved_path = os.path.realpath(os.path.join(media_root, cleaned))
    if not resolved_path.startswith(media_root + os.sep):
        raise ValueError("Access outside media directory is not allowed.")

    return resolved_path


def _serialize_cell(value):
    """Convert pandas/numpy values into JSON-safe primitives."""
    if value is None:
        return ""
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return ""
        return value
    if pd.isna(value):
        return ""
    if isinstance(value, (pd.Timestamp, pd.Timedelta)):
        return str(value)
    if hasattr(value, "item"):
        try:
            native = value.item()
            if isinstance(native, float) and (math.isnan(native) or math.isinf(native)):
                return ""
            return native
        except Exception:
            return str(value)
    return value


def _get_session_governance(request) -> dict:
    role = request.session.get("ds_role")
    if role not in ALLOWED_ROLES:
        role = "admin"
        request.session["ds_role"] = role
        request.session["ds_is_owner"] = True
    actor = str(request.session.get("ds_actor") or "Workspace Owner")
    passcode_required = bool((os.environ.get("ADMIN_PASSCODE") or "").strip())
    return {
        "role": role,
        "actor": actor,
        "can_edit": role in ("editor", "admin"),
        "is_admin": role == "admin",
        "passcode_required": passcode_required,
    }


def _require_editor_role(request):
    gov = _get_session_governance(request)
    if not gov["can_edit"]:
        return None, Response(
            {
                "error": (
                    "Read-only Viewer role is active. Switch to Editor or Admin in the Governance tab to make changes."
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    return gov, None


def _df_to_prepared_df(df: pd.DataFrame, file_id: str) -> tuple[pd.DataFrame, dict]:
    media_root = Path(settings.MEDIA_ROOT)
    prep_cfg = {}
    try:
        prep_cfg = load_workspace_context(media_root, file_id).get("prep", {})
    except ValueError:
        prep_cfg = {}

    columns = [str(col) for col in df.columns]
    numeric_cols = set(df.select_dtypes(include="number").columns.astype(str).tolist())
    records = [
        {str(col): _serialize_cell(val) for col, val in row.items()}
        for row in df.to_dict(orient="records")
    ]
    cleaned, prep_stats = apply_data_prep(records, columns, numeric_cols, prep_cfg)
    if not prep_stats.get("active"):
        return df, prep_stats
    prepared_df = pd.DataFrame(cleaned, columns=columns)
    for col in numeric_cols:
        if col in prepared_df.columns:
            prepared_df[col] = pd.to_numeric(prepared_df[col], errors="coerce")
    return prepared_df, prep_stats


class FileUploadView(APIView):
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err

        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response({"error": "No file uploaded."}, status=status.HTTP_400_BAD_REQUEST)

        file_id = str(uuid.uuid4())
        original_name = os.path.basename(file_obj.name)
        ext = os.path.splitext(original_name)[1].lower()

        if ext not in ALLOWED_EXTENSIONS:
            return Response(
                {"error": "Only .csv and .xlsx files are allowed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        fs = FileSystemStorage(location=settings.MEDIA_ROOT)
        saved_filename = f"{file_id}{ext}"
        fs.save(saved_filename, file_obj)

        full_path = resolve_safe_media_path(saved_filename)

        try:
            metadata = extract_dataframe_metadata(full_path, saved_filename)
        except Exception as exc:
            if os.path.exists(full_path):
                os.remove(full_path)
            return Response(
                {"error": f"Could not parse dataset: {exc}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        media_root = Path(settings.MEDIA_ROOT)
        update_workspace_lineage(
            media_root,
            file_id,
            source_type="upload",
            original_name=original_name,
            original_rows=metadata.get("row_count", 0),
            original_cols=len(metadata.get("columns", [])),
        )
        append_audit_event(
            media_root,
            file_id,
            action="dataset.upload",
            detail=f"Uploaded {original_name} ({metadata.get('row_count', 0)} rows)",
            actor=gov["actor"],
            role=gov["role"],
        )

        session_payload = {
            "file_id": file_id,
            "filename": saved_filename,
            "original_name": original_name,
            "metadata": metadata,
        }
        request.session["file_session"] = session_payload
        request.session.modified = True

        return Response(session_payload, status=status.HTTP_201_CREATED)


class AnalyzeDataView(APIView):
    def post(self, request, *args, **kwargs):
        file_id = request.data.get("file_id")
        filename = request.data.get("filename")
        filters = request.data.get("filters", {})

        if not file_id or not filename:
            return Response(
                {"error": "file_id and filename are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            full_path = resolve_safe_media_path(filename)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if not os.path.exists(full_path):
            return Response({"error": "File not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            raw_df = load_dataframe_cached(full_path)
            df, prep_stats = _df_to_prepared_df(raw_df, str(file_id))
            filtered_df = apply_dynamic_filters(df, filters)
            total_filtered_rows = len(filtered_df)
            frame_slice = filtered_df.head(MAX_ANALYZE_RESPONSE_ROWS)
            columns = [str(col) for col in df.columns]
            all_records = [
                {str(col): _serialize_cell(val) for col, val in row.items()}
                for row in df.to_dict(orient="records")
            ]
            filtered_records = [
                {str(col): _serialize_cell(val) for col, val in row.items()}
                for row in filtered_df.to_dict(orient="records")
            ]
            data_records = [
                {str(col): _serialize_cell(val) for col, val in row.items()}
                for row in frame_slice.to_dict(orient="records")
            ]

            summary_stats = compute_numeric_summary(filtered_df)
            num_cols = list(summary_stats.keys())
            cat_cols = [c for c in columns if c not in num_cols]
            ethics_report = compute_ethics_and_integrity_report(
                all_records, filtered_records, columns, num_cols, cat_cols
            )

            return Response(
                {
                    "total_rows": len(df),
                    "filtered_rows": total_filtered_rows,
                    "returned_rows": len(data_records),
                    "truncated": total_filtered_rows > MAX_ANALYZE_RESPONSE_ROWS,
                    "columns": columns,
                    "summary_stats": summary_stats,
                    "prep_stats": prep_stats,
                    "ethics_report": ethics_report,
                    "data": data_records,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class GenerateChartView(APIView):
    def post(self, request, *args, **kwargs):
        file_id = request.data.get("file_id")
        filename = request.data.get("filename")
        filters = request.data.get("filters", {})
        chart_type = request.data.get("chart_type")
        x_axis = request.data.get("x_axis")
        y_axis = request.data.get("y_axis")

        if not all([file_id, filename, chart_type, x_axis, y_axis]):
            return Response(
                {"error": "file_id, filename, chart_type, x_axis, and y_axis are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            full_path = resolve_safe_media_path(filename)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if not os.path.exists(full_path):
            return Response({"error": "File not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            raw_df = load_dataframe_cached(full_path)
            df, _ = _df_to_prepared_df(raw_df, str(file_id))

            if x_axis not in df.columns:
                return Response(
                    {"error": f"Column '{x_axis}' not found in dataset."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if y_axis not in df.columns:
                return Response(
                    {"error": f"Column '{y_axis}' not found in dataset."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            filtered_df = apply_dynamic_filters(df, filters)
            if len(filtered_df) == 0:
                return Response(
                    {
                        "error": (
                            "No data matches your active filters. "
                            "Try widening a range slider or clearing category filters."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            chart_data = generate_chart(filtered_df, chart_type, x_axis, y_axis)
            return Response({"success": True, "chart_data": chart_data}, status=status.HTTP_200_OK)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ConnectUrlView(APIView):
    def post(self, request, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err

        raw_url = str(request.data.get("url", "")).strip()
        try:
            orig_name, raw_bytes = fetch_public_csv_url(raw_url)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        file_id = str(uuid.uuid4())
        saved_filename = f"{file_id}.csv"
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        full_path = resolve_safe_media_path(saved_filename)
        Path(full_path).write_bytes(raw_bytes)

        try:
            metadata = extract_dataframe_metadata(full_path, saved_filename)
        except Exception as exc:
            if os.path.exists(full_path):
                os.remove(full_path)
            return Response(
                {"error": f"Could not parse remote CSV: {exc}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        media_root = Path(settings.MEDIA_ROOT)
        update_workspace_lineage(
            media_root,
            file_id,
            source_type="live_url",
            original_name=orig_name,
            source_url=raw_url,
            original_rows=metadata.get("row_count", 0),
            original_cols=len(metadata.get("columns", [])),
        )
        append_audit_event(
            media_root,
            file_id,
            action="dataset.connect_url",
            detail=f"Connected public URL ({orig_name}, {metadata.get('row_count', 0)} rows)",
            actor=gov["actor"],
            role=gov["role"],
        )

        session_payload = {
            "file_id": file_id,
            "filename": saved_filename,
            "original_name": orig_name,
            "metadata": metadata,
        }
        request.session["file_session"] = session_payload
        request.session.modified = True
        return Response(session_payload, status=status.HTTP_201_CREATED)


class ConnectSampleView(APIView):
    def post(self, request, *args, **kwargs):
        gov = _get_session_governance(request)
        sample_id = str(request.data.get("sample_id", "")).strip()
        try:
            file_id, saved_filename, orig_name = materialize_sample_dataset(
                sample_id, Path(settings.MEDIA_ROOT)
            )
            full_path = resolve_safe_media_path(saved_filename)
            metadata = extract_dataframe_metadata(full_path, saved_filename)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        media_root = Path(settings.MEDIA_ROOT)
        update_workspace_lineage(
            media_root,
            file_id,
            source_type="sample",
            original_name=orig_name,
            original_rows=metadata.get("row_count", 0),
            original_cols=len(metadata.get("columns", [])),
        )
        append_audit_event(
            media_root,
            file_id,
            action="dataset.connect_sample",
            detail=f"Loaded sample dataset '{orig_name}'",
            actor=gov["actor"],
            role=gov["role"],
        )

        session_payload = {
            "file_id": file_id,
            "filename": saved_filename,
            "original_name": orig_name,
            "metadata": metadata,
        }
        request.session["file_session"] = session_payload
        request.session.modified = True
        return Response(session_payload, status=status.HTTP_200_OK)


class AiAnalystView(APIView):
    def post(self, request, *args, **kwargs):
        gov = _get_session_governance(request)
        file_id = str(request.data.get("file_id", "")).strip()
        filename = str(request.data.get("filename", "")).strip()
        filters = request.data.get("filters", {})
        mode = str(request.data.get("mode", "qa")).strip().lower()
        question = str(request.data.get("question", "")).strip()
        audience = str(request.data.get("audience", "executive")).strip().lower()
        detail_level = str(request.data.get("detail_level", "standard")).strip().lower()
        active_chart = request.data.get("active_chart") if isinstance(request.data.get("active_chart"), dict) else {}

        if not file_id or not filename:
            return Response({"error": "file_id and filename are required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            full_path = resolve_safe_media_path(filename)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if not os.path.exists(full_path):
            return Response({"error": "File not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            raw_df = load_dataframe_cached(full_path)
            df, _ = _df_to_prepared_df(raw_df, file_id)
            filtered_df = apply_dynamic_filters(df, filters)
            columns = [str(col) for col in df.columns]
            summary_stats = compute_numeric_summary(filtered_df)
            num_cols = list(summary_stats.keys())
            cat_cols = [c for c in columns if c not in num_cols]
            all_records = [{str(c): _serialize_cell(v) for c, v in r.items()} for r in df.to_dict(orient="records")]
            flt_records = [
                {str(c): _serialize_cell(v) for c, v in r.items()} for r in filtered_df.to_dict(orient="records")
            ]
            ethics = compute_ethics_and_integrity_report(all_records, flt_records, columns, num_cols, cat_cols)

            media_root = Path(settings.MEDIA_ROOT)
            ws_ctx = load_workspace_context(media_root, file_id)
            dataset_name = ws_ctx.get("lineage", {}).get("original_name") or filename

            brief = build_dataset_context_brief(
                dataset_name=dataset_name,
                total_rows=len(df),
                filtered_rows=len(filtered_df),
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
                media_root,
                file_id,
                action=f"ai.{mode}",
                detail=f"AI {mode} ({audience}/{detail_level})" + (f": {question[:90]}" if question else ""),
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(result, status=status.HTTP_200_OK)
        except GeminiServiceError as exc:
            return Response({"error": str(exc)}, status=exc.status_code)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class GovernanceRoleView(APIView):
    def post(self, request, *args, **kwargs):
        requested_role = str(request.data.get("role", "")).strip().lower()
        actor = str(request.data.get("actor", "")).strip()[:60]
        passcode = str(request.data.get("passcode", ""))
        file_id = str(request.data.get("file_id", "")).strip()

        if requested_role not in ALLOWED_ROLES:
            return Response({"error": "Role must be viewer, editor, or admin."}, status=status.HTTP_400_BAD_REQUEST)

        env_passcode = (os.environ.get("ADMIN_PASSCODE") or "").strip()
        is_owner = bool(request.session.get("ds_is_owner", False))

        if requested_role in ("editor", "admin"):
            if env_passcode:
                if not hmac.compare_digest(passcode, env_passcode):
                    return Response(
                        {"error": "Admin passcode required to elevate to Editor or Admin."},
                        status=status.HTTP_403_FORBIDDEN,
                    )
            elif not is_owner:
                return Response(
                    {"error": "Only the workspace owner can elevate roles."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        request.session["ds_role"] = requested_role
        if actor:
            request.session["ds_actor"] = actor
        request.session.modified = True

        gov = _get_session_governance(request)
        if file_id:
            try:
                append_audit_event(
                    Path(settings.MEDIA_ROOT),
                    file_id,
                    action="governance.role_change",
                    detail=f"Active workspace role set to {requested_role.upper()}",
                    actor=gov["actor"],
                    role=gov["role"],
                )
            except ValueError:
                pass
        return Response({"governance": gov}, status=status.HTTP_200_OK)


class StoriesCollectionView(APIView):
    def get(self, request, *args, **kwargs):
        file_id = request.GET.get("file_id", "")
        stories = list_stories_for_file(Path(settings.MEDIA_ROOT), file_id)
        return Response({"stories": stories}, status=status.HTTP_200_OK)

    def post(self, request, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err

        file_id = request.data.get("file_id", "")
        filename = request.data.get("filename", "")
        if not file_id or not filename:
            return Response(
                {"error": "file_id and filename are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            full_path = resolve_safe_media_path(filename)
            if not os.path.exists(full_path):
                return Response({"error": "Dataset file not found."}, status=status.HTTP_404_NOT_FOUND)
            media_root = Path(settings.MEDIA_ROOT)
            saved = save_story(
                media_root,
                story_id=request.data.get("story_id"),
                file_id=file_id,
                filename=filename,
                original_name=request.data.get("original_name", filename),
                title=request.data.get("title", "Untitled Data Story"),
                subtitle=request.data.get("subtitle", ""),
                slides=request.data.get("slides", []),
            )
            append_audit_event(
                media_root,
                file_id,
                action="story.publish",
                detail=f"Saved story '{saved['title']}' ({len(saved['slides'])} slides)",
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response({"story": saved}, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class StoryDetailView(APIView):
    def get(self, request, story_id: str, *args, **kwargs):
        story = load_story(Path(settings.MEDIA_ROOT), story_id)
        if not story:
            return Response({"error": "Story not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"story": story}, status=status.HTTP_200_OK)


class StoryTelemetryView(APIView):
    def post(self, request, story_id: str, *args, **kwargs):
        try:
            analytics = record_story_telemetry(
                Path(settings.MEDIA_ROOT),
                story_id,
                event=str(request.data.get("event", "view")),
                is_embed=bool(request.data.get("is_embed", False)),
                slide_index=request.data.get("slide_index"),
            )
            if analytics is None:
                return Response({"error": "Story not found."}, status=status.HTTP_404_NOT_FOUND)
            return Response({"analytics": analytics}, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class StoryFeedbackView(APIView):
    def post(self, request, story_id: str, *args, **kwargs):
        try:
            entry = add_story_feedback(
                Path(settings.MEDIA_ROOT),
                story_id,
                sentiment=str(request.data.get("sentiment", "")),
                comment=str(request.data.get("comment", "")),
                slide_index=request.data.get("slide_index", 0),
                reader_name=str(request.data.get("reader_name", "")),
            )
            return Response({"feedback": entry}, status=status.HTTP_201_CREATED)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceContextView(APIView):
    def get(self, request, file_id: str, *args, **kwargs):
        try:
            media_root = Path(settings.MEDIA_ROOT)
            ctx = load_workspace_context(media_root, file_id)
            ctx["impact"] = compute_impact_summary(media_root, file_id)
            ctx["governance"] = _get_session_governance(request)
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceGlossaryView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        try:
            media_root = Path(settings.MEDIA_ROOT)
            col = str(request.data.get("column", ""))
            ctx = save_glossary_entry(
                media_root,
                file_id,
                column=col,
                definition=request.data.get("definition", ""),
                formula=request.data.get("formula", ""),
            )
            ctx = append_audit_event(
                media_root,
                file_id,
                action="glossary.update",
                detail=f"Updated glossary term '{col}'",
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceCommentsView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        action = request.data.get("action", "add")
        try:
            media_root = Path(settings.MEDIA_ROOT)
            if action == "delete":
                ctx = delete_workspace_comment(
                    media_root,
                    file_id,
                    comment_id=request.data.get("comment_id", ""),
                )
                detail = "Deleted a team note"
            else:
                ctx = add_workspace_comment(
                    media_root,
                    file_id,
                    author=request.data.get("author", gov["actor"]),
                    tag=request.data.get("tag", "Insight"),
                    text=request.data.get("text", ""),
                    context_label=request.data.get("context_label", ""),
                )
                detail = f"Posted [{request.data.get('tag', 'Insight')}] note"
            ctx = append_audit_event(
                media_root,
                file_id,
                action="notes.update",
                detail=detail,
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceAnnotationsView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        action = request.data.get("action", "add")
        try:
            media_root = Path(settings.MEDIA_ROOT)
            if action == "delete":
                ctx = delete_workspace_annotation(
                    media_root,
                    file_id,
                    annotation_id=str(request.data.get("annotation_id", "")),
                )
                detail = "Removed chart annotation"
            else:
                ctx = save_workspace_annotation(
                    media_root,
                    file_id,
                    chart_type=str(request.data.get("chart_type", "bar")),
                    x_axis=str(request.data.get("x_axis", "")),
                    y_axis=str(request.data.get("y_axis", "")),
                    x_value=str(request.data.get("x_value", "")),
                    y_value=str(request.data.get("y_value", "")),
                    text=str(request.data.get("text", "")),
                    author=gov["actor"],
                )
                detail = f"Pinned annotation on {request.data.get('x_value', 'chart')}"
            ctx = append_audit_event(
                media_root,
                file_id,
                action="annotation.update",
                detail=detail,
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspacePrepView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        try:
            media_root = Path(settings.MEDIA_ROOT)
            dedup = bool(request.data.get("deduplicate", False))
            trim = bool(request.data.get("trim_whitespace", False))
            strategy = str(request.data.get("missing_strategy", "keep"))
            ctx = save_workspace_prep(
                media_root,
                file_id,
                deduplicate=dedup,
                trim_whitespace=trim,
                missing_strategy=strategy,
            )
            ctx = append_audit_event(
                media_root,
                file_id,
                action="prep.update",
                detail=f"Prep rules updated (dedup={dedup}, trim={trim}, missing={strategy})",
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceEthicsView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        try:
            media_root = Path(settings.MEDIA_ROOT)
            ctx = save_workspace_ethics_notes(
                media_root,
                file_id,
                source_citation=str(request.data.get("source_citation", "")),
                collection_period=str(request.data.get("collection_period", "")),
                limitations=str(request.data.get("limitations", "")),
                bias_notes=str(request.data.get("bias_notes", "")),
            )
            ctx = append_audit_event(
                media_root,
                file_id,
                action="ethics.update",
                detail="Updated source citation and ethics disclosure notes",
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceOutcomesView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        action = request.data.get("action", "save")
        try:
            media_root = Path(settings.MEDIA_ROOT)
            if action == "delete":
                ctx = delete_workspace_outcome(
                    media_root,
                    file_id,
                    outcome_id=str(request.data.get("outcome_id", "")),
                )
                detail = "Removed tracked outcome"
            else:
                ctx = save_workspace_outcome(
                    media_root,
                    file_id,
                    outcome_id=request.data.get("outcome_id"),
                    title=str(request.data.get("title", "")),
                    owner=str(request.data.get("owner", gov["actor"])),
                    metric=str(request.data.get("metric", "")),
                    status=str(request.data.get("status", "Proposed")),
                    result=str(request.data.get("result", "")),
                )
                detail = f"Tracked outcome '{request.data.get('title', '')}' ({request.data.get('status', 'Proposed')})"
            ctx = append_audit_event(
                media_root,
                file_id,
                action="impact.outcome",
                detail=detail,
                actor=gov["actor"],
                role=gov["role"],
            )
            ctx["impact"] = compute_impact_summary(media_root, file_id)
            return Response(ctx, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class WorkspaceRefreshView(APIView):
    def post(self, request, file_id: str, *args, **kwargs):
        gov, err = _require_editor_role(request)
        if err:
            return err
        filename = str(request.data.get("filename", "")).strip()
        if not filename:
            return Response({"error": "filename is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            full_path = resolve_safe_media_path(filename)
            media_root = Path(settings.MEDIA_ROOT)
            ws_ctx = load_workspace_context(media_root, file_id)
            source_url = (ws_ctx.get("lineage") or {}).get("source_url", "").strip()

            if source_url:
                orig_name, raw_bytes = fetch_public_csv_url(source_url)
                Path(full_path).write_bytes(raw_bytes)
                load_dataframe_cached.cache_clear()
                metadata = extract_dataframe_metadata(full_path, filename)
                ctx = update_workspace_lineage(
                    media_root,
                    file_id,
                    source_type="live_url",
                    original_name=orig_name,
                    source_url=source_url,
                    original_rows=metadata.get("row_count", 0),
                    original_cols=len(metadata.get("columns", [])),
                    is_refresh=True,
                )
                ctx = append_audit_event(
                    media_root,
                    file_id,
                    action="dataset.live_refresh",
                    detail=f"Refreshed live CSV from remote source ({metadata.get('row_count', 0)} rows)",
                    actor=gov["actor"],
                    role=gov["role"],
                )
                return Response(
                    {"refreshed": True, "mode": "live_url", "metadata": metadata, "workspace": ctx},
                    status=status.HTTP_200_OK,
                )

            if not os.path.exists(full_path):
                return Response({"error": "Dataset file not found."}, status=status.HTTP_404_NOT_FOUND)
            load_dataframe_cached.cache_clear()
            metadata = extract_dataframe_metadata(full_path, filename)
            ctx = update_workspace_lineage(
                media_root,
                file_id,
                source_type=(ws_ctx.get("lineage") or {}).get("source_type", "upload"),
                original_name=(ws_ctx.get("lineage") or {}).get("original_name") or filename,
                original_rows=metadata.get("row_count", 0),
                original_cols=len(metadata.get("columns", [])),
                is_refresh=True,
            )
            ctx = append_audit_event(
                media_root,
                file_id,
                action="dataset.resync",
                detail=f"Re-synced dataset cache & prep pipeline ({metadata.get('row_count', 0)} rows)",
                actor=gov["actor"],
                role=gov["role"],
            )
            return Response(
                {"refreshed": True, "mode": "resync", "metadata": metadata, "workspace": ctx},
                status=status.HTTP_200_OK,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
from django.urls import path

from .page_views import (
    clear_session_view,
    dashboard_view,
    favicon_view,
    health_check_view,
    landing_view,
    story_embed_view,
    story_reader_view,
    ui_asset_view,
)

urlpatterns = [
    path("health", health_check_view, name="health"),
    path("healthz", health_check_view, name="healthz"),
    path("favicon.ico", favicon_view, name="favicon"),
    path("static/<path:asset_path>", ui_asset_view, name="ui-asset"),
    path("", landing_view, name="landing"),
    path("dashboard/", dashboard_view, name="dashboard"),
    path("story/<str:story_id>/", story_reader_view, name="story-reader"),
    path("embed/<str:story_id>/", story_embed_view, name="story-embed"),
    path("session/clear/", clear_session_view, name="clear-session"),
]

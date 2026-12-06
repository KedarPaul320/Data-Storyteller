from django.urls import path

from .page_views import (
    clear_session_view,
    dashboard_view,
    landing_view,
    story_embed_view,
    story_reader_view,
)

urlpatterns = [
    path("", landing_view, name="landing"),
    path("dashboard/", dashboard_view, name="dashboard"),
    path("story/<str:story_id>/", story_reader_view, name="story-reader"),
    path("embed/<str:story_id>/", story_embed_view, name="story-embed"),
    path("session/clear/", clear_session_view, name="clear-session"),
]

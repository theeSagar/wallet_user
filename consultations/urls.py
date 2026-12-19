from django.urls import path

from .views import (
    AcceptSessionView,
    AssignSessionView,
    BillSessionView,
    CancelSessionView,
    EndSessionView,
    SessionDetailView,
    SessionListCreateView,
    StartSessionView,
)

urlpatterns = [
    path("", SessionListCreateView.as_view()),
    path("<int:session_id>/", SessionDetailView.as_view()),
    path("<int:session_id>/assign/", AssignSessionView.as_view()),
    path("<int:session_id>/accept/", AcceptSessionView.as_view()),
    path("<int:session_id>/start/", StartSessionView.as_view()),
    path("<int:session_id>/end/", EndSessionView.as_view()),
    path("<int:session_id>/cancel/", CancelSessionView.as_view()),
    path("<int:session_id>/bill/", BillSessionView.as_view()),
]

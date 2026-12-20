from django.urls import path

from .views import (OrgNodeDetailView, OrgNodeListCreateView, OrgNodeMoveView, OrgNodeTreeView,
                    MeView, RecordDetailView, RecordListCreateView, UserCreateView)

urlpatterns = [
    path("nodes/", OrgNodeListCreateView.as_view()),
    path("nodes/<uuid:pk>/", OrgNodeDetailView.as_view()),
    path("nodes/<uuid:pk>/tree/", OrgNodeTreeView.as_view()),
    path("nodes/<uuid:pk>/move/", OrgNodeMoveView.as_view()),
    path("users/", UserCreateView.as_view()),
    path("me/", MeView.as_view()),
    path("records/", RecordListCreateView.as_view()),
    path("records/<uuid:pk>/", RecordDetailView.as_view()),
]

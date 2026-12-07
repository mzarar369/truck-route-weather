from django.urls import path, re_path

from routing import views

urlpatterns = [
    path("api/health", views.health),
    path("api/plan", views.plan),
    path("api/heatmap/<str:plan_id>", views.heatmap),
    path("api/suggest", views.suggestions),
    re_path(r"^(?!api/|static/).*$", views.spa),
]

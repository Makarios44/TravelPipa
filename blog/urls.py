from django.urls import path

from . import views

app_name = "blog"

urlpatterns = [
    path("blog/", views.article_list, name="list"),
    path("blog/<slug:slug>/", views.article_detail, name="article"),
]

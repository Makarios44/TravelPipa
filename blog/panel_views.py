"""Team panel: list of guides with publish / unpublish (editing stays in the technical admin)."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from panel.views import panel_render, staff_required

from .models import Article


@staff_required
def article_list(request):
    return panel_render(request, "blog/panel_list.html", {
        "section": "blog", "articles": Article.objects.prefetch_related("experiences")})


@staff_required
@require_POST
def article_toggle(request, pk):
    article = get_object_or_404(Article, pk=pk)
    article.published = not article.published
    if article.published:
        article.published_at = article.published_at or timezone.now()
    article.save(update_fields=["published", "published_at", "updated_at"])
    messages.success(request, f"“{article}” {'publicado' if article.published else 'tirado do ar'}.")
    return redirect("panel:blog")

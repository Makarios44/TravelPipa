from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from core.seo import absolute_url, breadcrumb_schema, json_ld

from .models import Article


def article_list(request):
    articles = Article.objects.published()
    return render(request, "blog/article_list.html", {"articles": articles})


def article_detail(request, slug):
    article = get_object_or_404(Article.objects.published(), slug=slug)
    breadcrumbs = [(_("Home"), reverse("core:home")), (_("Pipa travel guide"), reverse("blog:list")),
                   (article.title, article.get_absolute_url())]
    schema = {
        "@context": "https://schema.org", "@type": "Article", "headline": article.title[:110],
        "description": article.meta_description or article.summary,
        "datePublished": article.published_at.isoformat(), "dateModified": article.updated_at.isoformat(),
        "mainEntityOfPage": absolute_url(request, article.get_absolute_url()),
        "author": {"@type": "Organization", "name": "TravelPipa"},
        "publisher": {"@type": "Organization", "name": "TravelPipa"},
    }
    return render(request, "blog/article_detail.html", {
        "article": article, "breadcrumbs": breadcrumbs,
        "related": article.experiences.published()[:3],
        "more": Article.objects.published().exclude(pk=article.pk)[:3],
        "schema": mark_safe(json_ld(schema) + json_ld(breadcrumb_schema(request, breadcrumbs))),
    })

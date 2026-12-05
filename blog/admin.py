from django.contrib import admin

from core.admin import language_fieldsets

from .models import Article


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = ["__str__", "slug", "published", "published_at", "by_agent"]
    list_filter = ["published", "by_agent"]
    search_fields = ["title_en", "title_pt", "title_es"]
    filter_horizontal = ["experiences"]
    fieldsets = [
        ("Geral", {"fields": ["slug", "published", "published_at", "experiences"]}),
        *language_fieldsets("title", "summary", "body", "meta_title", "meta_description"),
    ]

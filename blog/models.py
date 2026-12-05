"""Blog / travel guides about Pipa, in English, Portuguese and Spanish (written by hand or by the blog agent)."""
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from core.i18n import Localized
from core.models import TimeStampedModel, char_field, text_field


class ArticleQuerySet(models.QuerySet):
    def published(self):
        return self.filter(published=True, published_at__lte=timezone.now())


class Article(TimeStampedModel):
    slug = models.SlugField("slug (URL)", max_length=120, unique=True, blank=True,
                            help_text="Vazio = gerado a partir do título em inglês.")
    title_en = char_field("Título", "EN", 150, blank=False)
    title_pt = char_field("Título", "PT", 150)
    title_es = char_field("Título", "ES", 150)
    summary_en = char_field("Resumo", "EN", 220)
    summary_pt = char_field("Resumo", "PT", 220)
    summary_es = char_field("Resumo", "ES", 220)
    body_en = text_field("Texto", "EN", help_text="Parágrafos separados por linha em branco. "
                                                 "## Subtítulo, ### Subtítulo menor, - item de lista, **negrito**.")
    body_pt = text_field("Texto", "PT")
    body_es = text_field("Texto", "ES")
    meta_title_en = char_field("Meta title (SEO)", "EN", 70)
    meta_title_pt = char_field("Meta title (SEO)", "PT", 70)
    meta_title_es = char_field("Meta title (SEO)", "ES", 70)
    meta_description_en = char_field("Meta description (SEO)", "EN", 170)
    meta_description_pt = char_field("Meta description (SEO)", "PT", 170)
    meta_description_es = char_field("Meta description (SEO)", "ES", 170)
    experiences = models.ManyToManyField("tours.Experience", verbose_name="passeios relacionados", blank=True,
                                         related_name="articles")
    published = models.BooleanField("publicado", default=False)
    published_at = models.DateTimeField("publicado em", null=True, blank=True)
    by_agent = models.BooleanField("escrito pelo agente de IA", default=False, editable=False)

    objects = ArticleQuerySet.as_manager()

    title = Localized()
    summary = Localized()
    body = Localized()
    meta_title = Localized()
    meta_description = Localized()

    class Meta:
        ordering = ["-published_at", "-created_at"]
        verbose_name = "artigo do blog"
        verbose_name_plural = "artigos do blog"

    def __str__(self):
        return self.title_pt or self.title_en

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title_en)[:110] or "article"
            slug, n = base, 2
            while Article.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        if self.published and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("blog:article", kwargs={"slug": self.slug})

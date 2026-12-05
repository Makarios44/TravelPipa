"""
AI agents: work requests (Task), what they deliver (Delivery) and what each call cost (Usage).

Nothing an agent produces reaches the site or a customer on its own: every Delivery waits
for a decision (approve, ask for changes, skip). Only approved SEO deliveries change the
site, and they keep the previous text so the change can be undone.
"""
from decimal import Decimal

from django.db import models
from django.utils import timezone


class Agent(models.TextChoices):
    SEO = "seo", "SEO e Google Maps"
    SOCIAL = "social", "Redes sociais"
    NUMBERS = "numbers", "Estratégia e números"
    ADS = "ads", "Anúncios (Google Ads)"
    BLOG = "blog", "Blog e guias de Pipa"


class Task(models.Model):
    """A request for work: typed in the panel, sent by the weekly round or a change request."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Na fila"
        RUNNING = "running", "Trabalhando"
        DONE = "done", "Entregue"
        FAILED = "failed", "Erro"

    agent = models.CharField("agente", max_length=10, choices=Agent.choices)
    request = models.TextField("pedido", blank=True)
    status = models.CharField("status", max_length=10, choices=Status.choices, default=Status.QUEUED,
                              db_index=True)
    weekly = models.BooleanField("rodada semanal", default=False)
    revision_of = models.ForeignKey("Delivery", verbose_name="ajuste da entrega", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="revision_tasks")
    error = models.TextField("erro", blank=True)
    created_by = models.CharField("pedido por", max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "pedido a um agente"
        verbose_name_plural = "pedidos aos agentes"

    def __str__(self):
        return f"{self.get_agent_display()} — {self.request[:60] or 'rodada semanal'}"


class Delivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Aguardando decisão"
        APPROVED = "approved", "Aprovada"
        CHANGES = "changes", "Ajuste pedido"
        SKIPPED = "skipped", "Passada"
        UNDONE = "undone", "Desfeita"

    class Kind(models.TextChoices):
        TEXT = "text", "Texto"
        SEO_EXPERIENCE = "seo_experience", "Textos de SEO de um passeio"
        BLOG_ARTICLE = "blog_article", "Artigo do blog"

    task = models.ForeignKey(Task, verbose_name="pedido", on_delete=models.CASCADE, related_name="deliveries")
    agent = models.CharField("agente", max_length=10, choices=Agent.choices, db_index=True)
    kind = models.CharField("tipo", max_length=20, choices=Kind.choices, default=Kind.TEXT)
    title = models.CharField("título", max_length=200)
    summary = models.CharField("por que importa", max_length=400, blank=True)
    body = models.TextField("conteúdo", blank=True)
    # SEO_EXPERIENCE: {"experience_id": 3, "fields": {"meta_title_pt": "..."}, "before": {...}}
    data = models.JSONField("dados", default=dict, blank=True)
    status = models.CharField("status", max_length=10, choices=Status.choices, default=Status.PENDING,
                              db_index=True)
    feedback = models.TextField("pedido de ajuste", blank=True)
    decided_at = models.DateTimeField("decidida em", null=True, blank=True)
    decided_by = models.CharField("decidida por", max_length=80, blank=True)
    applied_at = models.DateTimeField("aplicada no site em", null=True, blank=True)
    # Telegram messages showing this delivery: [[chat_id, message_id], ...]
    telegram_messages = models.JSONField(default=list, blank=True)
    # Message the team answers to describe a change ("Responda com o ajuste")
    telegram_change_prompt = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "entrega de agente"
        verbose_name_plural = "entregas dos agentes"

    def __str__(self):
        return self.title

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def experience(self):
        from tours.models import Experience
        pk = (self.data or {}).get("experience_id")
        return Experience.objects.filter(pk=pk).first() if pk else None

    def seo_changes(self):
        """[(field label, before, after)] for SEO deliveries."""
        from .seo_fields import LABELS
        data = self.data or {}
        before = data.get("before") or {}
        exp = self.experience
        rows = []
        for field, new in (data.get("fields") or {}).items():
            old = before.get(field, getattr(exp, field, "") if exp else "")
            rows.append((LABELS.get(field, field), old or "", new))
        return rows


    @property
    def article_fields(self):
        return (self.data or {}).get("article") or {}

    @property
    def article(self):
        from blog.models import Article
        pk = (self.data or {}).get("article_id")
        return Article.objects.filter(pk=pk).first() if pk else None


class Usage(models.Model):
    """One call to the Claude API: what it cost, so the monthly limit is never passed."""

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    agent = models.CharField("agente", max_length=10, choices=Agent.choices)
    model = models.CharField("modelo", max_length=60)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField("custo (US$)", max_digits=10, decimal_places=6, default=Decimal("0"))
    ok = models.BooleanField(default=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "uso da IA"
        verbose_name_plural = "uso da IA"


class WeeklyRound(models.Model):
    """One row per agent and week: the weekly round never runs twice, even with two workers."""

    agent = models.CharField(max_length=10, choices=Agent.choices)
    week = models.DateField("segunda-feira da semana")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["agent", "week"], name="agents_one_round_per_week")]

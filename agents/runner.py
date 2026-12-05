"""Runs tasks (in a background thread or from the agents_run command) and turns answers into deliveries."""
import datetime
import json
import logging
import re
import threading

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from . import ai, notify, team
from .models import Agent, Delivery, Task, WeeklyRound
from .seo_fields import clean_fields

logger = logging.getLogger(__name__)
STUCK_AFTER = datetime.timedelta(minutes=20)


def request_work(agent, text="", user="", revision_of=None, weekly=False):
    task = Task.objects.create(agent=agent, request=text.strip(), created_by=user, revision_of=revision_of,
                               weekly=weekly)
    start(task)
    return task


def start(task):
    """Run now in the background: the page answers at once, the delivery shows up when ready."""
    if getattr(settings, "AGENTS_SYNC", False):  # tests
        return run(task.pk)
    transaction.on_commit(lambda: threading.Thread(target=_thread_run, args=(task.pk,), daemon=True).start())


def _thread_run(pk):
    try:
        run(pk)
    finally:
        close_old_connections()


def _prompt(task, info):
    parts = [info["context"]()]
    original = task.revision_of
    if original:
        parts.append(
            "# Ajuste pedido pelo dono\n"
            f"Você entregou antes:\nTítulo: {original.title}\n{original.body}\n"
            + (f"Campos propostos: {original.data.get('fields')}\n" if original.data.get("fields") else "")
            + (f"Artigo entregue (JSON): {json.dumps(original.article_fields, ensure_ascii=False)[:30000]}\n"
               if original.article_fields else "")
            + f"\nO dono pediu este ajuste: {original.feedback}\n\n"
            "Entregue UM item só, já ajustado." + (
                f" Mantenha kind seo_experience e experience_id {original.data.get('experience_id')}."
                if original.kind == Delivery.Kind.SEO_EXPERIENCE else ""))
    else:
        parts.append("# Pedido do dono\n" + (task.request or info["weekly"]))
    return "\n\n".join(parts)


def _seo_item(item):
    """Validate a SEO item. Returns (kind, data, note)."""
    from tours.models import Experience
    exp = Experience.objects.filter(pk=item.get("experience_id"), is_demo=False).first()
    if not exp:
        return Delivery.Kind.TEXT, {}, "\n\n(A IA indicou um passeio que não existe; nada será aplicado no site.)"
    fields, problems = clean_fields(item.get("fields"))
    fields = {k: v for k, v in fields.items() if v != (getattr(exp, k) or "")}
    note = ("\n\nIgnorado: " + "; ".join(problems) + ".") if problems else ""
    if not fields:
        return Delivery.Kind.TEXT, {"experience_id": exp.pk}, note + "\n\n(Nenhum campo válido para aplicar.)"
    return Delivery.Kind.SEO_EXPERIENCE, {"experience_id": exp.pk, "fields": fields}, note


AD_LINE = re.compile(r"^(\s*(?:[-*•]|\d+[.)])?\s*)(.+?)\s*\((\d+)\)\s*$")


def check_ad_lengths(body):
    """Recount 'text (NN)' lines of ad copy; mark headlines over 30 and descriptions over 90 characters."""
    out, limit, problems = [], None, 0
    for line in body.splitlines():
        low = line.lower()
        if "título" in low or "titulo" in low or "headline" in low:
            limit = 30
        elif "descri" in low:
            limit = 90
        match = AD_LINE.match(line)
        if match and limit:
            prefix, text, _stated = match.groups()
            real = len(text.strip().strip('"“”'))
            flag = ""
            if real > limit:
                flag, problems = f" ⚠️ passa de {limit}", problems + 1
            line = f"{prefix}{text} ({real}){flag}"
        out.append(line)
    note = f"\n\n⚠️ {problems} linha(s) passam do limite do Google Ads: encurte antes de usar." if problems else ""
    return "\n".join(out) + note


ARTICLE_LIMITS = {"title": 150, "summary": 220, "meta_title": 70, "meta_description": 170, "body": 20000}


def _blog_item(item):
    """Validate a blog article. Returns (kind, data, note)."""
    from tours.models import Experience
    raw = item.get("article") if isinstance(item.get("article"), dict) else {}
    fields, problems = {}, []
    for base, limit in ARTICLE_LIMITS.items():
        for lang in ("en", "pt", "es"):
            name = f"{base}_{lang}"
            value = str(raw.get(name) or "").strip()
            if base != "body":
                value = " ".join(value.split())
            if len(value) > limit:
                problems.append(f"{name} passou de {limit} caracteres")
                value = "" if base.startswith("meta") else value[:limit]
            if value:
                fields[name] = value
    missing = [f"{b}_{lang}" for b in ("title", "body") for lang in ("en", "pt", "es") if f"{b}_{lang}" not in fields]
    note = ("\n\nAjustado: " + "; ".join(problems) + ".") if problems else ""
    if missing:
        return Delivery.Kind.TEXT, {}, note + "\n\n(Artigo incompleto, faltou: " + ", ".join(missing) + ". Peça ajuste.)"
    ids = [i for i in raw.get("experience_ids") or [] if isinstance(i, int)]
    ids = list(Experience.objects.filter(pk__in=ids, active=True, is_demo=False).values_list("pk", flat=True))[:3]
    return Delivery.Kind.BLOG_ARTICLE, {"article": fields, "experience_ids": ids}, note


def run(pk):
    """Run one queued task. Safe to call twice: only one caller gets the task."""
    claimed = Task.objects.filter(pk=pk, status=Task.Status.QUEUED).update(
        status=Task.Status.RUNNING, started_at=timezone.now())
    if not claimed:
        return None
    task = Task.objects.select_related("revision_of").get(pk=pk)
    info = team.info(task.agent)
    try:
        answer = ai.call(task.agent, info["system"], _prompt(task, info), info["tool"],
                         max_tokens=info.get("max_tokens", 4000))
        items = [i for i in answer.get("items") or [] if isinstance(i, dict) and i.get("title")]
        if not items:
            raise ai.AgentError("A IA não entregou nenhum item.")
        if task.revision_of:
            items = items[:1]
        created = []
        for item in items:
            kind, data, note = Delivery.Kind.TEXT, {}, ""
            if task.agent == Agent.SEO and item.get("kind") == "seo_experience":
                kind, data, note = _seo_item(item)
            if task.agent == Agent.BLOG:
                kind, data, note = _blog_item(item)
            body = str(item.get("body") or "")
            if task.agent == Agent.ADS:
                body = check_ad_lengths(body)
            created.append(Delivery.objects.create(
                task=task, agent=task.agent, kind=kind, data=data,
                title=str(item.get("title"))[:200], summary=str(item.get("why") or "")[:400],
                body=(body + note).strip()))
        task.status, task.finished_at = Task.Status.DONE, timezone.now()
        task.save(update_fields=["status", "finished_at"])
    except ai.AgentError as exc:
        task.status, task.error, task.finished_at = Task.Status.FAILED, str(exc), timezone.now()
        task.save(update_fields=["status", "error", "finished_at"])
        notify.failure(task)
        return task
    except Exception as exc:  # never leave a task "running" forever
        logger.exception("Agent task %s failed", pk)
        task.status, task.error, task.finished_at = Task.Status.FAILED, f"Erro inesperado: {exc}", timezone.now()
        task.save(update_fields=["status", "error", "finished_at"])
        return task
    for delivery in created:
        notify.announce(delivery)
    return task


def weekly_round(now=None):
    """Queue each agent's weekly task once per week (from AGENTS_WEEKDAY at AGENTS_HOUR)."""
    if not settings.AGENTS_WEEKLY or not ai.configured():
        return []
    now = timezone.localtime(now)
    if now.weekday() < settings.AGENTS_WEEKDAY or (
            now.weekday() == settings.AGENTS_WEEKDAY and now.hour < settings.AGENTS_HOUR):
        return []
    week = now.date() - datetime.timedelta(days=now.weekday())
    queued = []
    for agent, _label in Agent.choices:
        _row, created = WeeklyRound.objects.get_or_create(agent=agent, week=week)
        if created:
            queued.append(Task.objects.create(agent=agent, weekly=True, created_by="rodada semanal"))
    return queued


def run_pending():
    """Command/loop: free stuck tasks, queue the weekly round, run what is waiting (one at a time)."""
    Task.objects.filter(status=Task.Status.RUNNING, started_at__lt=timezone.now() - STUCK_AFTER).update(
        status=Task.Status.FAILED, error="Parou no meio (o servidor reiniciou). Peça de novo.")
    weekly_round()
    done = []
    for pk in Task.objects.filter(status=Task.Status.QUEUED).order_by("created_at").values_list("pk", flat=True):
        task = run(pk)
        if task:
            done.append(task)
    return done

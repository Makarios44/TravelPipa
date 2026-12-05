"""Panel screen of the agents and the Telegram webhook for their buttons."""
import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core import telegram
from panel.views import panel_render, staff_required

from . import ai, decide, notify, runner, team
from .models import Agent, Delivery, Task

logger = logging.getLogger(__name__)


def _who(request):
    user = request.user
    return (user.get_full_name() or user.get_username())[:80]


@staff_required
def agents_home(request):
    show = request.GET.get("show", "pending")
    qs = Delivery.objects.select_related("task")
    if show == "pending":
        qs = qs.filter(status=Delivery.Status.PENDING)
    elif show in Agent.values:
        qs = qs.filter(agent=show)
    page = Paginator(qs, 20).get_page(request.GET.get("p"))
    working = Task.objects.filter(status__in=(Task.Status.QUEUED, Task.Status.RUNNING))
    failed = Task.objects.filter(status=Task.Status.FAILED).order_by("-finished_at")[:3]
    return panel_render(request, "agents/home.html", {
        "section": "agents", "show": show, "page": page, "team": team.menu(), "working": working,
        "failed": failed, "configured": ai.configured(), "spent": ai.spent_this_month(),
        "limit": ai.monthly_limit(), "model": settings.AGENTS_MODEL,
        "pending_count": Delivery.objects.filter(status=Delivery.Status.PENDING).count(),
        "telegram_on": telegram.configured(), "buttons_on": notify.buttons_on(),
        "blog_langs": [("pt", "português"), ("en", "inglês"), ("es", "espanhol")]})


@staff_required
@require_POST
def agents_request(request):
    agent = request.POST.get("agent", "")
    if agent not in Agent.values:
        messages.error(request, "Escolha um agente.")
    elif not ai.configured():
        messages.error(request, "Falta a chave da API do Claude (ANTHROPIC_API_KEY) no Railway.")
    else:
        runner.request_work(agent, request.POST.get("request", "")[:12000], user=_who(request))
        messages.success(request, f"Pedido enviado para {team.info(agent)['name']}. A entrega aparece aqui em "
                                  "um ou dois minutos (atualize a página).")
    return redirect("panel:agents")


@staff_required
@require_POST
def agents_decide(request, pk):
    delivery = get_object_or_404(Delivery, pk=pk)
    action = request.POST.get("action")
    try:
        if action == "approve":
            decide.approve(delivery, _who(request))
            done = {Delivery.Kind.SEO_EXPERIENCE: " e aplicada no site.", Delivery.Kind.BLOG_ARTICLE: " e publicada no blog."}
            messages.success(request, "Aprovada" + done.get(delivery.kind, "."))
        elif action == "skip":
            decide.skip(delivery, _who(request))
            messages.info(request, "Entrega passada.")
        elif action == "changes":
            decide.ask_changes(delivery, request.POST.get("feedback", ""), _who(request))
            messages.success(request, "Ajuste pedido. A nova versão chega em um ou dois minutos.")
        elif action == "undo":
            decide.undo(delivery, _who(request))
            messages.success(request, "Artigo tirado do ar." if delivery.kind == Delivery.Kind.BLOG_ARTICLE
                             else "Textos anteriores do passeio restaurados.")
        else:
            messages.error(request, "Ação desconhecida.")
    except decide.DecisionError as exc:
        messages.error(request, str(exc))
    return redirect(request.POST.get("back") if request.POST.get("back", "").startswith("/") and
                    not request.POST.get("back", "").startswith("//") else "panel:agents")


# --------------------------------------------------------------------------
# Telegram webhook (buttons and change requests)
# --------------------------------------------------------------------------
def _allowed_chat(chat_id):
    return str(chat_id) in telegram.chat_ids()


def _user_name(user):
    name = " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x)
    return (name or user.get("username") or "Telegram")[:80]


def _callback(query):
    chat_id = ((query.get("message") or {}).get("chat") or {}).get("id")
    answer = {"callback_query_id": query.get("id")}
    try:
        prefix, pk, action = (query.get("data") or "").split(":")
        assert prefix == "ag"
    except (ValueError, AssertionError):
        return notify._safe("answerCallbackQuery", answer)
    if not _allowed_chat(chat_id):
        return notify._safe("answerCallbackQuery", {**answer, "text": "Chat não autorizado."})
    delivery = Delivery.objects.filter(pk=pk).first()
    if not delivery:
        return notify._safe("answerCallbackQuery", {**answer, "text": "Entrega não encontrada."})
    who = _user_name(query.get("from") or {})
    try:
        if action == "ok":
            decide.approve(delivery, who)
            text = "Aprovada ✅"
        elif action == "skip":
            decide.skip(delivery, who)
            text = "Passada ⏭"
        elif action == "edit":
            if not delivery.is_pending:
                raise decide.DecisionError("Essa entrega já foi decidida.")
            notify.ask_for_change(delivery, chat_id)
            text = "Responda à mensagem com o ajuste ✏️"
        else:
            text = "Ação desconhecida."
    except decide.DecisionError as exc:
        text = str(exc)[:190]
    notify._safe("answerCallbackQuery", {**answer, "text": text})


def _change_reply(message):
    chat_id = (message.get("chat") or {}).get("id")
    replied = (message.get("reply_to_message") or {}).get("message_id")
    text = (message.get("text") or "").strip()
    if not (replied and text and _allowed_chat(chat_id)):
        return
    for delivery in Delivery.objects.filter(status=Delivery.Status.PENDING).exclude(telegram_change_prompt=[]):
        if [str(chat_id), replied] in [[str(c), m] for c, m in delivery.telegram_change_prompt]:
            try:
                decide.ask_changes(delivery, text, _user_name(message.get("from") or {}))
            except decide.DecisionError as exc:
                notify._safe("sendMessage", {"chat_id": chat_id, "text": str(exc)})
            return


@csrf_exempt
@require_POST
def telegram_webhook(request):
    secret = settings.TELEGRAM_WEBHOOK_SECRET
    given = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not secret or not hmac.compare_digest(given.encode(), secret.encode()):
        return HttpResponseForbidden()
    try:
        update = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    try:
        if update.get("callback_query"):
            _callback(update["callback_query"])
        elif update.get("message"):
            _change_reply(update["message"])
    except Exception:  # answer 200 anyway, or Telegram keeps resending the same update
        logger.exception("Telegram webhook update failed")
    return JsonResponse({"ok": True})

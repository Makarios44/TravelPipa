"""
Telegram for the agents: each delivery arrives with ✅ Aprovar / ✏️ Ajustar / ⏭ Passar buttons.

Buttons need the webhook (TELEGRAM_WEBHOOK_SECRET + `manage.py telegram_webhook`). Without it the
message still arrives, with a link to the panel. Telegram problems never break an agent run.
"""
import json
import logging
import urllib.request

from django.conf import settings
from django.urls import reverse

from core import telegram

logger = logging.getLogger(__name__)
t = telegram.esc
BODY_LIMIT = 2800


def api(method, payload):
    req = urllib.request.Request(f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}",
                                 data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as response:
        data = json.loads(response.read() or b"{}")
    if not data.get("ok"):
        raise RuntimeError(data.get("description") or "Telegram error")
    return data.get("result")


def _safe(method, payload):
    try:
        return api(method, payload)
    except Exception as exc:
        logger.warning("Telegram %s failed: %s", method, exc)
        return None


def buttons_on():
    return bool(settings.TELEGRAM_WEBHOOK_SECRET)


def panel_url():
    return (settings.SITE_URL or "") + reverse("panel:agents")


def keyboard(delivery):
    return {"inline_keyboard": [[
        {"text": "✅ Aprovar", "callback_data": f"ag:{delivery.pk}:ok"},
        {"text": "✏️ Ajustar", "callback_data": f"ag:{delivery.pk}:edit"},
        {"text": "⏭ Passar", "callback_data": f"ag:{delivery.pk}:skip"},
    ]]}


def text_for(delivery):
    from . import team
    name = team.info(delivery.agent)["name"]
    lines = [f"🤖 <b>{t(name)}</b> entregou:", f"<b>{t(delivery.title)}</b>"]
    if delivery.summary:
        lines.append(f"<i>{t(delivery.summary)}</i>")
    lines.append("")
    if delivery.kind == delivery.Kind.SEO_EXPERIENCE:
        exp = delivery.experience
        lines.append(f"Passeio: {t(exp.title_pt or exp.title_en) if exp else '?'} (aplicado no site se aprovar)")
        for label, old, new in delivery.seo_changes():
            lines.append(f"\n<b>{t(label)}</b>\nAntes: {t(old or '(vazio)')}\nDepois: {t(new)}")
    if delivery.kind == delivery.Kind.BLOG_ARTICLE:
        art = delivery.article_fields
        lines.append("📝 Artigo para o blog (publicado no site se aprovar)")
        lines.append(f"PT: {t(art.get('title_pt'))}\nEN: {t(art.get('title_en'))}\nES: {t(art.get('title_es'))}")
        if art.get("summary_pt"):
            lines.append(f"\n<i>{t(art['summary_pt'])}</i>")
        lines.append("\n" + t((art.get("body_pt") or "")[:1200]) + "…\n")
    body = delivery.body or ""
    if body:
        clipped = body if len(body) <= BODY_LIMIT else body[:BODY_LIMIT] + "…\n(continua no painel)"
        lines.append(t(clipped))
    lines += ["", f"<a href=\"{panel_url()}#d{delivery.pk}\">Abrir no painel</a>"]
    return "\n".join(lines)[:4000]


def announce(delivery):
    if not telegram.configured():
        return
    sent = []
    for chat_id in telegram.chat_ids():
        payload = {"chat_id": chat_id, "text": text_for(delivery), "parse_mode": "HTML",
                   "disable_web_page_preview": True}
        if buttons_on():
            payload["reply_markup"] = keyboard(delivery)
        result = _safe("sendMessage", payload)
        if result:
            sent.append([chat_id, result.get("message_id")])
    if sent:
        delivery.telegram_messages = sent
        delivery.save(update_fields=["telegram_messages"])


STATUS_ICON = {"approved": "✅ Aprovada", "skipped": "⏭ Passada", "changes": "✏️ Ajuste pedido — o agente está refazendo"}


def decided(delivery):
    """Remove the buttons and say what was decided, wherever the delivery was shown."""
    if not telegram.configured():
        return
    label = STATUS_ICON.get(delivery.status, delivery.get_status_display())
    who = f" por {delivery.decided_by}" if delivery.decided_by else ""
    applied = (" · publicada no blog" if delivery.kind == delivery.Kind.BLOG_ARTICLE else " · aplicada no site") \
        if delivery.applied_at else ""
    for chat_id, message_id in delivery.telegram_messages or []:
        _safe("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": message_id,
                                         "reply_markup": {"inline_keyboard": []}})
        _safe("sendMessage", {"chat_id": chat_id, "text": f"{label}{who}{applied}",
                              "reply_parameters": {"message_id": message_id, "allow_sending_without_reply": True}})


def ask_for_change(delivery, chat_id):
    result = _safe("sendMessage", {
        "chat_id": chat_id, "parse_mode": "HTML",
        "text": f"✏️ Responda <b>a esta mensagem</b> dizendo o que mudar em:\n<b>{t(delivery.title)}</b>",
        "reply_markup": {"force_reply": True, "input_field_placeholder": "O que mudar?"}})
    if result:
        prompts = [p for p in (delivery.telegram_change_prompt or []) if str(p[0]) != str(chat_id)]
        prompts.append([chat_id, result.get("message_id")])
        delivery.telegram_change_prompt = prompts
        delivery.save(update_fields=["telegram_change_prompt"])


def failure(task):
    if not telegram.configured():
        return
    from . import team
    name = team.info(task.agent)["name"]
    telegram.send(f"⚠️ <b>{t(name)}</b> não conseguiu entregar.\n{t(task.error)}\n\n"
                  f"<a href=\"{panel_url()}\">Abrir no painel</a>")

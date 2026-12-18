import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils import timezone

from core import telegram
from core.models import SiteSettings

logger = logging.getLogger(__name__)


def absolute(request, path):
    return (settings.SITE_URL + path) if settings.SITE_URL else request.build_absolute_uri(path)


def notification_recipients():
    recipients = list(settings.NOTIFICATION_EMAILS)
    if not recipients:
        site = SiteSettings.load()
        if site.email:
            recipients = [site.email]
    return recipients


def email_configured():
    return settings.EMAIL_ENABLED


def one_line(text, limit=150):
    """Subjects come partly from visitors: no line breaks (header injection) and a sane length."""
    return " ".join(str(text or "").split())[:limit]


def send(subject, body, recipients, reply_to=None):
    EmailMessage(subject=one_line(subject), body=body, from_email=settings.DEFAULT_FROM_EMAIL,
                 to=recipients, reply_to=[reply_to] if reply_to else None).send()


def _wa(phone):
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    return f"https://wa.me/{digits}" if digits else ""


def telegram_new_booking(request, booking):
    t = telegram.esc
    panel_url = absolute(request, reverse("panel:booking_detail", args=[booking.pk]))
    title = booking.experience.title_pt if booking.experience and booking.experience.title_pt else booking.experience_title
    when = f"{booking.preferred_date:%d/%m/%Y}"
    if booking.round_trip and booking.return_date:
        when += f" · volta {booking.return_date:%d/%m/%Y}"
    lines = [f"🆕 <b>Nova reserva {t(booking.reference)}</b>", "", f"🧭 {t(title)}", f"📅 {t(when)}",
             f"👥 {booking.people} pessoa{'s' if booking.people != 1 else ''}"
             + (f" · {t(booking.quote_summary)}" if booking.quote_summary else "")]
    if booking.deposit_amount:
        lines.append(f"💳 Sinal: R$ {t(booking.deposit_amount)} (link de Pix na página do cliente)")
    lines += [f"👤 {t(booking.full_name)} · {t(booking.get_service_language_display())}",
              f"📱 {t(booking.phone)}" + (f" · <a href=\"{_wa(booking.phone)}\">WhatsApp</a>" if _wa(booking.phone) else "")]
    if booking.notes:
        lines.append(f"📝 {t(booking.notes[:300])}")
    lines += ["", f"<a href=\"{panel_url}\">Abrir no painel</a>"]
    return telegram.send("\n".join(lines))


def notify_new_booking(request, booking):
    """Tell the team about a new request: Telegram (if set up) and e-mail (if SMTP is configured)."""
    telegram_new_booking(request, booking)
    recipients = notification_recipients()
    if not email_configured() or not recipients:
        logger.info("Booking %s saved; e-mail notification skipped (e-mail or recipient not configured).",
                    booking.reference)
        return False
    panel_url = absolute(request, reverse("panel:booking_detail", args=[booking.pk]))
    created = timezone.localtime(booking.created_at)
    body = "\n".join([
        "Nova reserva feita pelo site.",
        "",
        f"Código: {booking.reference}",
        f"Experiência: {booking.experience_title}",
        f"{('Data da ida' if booking.round_trip else 'Data do transfer') if booking.is_transfer else 'Data do passeio'}: {booking.preferred_date:%d/%m/%Y}",
        *([f"IDA E VOLTA — volta em {booking.return_date:%d/%m/%Y}"
          ] if booking.round_trip else []),
        f"Pessoas: {booking.people}",
        *([f"Valor mostrado ao cliente: {booking.quote_summary}"] if booking.quote_summary else []),
        f"Cliente: {booking.full_name}",
        f"E-mail: {booking.email}",
        f"WhatsApp/telefone: {booking.phone}",
        f"Idioma de atendimento: {booking.get_service_language_display()}",
        f"Observações: {booking.notes or '—'}",
        f"Recebida em: {created:%d/%m/%Y %H:%M}",
        "",
        f"Abrir no painel: {panel_url}",
        "",
        "O cliente já recebeu a mensagem de que a reserva foi feita e aguarda o contato da equipe.",
        "Entre em contato em breve com ponto de encontro, horário e o sinal (sua comissão) que garante a reserva.",
        "Responder este e-mail envia a resposta direto para o cliente.",
    ])
    try:
        send(f"[TravelPipa] Nova reserva {booking.reference} — {booking.experience_title}",
             body, recipients, reply_to=booking.email)
    except Exception:
        logger.exception("Could not send notification for booking %s", booking.reference)
        return False
    booking.notification_sent = True
    booking.save(update_fields=["notification_sent"])
    return True


def notify_new_contact(request, message):
    t = telegram.esc
    telegram.send("\n".join([f"✉️ <b>Novo contato pelo site</b>", "", f"👤 {t(message.name)} · {t(message.email)}",
                              *([f"📱 {t(message.phone)}"] if message.phone else []),
                              f"💬 {t((message.subject + ': ') if message.subject else '')}{t(message.message[:500])}",
                              "", f"<a href=\"{absolute(request, reverse('panel:messages'))}\">Abrir no painel</a>"]))
    recipients = notification_recipients()
    if not email_configured() or not recipients:
        return False
    panel_url = absolute(request, reverse("panel:messages"))
    body = (f"Nova mensagem de contato.\n\nNome: {message.name}\nE-mail: {message.email}\n"
            f"Telefone: {message.phone or '—'}\nIdioma: {message.language}\nAssunto: {message.subject or '—'}\n\n"
            f"{message.message}\n\nAbrir no painel: {panel_url}")
    try:
        send(f"[TravelPipa] Contato: {message.subject or message.name}", body, recipients,
             reply_to=message.email)
        return True
    except Exception:
        logger.exception("Could not send contact notification")
        return False


def notify_new_review(request, review):
    """Tells the team a customer left a review (it waits for approval in the panel)."""
    stars_tg = "⭐" * (review.rating or 0)
    telegram.send(f"{stars_tg} <b>Nova avaliação</b> de {telegram.esc(review.author_name)}\n\n"
                  f"{telegram.esc(review.any_text[:500])}\n\n"
                  f"<a href=\"{absolute(request, reverse('panel:testimonial_edit', args=[review.pk]))}\">Aprovar no painel</a>")
    recipients = notification_recipients()
    if not email_configured() or not recipients:
        return False
    stars = "★" * (review.rating or 0) + "☆" * (5 - (review.rating or 0))
    body = "\n".join([
        "Nova avaliação de cliente, aguardando aprovação no painel.",
        "",
        f"Nota: {stars} ({review.rating}/5)",
        f"Nome: {review.author_name}" + (f" — {review.author_country}" if review.author_country else ""),
        f"Reserva: {review.booking.reference if review.booking else '-'}",
        "",
        review.any_text,
        "",
        f"Aprovar no painel: {absolute(request, reverse('panel:testimonial_edit', args=[review.pk]))}",
    ])
    try:
        send(f"[TravelPipa] Nova avaliação {stars} — {review.author_name}", body, recipients)
        return True
    except Exception:  # pragma: no cover - logged, never breaks the page
        logger.exception("Could not send review notification")
        return False


def notify_deposit_paid(request, booking):
    """Tells the team that the deposit was paid online (checked with Mercado Pago or Stripe itself)."""
    telegram.send(f"💰 <b>Sinal pago</b> {telegram.esc(booking.reference)}\n\n"
                  f"👤 {telegram.esc(booking.full_name)} · {telegram.esc(booking.phone)}\n"
                  f"📅 {booking.preferred_date:%d/%m/%Y} · R$ {telegram.esc(booking.paid_amount)} pelo {booking.paid_via}\n\n"
                  f"<a href=\"{absolute(request, reverse('panel:booking_detail', args=[booking.pk]))}\">Abrir no painel</a>")
    recipients = notification_recipients()
    if not email_configured() or not recipients:
        logger.info("Deposit of %s paid; e-mail notification skipped.", booking.reference)
        return False
    panel_url = absolute(request, reverse("panel:booking_detail", args=[booking.pk]))
    paid_at = timezone.localtime(booking.paid_at) if booking.paid_at else timezone.localtime()
    body = "\n".join([
        f"Sinal pago pelo {booking.paid_via} (confirmado direto com o provedor do pagamento).",
        "",
        f"Código: {booking.reference}",
        f"Experiência: {booking.experience_title}",
        f"{('Data da ida' if booking.round_trip else 'Data do transfer') if booking.is_transfer else 'Data do passeio'}: {booking.preferred_date:%d/%m/%Y}",
        f"Cliente: {booking.full_name} — {booking.phone}",
        f"Valor pago: R$ {booking.paid_amount}",
        (f"Pagamento Stripe {booking.stripe_session_id}" if booking.paid_with == "card"
         else f"Pagamento Mercado Pago nº {booking.mp_payment_id}"),
        f"Pago em: {paid_at:%d/%m/%Y %H:%M}",
        "",
        f"Abrir no painel: {panel_url}",
    ])
    try:
        send(f"Sinal pago {booking.reference} — {booking.full_name}", body, recipients, reply_to=booking.email)
        return True
    except Exception:  # never break the payment flow because of e-mail
        logger.exception("Could not send deposit e-mail for %s", booking.reference)
        return False


def notify_link_paid(request, link):
    """Tells the team that a payment link was paid (checked with Mercado Pago or Stripe itself)."""
    booking = link.booking
    panel_url = absolute(request, reverse("panel:booking_detail", args=[booking.pk]))
    what = f" · {link.description}" if link.description else ""
    telegram.send(f"💳 <b>Link de pagamento pago</b> {telegram.esc(booking.reference)}\n\n"
                  f"👤 {telegram.esc(booking.full_name)} · {telegram.esc(booking.phone)}\n"
                  f"R$ {telegram.esc(link.paid_amount)} pelo {link.paid_via}{telegram.esc(what)}\n\n"
                  f"<a href=\"{panel_url}\">Abrir no painel</a>")
    recipients = notification_recipients()
    if not email_configured() or not recipients:
        return False
    paid_at = timezone.localtime(link.paid_at) if link.paid_at else timezone.localtime()
    body = "\n".join([
        f"Link de pagamento pago pelo {link.paid_via} (confirmado direto com o provedor do pagamento).",
        "",
        f"Código: {booking.reference}",
        f"Serviço: {booking.experience_title}",
        f"Cliente: {booking.full_name} — {booking.phone}",
        f"Valor pago: R$ {link.paid_amount}" + (f" ({link.description})" if link.description else ""),
        (f"Pagamento Stripe {link.stripe_session_id}" if link.paid_with == "card"
         else f"Pagamento Mercado Pago nº {link.mp_payment_id}"),
        f"Pago em: {paid_at:%d/%m/%Y %H:%M}",
        "",
        f"Abrir no painel: {panel_url}",
    ])
    try:
        send(f"Pagamento recebido {booking.reference} — {booking.full_name}", body, recipients,
             reply_to=booking.email)
        return True
    except Exception:  # never break the payment flow because of e-mail
        logger.exception("Could not send payment-link e-mail for %s", booking.reference)
        return False

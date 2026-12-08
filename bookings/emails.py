"""E-mails written in the panel and sent from the site to the customer (with ready-made texts in the
customer's language), kept as a history on the booking."""
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.core.validators import validate_email

from core.models import SiteSettings

from .notifications import email_configured, one_line
from .voucher import _brl, _title

logger = logging.getLogger(__name__)

TEXTS = {
    "pt-br": {
        "hello": "Olá, {name}!", "bye": "Qualquer dúvida, é só responder este e-mail ou chamar no WhatsApp.\n\nAbraço,\nEquipe TravelPipa",
        "subject": "TravelPipa — reserva {ref}",
        "confirm_subject": "Reserva confirmada — {ref}",
        "confirm": "Sua reserva está confirmada:",
        "service": "Serviço", "date": "Data", "time": "Horário", "people": "Pessoas", "total": "Valor total",
        "paid": "Já pago", "due": "Restante, pago no dia", "pickup": "Local de encontro / busca",
        "return": "Volta",
    },
    "en": {
        "hello": "Hi {name}!", "bye": "Any questions, just reply to this e-mail or message us on WhatsApp.\n\nBest regards,\nTravelPipa team",
        "subject": "TravelPipa — booking {ref}",
        "confirm_subject": "Booking confirmed — {ref}",
        "confirm": "Your booking is confirmed:",
        "service": "Service", "date": "Date", "time": "Time", "people": "People", "total": "Total price",
        "paid": "Already paid", "due": "Balance, paid on the day", "pickup": "Meeting / pick-up point",
        "return": "Return",
    },
    "es": {
        "hello": "¡Hola, {name}!", "bye": "Cualquier duda, responde este e-mail o escríbenos por WhatsApp.\n\nSaludos,\nEquipo TravelPipa",
        "subject": "TravelPipa — reserva {ref}",
        "confirm_subject": "Reserva confirmada — {ref}",
        "confirm": "Tu reserva está confirmada:",
        "service": "Servicio", "date": "Fecha", "time": "Hora", "people": "Personas", "total": "Precio total",
        "paid": "Ya pagado", "due": "Resto, pagado el día", "pickup": "Punto de encuentro / recogida",
        "return": "Vuelta",
    },
}


def lang_of(booking):
    return booking.service_language if booking.service_language in TEXTS else "en"


def _first(booking):
    return booking.full_name.split()[0] if booking.full_name.strip() else ""


def _wrap(booking, lines):
    t = TEXTS[lang_of(booking)]
    return "\n".join([t["hello"].format(name=_first(booking)), "", *lines, "", t["bye"]])


def _confirmation(booking):
    t, lang = TEXTS[lang_of(booking)], lang_of(booking)
    fmt = "%d/%m/%Y" if lang != "en" else "%b %d, %Y"
    lines = [t["confirm"], "", f"{t['service']}: {_title(booking, lang)}",
             f"{t['date']}: {booking.preferred_date.strftime(fmt)}"
             + (f" — {booking.pickup_time:%H:%M}" if booking.pickup_time else "")]
    if booking.round_trip and booking.return_date:
        lines.append(f"{t['return']}: {booking.return_date.strftime(fmt)}"
                     + (f" — {booking.return_time:%H:%M}" if booking.return_time else ""))
    lines.append(f"{t['people']}: {booking.people}")
    if booking.pickup_place:
        lines.append(f"{t['pickup']}: {booking.pickup_place}")
    if booking.total_price is not None:
        lines.append(f"{t['total']}: {_brl(booking.total_price, lang)}")
        if booking.client_paid:
            lines.append(f"{t['paid']}: {_brl(booking.client_paid, lang)}")
        if booking.amount_due:
            lines.append(f"{t['due']}: {_brl(booking.amount_due, lang)}")
    return lines


def templates_for(booking, request=None):
    """Ready-made e-mails for this booking: [{"key", "label", "subject", "body"}]."""
    from . import payment_link as payments
    from . import receipt as receipts
    from . import voucher as vouchers

    t = TEXTS[lang_of(booking)]
    ref = booking.reference
    out = [{"key": "blank", "label": "Em branco", "subject": t["subject"].format(ref=ref),
            "body": _wrap(booking, [""])},
           {"key": "confirm", "label": "Confirmação da reserva", "subject": t["confirm_subject"].format(ref=ref),
            "body": _wrap(booking, _confirmation(booking))}]
    for link in booking.payment_links.all():
        if link.is_open:
            pt = payments.texts(link)
            out.append({"key": f"pay-{link.pk}",
                        "label": f"Link de pagamento — R$ {link.amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                        "subject": f"{pt['title']} — {ref}", "body": payments.message(link, request)})
    if vouchers.is_available(booking) and not vouchers.missing_for_voucher(booking):
        vt = vouchers.client_texts(booking)
        out.append({"key": "voucher", "label": "Voucher da viagem", "subject": vt["subject"].format(ref=ref),
                    "body": vouchers.client_message(booking, request)})
    if receipts.is_available(booking):
        rt = receipts.TEXTS[receipts._lang(booking)]
        out.append({"key": "receipt", "label": "Recibo do sinal", "subject": rt["subject"].format(ref=ref),
                    "body": receipts.message(booking, request)})
    return out


def send(booking, to, subject, body, user=None):
    """Sends the e-mail and records it on the booking. Returns (SentEmail, error text or "")."""
    from .models import SentEmail

    to, subject, body = (to or "").strip(), one_line(subject, 200), (body or "").strip()
    try:
        validate_email(to)
    except Exception:
        return None, "E-mail do destinatário inválido."
    if not subject or not body:
        return None, "Preencha o assunto e a mensagem."
    if not email_configured():
        return None, "O envio de e-mails não está configurado no servidor (RESEND_API_KEY)."
    site = SiteSettings.load()
    message = EmailMessage(subject=subject, body=body, from_email=settings.DEFAULT_FROM_EMAIL, to=[to],
                           reply_to=[site.email] if site.email else None)
    error = ""
    try:
        message.send()
    except Exception:
        logger.exception("Could not send the e-mail for %s", booking.reference)
        error = "Não foi possível enviar o e-mail agora. Tente de novo em alguns minutos."
    sent = SentEmail.objects.create(booking=booking, to=to, subject=subject, body=body, ok=not error,
                                    sent_by=getattr(user, "username", "")[:150])
    return sent, error

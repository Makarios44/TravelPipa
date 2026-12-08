"""Deposit receipt ("Recibo"): issued by the owner as a person (name + masked CPF) while there is no CNPJ.

It covers only the deposit the agency received; the rest is paid on the day straight to the partner.
"""
import logging
import re
from urllib.parse import quote

from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils import timezone

from core.models import SiteSettings

from .models import BookingRequest
from .notifications import email_configured, one_line
from .voucher import _absolute, _brl, _title

logger = logging.getLogger(__name__)

TEXTS = {
    "pt-br": {
        "title": "Recibo", "booking": "Reserva", "service": "Serviço", "date": "Data do serviço",
        "people": "Pessoas", "received": "Valor recebido (sinal)", "balance": "Restante, pago no dia",
        "body": "Recebi de {name} a quantia de {amount}, referente ao sinal da reserva {ref}.",
        "rest": "O restante ({due}) é pago no dia diretamente ao {staff} parceiro, que presta o serviço.",
        "paid": "Serviço pago integralmente.",
        "role": "TravelPipa · intermediação de passeios e transfers em Pipa/RN",
        "issued": "{city}, {date}", "cpf": "CPF", "print": "Imprimir ou salvar em PDF",
        "staff": {"driver": "motorista", "guide": "guia"},
        "hello": "Olá, {name}!", "msg": "Segue o recibo do sinal da sua reserva {ref}:", "bye": "Obrigado! Equipe TravelPipa",
        "subject": "Recibo do sinal — reserva {ref}",
    },
    "en": {
        "title": "Receipt", "booking": "Booking", "service": "Service", "date": "Service date",
        "people": "People", "received": "Amount received (deposit)", "balance": "Balance, paid on the day",
        "body": "I received from {name} the amount of {amount} as the deposit for booking {ref}.",
        "rest": "The balance ({due}) is paid on the day directly to the partner {staff}, who provides the service.",
        "paid": "Service paid in full.",
        "role": "TravelPipa · tours and transfers booking agent in Pipa, Brazil",
        "issued": "{city}, {date}", "cpf": "CPF (Brazilian tax ID)", "print": "Print or save as PDF",
        "staff": {"driver": "driver", "guide": "guide"},
        "hello": "Hi {name}!", "msg": "Here is the deposit receipt for your booking {ref}:", "bye": "Thank you! TravelPipa team",
        "subject": "Deposit receipt — booking {ref}",
    },
    "es": {
        "title": "Recibo", "booking": "Reserva", "service": "Servicio", "date": "Fecha del servicio",
        "people": "Personas", "received": "Importe recibido (seña)", "balance": "Resto, pagado el día",
        "body": "Recibí de {name} la cantidad de {amount}, correspondiente a la seña de la reserva {ref}.",
        "rest": "El resto ({due}) se paga el día directamente al {staff} asociado, que presta el servicio.",
        "paid": "Servicio pagado en su totalidad.",
        "role": "TravelPipa · intermediación de paseos y traslados en Pipa/RN",
        "issued": "{city}, {date}", "cpf": "CPF", "print": "Imprimir o guardar en PDF",
        "staff": {"driver": "conductor", "guide": "guía"},
        "hello": "¡Hola, {name}!", "msg": "Aquí está el recibo de la seña de tu reserva {ref}:", "bye": "¡Gracias! Equipo TravelPipa",
        "subject": "Recibo de la seña — reserva {ref}",
    },
}


def masked_cpf(cpf=None):
    """'123.456.789-09' → '***.456.789-**' (identifies the issuer without exposing the whole number)."""
    digits = re.sub(r"\D", "", cpf if cpf is not None else settings.RECEIPT_CPF)
    if len(digits) != 11:
        return ""
    return f"***.{digits[3:6]}.{digits[6:9]}-**"


def configured():
    return bool(settings.RECEIPT_NAME)


def is_available(booking):
    """A receipt exists once a deposit came in (Mercado Pago or typed in the panel)."""
    return (configured() and booking.deposit_paid > 0
            and booking.status not in (BookingRequest.Status.CANCELLED, BookingRequest.Status.REJECTED))


def receipt_date(booking):
    when = booking.paid_at if booking.payment_status == BookingRequest.PaymentStatus.PAID and booking.paid_at \
        else booking.deposit_received_at or booking.updated_at
    return timezone.localtime(when).date()


def _lang(booking):
    return booking.service_language if booking.service_language in TEXTS else "en"


def context(booking):
    lang = _lang(booking)
    t = TEXTS[lang]
    due = booking.amount_due
    staff = t["staff"]["driver" if booking.is_transfer else "guide"]
    fmt = "%d/%m/%Y" if lang != "en" else "%b %d, %Y"
    return {
        "t": t, "lang": lang, "booking": booking, "title": _title(booking, lang),
        "service_date": booking.preferred_date.strftime(fmt),
        "body": t["body"].format(name=booking.full_name, amount=_brl(booking.deposit_paid, lang), ref=booking.reference),
        "rest": t["rest"].format(due=_brl(due, lang), staff=staff) if due else t["paid"],
        "received": _brl(booking.deposit_paid, lang), "balance": _brl(due, lang) if due else "",
        "issuer": settings.RECEIPT_NAME, "cpf": masked_cpf(),
        "issued": t["issued"].format(city=settings.RECEIPT_CITY, date=receipt_date(booking).strftime(fmt)),
    }


def url(booking, request=None):
    return _absolute(reverse("receipt", args=[booking.uuid]), request)


def message(booking, request=None):
    t = TEXTS[_lang(booking)]
    first = booking.full_name.split()[0] if booking.full_name else ""
    return "\n".join([t["hello"].format(name=first), "", t["msg"].format(ref=booking.reference), url(booking, request),
                      "", t["bye"]])


def whatsapp_url(booking, request=None):
    if not booking.phone_digits:
        return ""
    return f"https://wa.me/{booking.phone_digits}?text={quote(message(booking, request))}"


def send_email(booking, request=None):
    """E-mail the receipt link. Returns an error text or ""."""
    if not booking.email:
        return "Esta reserva não tem e-mail do cliente: envie pelo WhatsApp."
    if not is_available(booking):
        return "O recibo só existe depois que o sinal é recebido."
    if not email_configured():
        return "O envio de e-mails não está configurado no servidor (RESEND_API_KEY)."
    site = SiteSettings.load()
    t = TEXTS[_lang(booking)]
    email = EmailMessage(subject=one_line(t["subject"].format(ref=booking.reference)), body=message(booking, request),
                         from_email=settings.DEFAULT_FROM_EMAIL, to=[booking.email],
                         reply_to=[site.email] if site.email else None)
    try:
        email.send()
    except Exception:
        logger.exception("Could not e-mail the receipt for %s", booking.reference)
        return "Não foi possível enviar o e-mail agora. Tente de novo em alguns minutos."
    return ""

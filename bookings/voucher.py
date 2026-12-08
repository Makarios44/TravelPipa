"""
Trip vouchers for confirmed bookings.

* Customer voucher (customer's language): trip, driver/car if known, deposit paid
  and what is left to pay on the day.
* Driver voucher (Portuguese): trip, customer contact, total, deposit already paid
  and the amount the driver collects.

Both are pages opened by an unguessable link (booking.uuid / booking.driver_token)
and stop working 30 days after the trip.
"""
import datetime
import logging
import uuid
from urllib.parse import quote

from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils import timezone, translation

from core.models import SiteSettings
from core.templatetags.travelpipa import money

from .legs import LegView
from .models import BookingRequest
from .notifications import email_configured, one_line
from .text import tidy_notes
from .wording import for_booking

logger = logging.getLogger(__name__)

VALID_DAYS_AFTER_TRIP = 30

CLIENT = {
    "pt-br": {
        "title_return": "Voucher da volta", "outbound": "Ida", "due_outbound": "A pagar na ida",
        "due_return": "A pagar na volta", "notes": "Observações",
        "title": "Voucher da viagem", "booking": "Reserva", "trip": "Viagem", "date": "Data",
        "return": "Volta", "time": "Horário", "from": "Embarque", "to": "Destino", "flight": "Voo",
        "people": "Pessoas", "name": "Nome", "driver": "Motorista", "car": "Carro", "plate": "Placa",
        "driver_soon": "Você recebe o nome do motorista, a placa e as fotos até 12 horas antes da viagem.",
        "total": "Valor total", "deposit": "Sinal pago", "paid_link": "Pago pelo link", "due": "Restante a pagar no dia",
        "due_how": "Pago direto ao motorista ou guia, por Pix ou dinheiro.",
        "paid_full": "Tudo pago.", "help": "Dúvidas ou imprevistos? Fale com a gente",
        "print": "Imprimir / salvar em PDF", "datefmt": "%d/%m/%Y", "round": "ida e volta",
        "subject": "Voucher da sua viagem — reserva {ref}",
        "hello": "Olá, {name}!", "msg": "Sua viagem está confirmada. Aqui está o seu voucher, com os dados da viagem e os valores:",
        "bye": "Qualquer dúvida, é só responder esta mensagem.", "sign": "Equipe TravelPipa",
    },
    "en": {
        "title_return": "Return trip voucher", "outbound": "Outbound", "due_outbound": "To pay on the outbound trip",
        "due_return": "To pay on the return trip", "notes": "Notes",
        "title": "Trip voucher", "booking": "Booking", "trip": "Trip", "date": "Date",
        "return": "Return", "time": "Time", "from": "Pick-up", "to": "Destination", "flight": "Flight",
        "people": "People", "name": "Name", "driver": "Driver", "car": "Car", "plate": "Plate",
        "driver_soon": "You will receive the driver's name, the plate and photos up to 12 hours before the trip.",
        "total": "Total price", "deposit": "Deposit paid", "paid_link": "Paid online", "due": "Left to pay on the day",
        "due_how": "Paid directly to the driver or guide, by Pix or in cash.",
        "paid_full": "Fully paid.", "help": "Questions or last-minute changes? Talk to us",
        "print": "Print / save as PDF", "datefmt": "%m/%d/%Y", "round": "round trip",
        "subject": "Your trip voucher — booking {ref}",
        "hello": "Hi {name}!", "msg": "Your trip is confirmed. Here is your voucher with the trip details and amounts:",
        "bye": "If you have any questions, just reply to this message.", "sign": "The TravelPipa team",
    },
    "es": {
        "title_return": "Voucher de la vuelta", "outbound": "Ida", "due_outbound": "A pagar en la ida",
        "due_return": "A pagar en la vuelta", "notes": "Observaciones",
        "title": "Voucher del viaje", "booking": "Reserva", "trip": "Viaje", "date": "Fecha",
        "return": "Vuelta", "time": "Hora", "from": "Recogida", "to": "Destino", "flight": "Vuelo",
        "people": "Personas", "name": "Nombre", "driver": "Conductor", "car": "Coche", "plate": "Matrícula",
        "driver_soon": "Recibirás el nombre del conductor, la matrícula y las fotos hasta 12 horas antes del viaje.",
        "total": "Precio total", "deposit": "Seña pagada", "paid_link": "Pagado por el enlace", "due": "Resta pagar el día del viaje",
        "due_how": "Se paga directamente al conductor o guía, con Pix o en efectivo.",
        "paid_full": "Todo pagado.", "help": "¿Dudas o imprevistos? Escríbenos",
        "print": "Imprimir / guardar en PDF", "datefmt": "%d/%m/%Y", "round": "ida y vuelta",
        "subject": "Voucher de tu viaje — reserva {ref}",
        "hello": "¡Hola, {name}!", "msg": "Tu viaje está confirmado. Aquí tienes tu voucher con los datos del viaje y los importes:",
        "bye": "Si tienes cualquier duda, responde a este mensaje.", "sign": "Equipo TravelPipa",
    },
}


GUIDE_SOON = {
    "pt-br": "Você recebe o nome e o contato do seu guia até 12 horas antes do passeio.",
    "en": "You will receive your guide's name and contact up to 12 hours before the tour.",
    "es": "Recibirás el nombre y el contacto de tu guía hasta 12 horas antes del paseo.",
}


MEETING = {"pt-br": "Encontro / busca", "en": "Meeting point / pick-up", "es": "Encuentro / recogida"}


def _texts_for(booking, lang):
    texts = CLIENT.get(lang, CLIENT["en"])
    if booking.is_transfer:
        return texts
    texts = for_booking(texts, booking, lang)
    texts["driver_soon"] = GUIDE_SOON.get(lang, GUIDE_SOON["en"])
    texts["from"] = MEETING.get(lang, MEETING["en"])
    return texts


def client_texts(booking):
    lang = booking.service_language if booking.service_language in CLIENT else "en"
    return _texts_for(booking, lang)


def trip_end(booking):
    return booking.return_date or booking.preferred_date


def is_available(booking):
    return (booking.status in (BookingRequest.Status.CONFIRMED, BookingRequest.Status.DONE)
            and timezone.localdate() <= trip_end(booking) + datetime.timedelta(days=VALID_DAYS_AFTER_TRIP))


def missing_for_voucher(booking, kind="ida"):
    """What the team still has to fill in before sending this leg's vouchers (empty list = ready)."""
    leg = LegView(booking, "volta" if kind == "volta" else ("ida" if booking.round_trip else "unica"))
    missing = []
    if booking.status not in (BookingRequest.Status.CONFIRMED, BookingRequest.Status.DONE):
        missing.append("marcar a reserva como Confirmada")
    if not leg.is_return and booking.total_price is None:
        missing.append("valor total")
    tour = not booking.is_transfer
    if not leg.time:
        missing.append("horário da volta" if leg.is_return else ("horário do passeio" if tour else "horário de saída"))
    if not leg.pickup:
        missing.append("local de busca da volta" if leg.is_return else ("local de encontro" if tour else "local de embarque"))
    return missing


def leg_for(booking, kind):
    if kind == "volta" and booking.round_trip and booking.return_date:
        return LegView(booking, "volta")
    return LegView(booking, "ida" if booking.round_trip and booking.return_date else "unica")


def ensure_driver_token(booking, kind="ida"):
    field = "return_driver_token" if kind == "volta" else "driver_token"
    if not getattr(booking, field):
        setattr(booking, field, uuid.uuid4())
        booking.save(update_fields=[field])
    return getattr(booking, field)


def _absolute(path, request=None):
    if settings.SITE_URL:
        return settings.SITE_URL.rstrip("/") + path
    return request.build_absolute_uri(path) if request else path


def client_url(booking, request=None, kind="ida"):
    path = reverse("voucher", args=[booking.uuid]) + ("?trecho=volta" if kind == "volta" else "")
    return _absolute(path, request)


def driver_url(booking, request=None, kind="ida"):
    return _absolute(reverse("driver_voucher", args=[ensure_driver_token(booking, kind)]), request)


def _title(booking, lang):
    exp = booking.experience
    if not exp:
        return booking.experience_title
    field = {"pt-br": "title_pt", "es": "title_es"}.get(lang, "title_en")
    return getattr(exp, field, "") or exp.title_en or booking.experience_title


def _brl(value, lang):
    with translation.override(lang):
        return money(value, "BRL")


def _money_rows(booking, leg, lang, t, driver=False):
    """[(label, value, strong)] for the money block of this leg's voucher."""
    rows = []
    if leg.is_return:
        if leg.collect:
            rows.append(("Cobrar do cliente na volta" if driver else t["due_return"], _brl(leg.collect, lang), True))
        return rows
    if booking.total_price is None:
        return rows
    rows += [(t["total"], _brl(booking.total_price, lang), False),
             ("Sinal já pago" if driver else t["deposit"], "− " + _brl(booking.deposit_paid, lang), False)]
    if booking.links_paid:
        rows.append(("Pago pelo link" if driver else t["paid_link"], "− " + _brl(booking.links_paid, lang), False))
    if leg.kind == "ida" and booking.return_collect:
        rows.append(("Cobrar do cliente na ida" if driver else t["due_outbound"], _brl(leg.collect, lang), True))
        if not driver:
            rows.append((t["due_return"], _brl(booking.return_collect, lang), False))
    else:
        rows.append(("Cobrar do cliente no dia" if driver else t["due"],
                     _brl(booking.amount_due or 0, lang), True))
    return rows


def _context(booking, leg, lang, t, driver):
    datefmt = "%d/%m/%Y" if driver else t["datefmt"]
    rows = _money_rows(booking, leg, lang, t, driver)
    return {
        "t": t, "lang": lang, "booking": booking, "leg": leg, "trip_title": leg.title(_title(booking, lang)),
        "date": leg.date.strftime(datefmt) if leg.date else "",
        "leg_label": (t["return"] if leg.is_return else t["outbound"]) if leg.kind != "unica" else "",
        "money_rows": rows,
        "nothing_to_pay": leg.is_return and not rows,
        "paid_full": not leg.is_return and booking.amount_due == 0 and booking.total_price is not None,
    }


def client_context(booking, kind="ida"):
    lang = booking.service_language if booking.service_language in CLIENT else "en"
    return _context(booking, leg_for(booking, kind), lang, _texts_for(booking, lang), driver=False)


def driver_context(booking, kind="ida"):
    ctx = _context(booking, leg_for(booking, kind), "pt-br", _texts_for(booking, "pt-br"), driver=True)
    ctx["customer_whatsapp"] = f"https://wa.me/{booking.phone_digits}" if booking.phone_digits else ""
    return ctx


def _summary_lines(booking, kind="ida"):
    ctx, t = client_context(booking, kind), client_texts(booking)
    leg = ctx["leg"]
    head = f"{t['date']}: {ctx['date']}" + (f" {leg.time:%H:%M}" if leg.time else "")
    if ctx["leg_label"]:
        head = f"{ctx['leg_label']} — {head}"
    lines = [f"{t['booking']}: {booking.reference}", f"{t['trip']}: {ctx['trip_title']}", head]
    if leg.pickup:
        lines.append(f"{t['from']}: {leg.pickup}")
    if leg.dropoff:
        lines.append(f"{t['to']}: {leg.dropoff}")
    if leg.flight:
        lines.append(f"{t['flight']}: {leg.flight}")
    if leg.has_driver:
        plate = f" · {t['plate']} {leg.vehicle_plate}" if leg.vehicle_plate else ""
        lines.append(f"{t['driver']}: {leg.driver_name}{plate}")
    lines += [f"{label}: {value}" for label, value, _strong in ctx["money_rows"]]
    if ctx["money_rows"] and not leg.is_return and not ctx["paid_full"]:
        lines.append(t["due_how"])
    return lines


def client_message(booking, request=None, kind="ida"):
    t = client_texts(booking)
    first = booking.full_name.split()[0] if booking.full_name else ""
    title = t["title_return"] if kind == "volta" else t["title"]
    return "\n".join([t["hello"].format(name=first), "", t["msg"], "", *_summary_lines(booking, kind), "",
                      f"{title}: {client_url(booking, request, kind)}", "", t["bye"]])


def driver_message(booking, request=None, kind="ida"):
    ctx = driver_context(booking, kind)
    leg = ctx["leg"]
    first = leg.driver_name.split()[0] if leg.driver_name else booking.staff_word
    what = {"volta": "a VOLTA de uma viagem", "ida": "a IDA de uma viagem"}.get(leg.kind, "uma viagem")
    lines = [f"Olá, {first}! Você tem {what} TravelPipa confirmada:", "",
             f"Reserva: {booking.reference}", f"Viagem: {ctx['trip_title']}",
             f"Data: {ctx['date']}" + (f" às {leg.time:%H:%M}" if leg.time else ""),
             f"Cliente: {booking.full_name} ({booking.people} pessoa{'s' if booking.people != 1 else ''})"]
    if leg.pickup:
        lines.append(f"{'Buscar em' if booking.is_transfer else 'Encontro / busca'}: {leg.pickup}")
    if leg.dropoff:
        lines.append(f"Levar para: {leg.dropoff}")
    if leg.flight:
        lines.append(f"Voo: {leg.flight}")
    if leg.notes:
        lines.append(f"Observações: {tidy_notes(leg.notes)}")
    if ctx["money_rows"]:
        lines.append("")
        lines += [f"{label.upper() if strong else label}: {value}" for label, value, strong in ctx["money_rows"]]
    elif leg.is_return:
        lines += ["", "Nada a cobrar nesta viagem."]
    lines += ["", f"Voucher completo: {driver_url(booking, request, kind)}"]
    return "\n".join(lines)


def client_whatsapp_url(booking, request=None, kind="ida"):
    if not booking.phone_digits:
        return ""
    return f"https://wa.me/{booking.phone_digits}?text={quote(client_message(booking, request, kind))}"


def driver_whatsapp_url(booking, request=None, kind="ida"):
    digits = "".join(ch for ch in leg_for(booking, kind).driver_phone if ch.isdigit())
    if not digits:
        return ""
    if len(digits) in (10, 11):  # Brazilian number typed without the country code
        digits = "55" + digits
    return f"https://wa.me/{digits}?text={quote(driver_message(booking, request, kind))}"


def send_client_email(booking, request=None, kind="ida"):
    """E-mail the voucher link to the customer. Returns an error text or ""."""
    if not booking.email:
        return "Esta reserva não tem e-mail do cliente: envie pelo WhatsApp."
    missing = missing_for_voucher(booking, kind)
    if missing:
        return "Antes de enviar, preencha: " + ", ".join(missing) + "."
    if not email_configured():
        return "O envio de e-mails não está configurado no servidor (RESEND_API_KEY)."
    site = SiteSettings.load()
    t = client_texts(booking)
    subject = t["subject"].format(ref=booking.reference) + (f" — {t['return']}" if kind == "volta" else "")
    message = EmailMessage(subject=one_line(subject),
                           body=client_message(booking, request, kind) + f"\n\n{t['sign']}",
                           from_email=settings.DEFAULT_FROM_EMAIL, to=[booking.email],
                           reply_to=[site.email] if site.email else None)
    try:
        message.send()
    except Exception:
        logger.exception("Could not e-mail the voucher for %s", booking.reference)
        return "Não foi possível enviar o e-mail agora. Tente de novo em alguns minutos."
    return ""

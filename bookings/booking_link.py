"""Booking links: the team agrees service, date and price on WhatsApp, sends a link, and the customer
fills in their details and pays the deposit. The booking lands in the panel already confirmed."""
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.urls import reverse
from django.utils import timezone, translation

from core.forms import ConsentField, StyledFormMixin

from .models import BookingRequest
from .voucher import _absolute, _brl

TEXTS = {
    "pt-br": {
        "title": "Confirme a sua reserva", "intro": "Combinamos os detalhes pelo WhatsApp. Confira e preencha os seus dados.",
        "service": "Serviço", "date": "Data", "return": "Volta", "people": "Pessoas", "children": "crianças",
        "with_transport": "buscando no seu hotel", "total": "Valor total", "deposit": "Sinal agora, por Pix",
        "due": "Restante, pago no dia ao motorista ou guia", "no_deposit": "Nada a pagar agora: o valor é pago no dia.",
        "your_details": "Seus dados", "name": "Nome completo", "phone": "WhatsApp", "email": "E-mail (opcional)",
        "pickup": "Onde buscamos você (hotel, pousada ou endereço)", "pickup_tour": "Hotel, pousada ou ponto de encontro",
        "dropoff": "Destino (hotel, pousada ou endereço)", "flight": "Número do voo (opcional)",
        "notes": "Observações (opcional)", "submit_pay": "Confirmar e pagar o sinal", "submit": "Confirmar reserva",
        "after": "Depois de confirmar, você paga o sinal por Pix e a sua data fica garantida.",
        "used": "Esta reserva já foi confirmada.", "see_deposit": "Ver o pagamento do sinal",
        "expired": "Este link expirou. Fale com a gente no WhatsApp para gerar outro.",
        "msg": "Olá{name}! Segue o link para confirmar a sua reserva de {title} em {date} ({total}). "
               "É só preencher os seus dados{pay}: {url}",
        "msg_pay": " e pagar o sinal de {deposit} por Pix",
    },
    "en": {
        "title": "Confirm your booking", "intro": "We agreed the details on WhatsApp. Check them and fill in your details.",
        "service": "Service", "date": "Date", "return": "Return", "people": "People", "children": "children",
        "with_transport": "pick-up at your hotel", "total": "Total", "deposit": "Deposit now, by Pix",
        "due": "Balance, paid on the day to the driver or guide", "no_deposit": "Nothing to pay now: you pay on the day.",
        "your_details": "Your details", "name": "Full name", "phone": "WhatsApp", "email": "E-mail (optional)",
        "pickup": "Where we pick you up (hotel, guesthouse or address)", "pickup_tour": "Hotel, guesthouse or meeting point",
        "dropoff": "Destination (hotel, guesthouse or address)", "flight": "Flight number (optional)",
        "notes": "Notes (optional)", "submit_pay": "Confirm and pay the deposit", "submit": "Confirm booking",
        "after": "After you confirm, you pay the deposit by Pix and your date is secured.",
        "used": "This booking has already been confirmed.", "see_deposit": "See the deposit payment",
        "expired": "This link has expired. Message us on WhatsApp for a new one.",
        "msg": "Hi{name}! Here is the link to confirm your booking of {title} on {date} ({total}). "
               "Just fill in your details{pay}: {url}",
        "msg_pay": " and pay the {deposit} deposit by Pix",
    },
    "es": {
        "title": "Confirma tu reserva", "intro": "Acordamos los detalles por WhatsApp. Revísalos y completa tus datos.",
        "service": "Servicio", "date": "Fecha", "return": "Vuelta", "people": "Personas", "children": "niños",
        "with_transport": "recogida en tu hotel", "total": "Total", "deposit": "Seña ahora, por Pix",
        "due": "Resto, pagado el día al conductor o guía", "no_deposit": "Nada que pagar ahora: se paga el día.",
        "your_details": "Tus datos", "name": "Nombre completo", "phone": "WhatsApp", "email": "E-mail (opcional)",
        "pickup": "Dónde te recogemos (hotel, posada o dirección)", "pickup_tour": "Hotel, posada o punto de encuentro",
        "dropoff": "Destino (hotel, posada o dirección)", "flight": "Número de vuelo (opcional)",
        "notes": "Observaciones (opcional)", "submit_pay": "Confirmar y pagar la seña", "submit": "Confirmar reserva",
        "after": "Después de confirmar, pagas la seña por Pix y tu fecha queda garantizada.",
        "used": "Esta reserva ya fue confirmada.", "see_deposit": "Ver el pago de la seña",
        "expired": "Este enlace expiró. Escríbenos por WhatsApp para generar otro.",
        "msg": "¡Hola{name}! Aquí está el enlace para confirmar tu reserva de {title} el {date} ({total}). "
               "Solo completa tus datos{pay}: {url}",
        "msg_pay": " y paga la seña de {deposit} por Pix",
    },
}


def texts(link):
    return TEXTS.get(link.service_language, TEXTS["en"])


def title_for(link):
    exp = link.experience
    if not exp:
        return link.experience_title
    field = {"pt-br": "title_pt", "es": "title_es"}.get(link.service_language, "title_en")
    return getattr(exp, field, "") or exp.title_en


def date_text(link, value):
    return value.strftime("%b %d, %Y" if link.service_language == "en" else "%d/%m/%Y")


def payments_on():
    from . import mercadopago
    return mercadopago.configured()


def url(link, request=None):
    with translation.override(link.service_language):
        path = reverse("bookings:link", args=[link.token])
    return _absolute(path, request)


def message(link, request=None):
    t, lang = texts(link), link.service_language
    first = f" {link.full_name.split()[0]}" if link.full_name.strip() else ""
    deposit = link.deposit if payments_on() else None
    pay = t["msg_pay"].format(deposit=_brl(deposit, lang)) if deposit else ""
    return t["msg"].format(name=first, title=title_for(link), date=date_text(link, link.preferred_date),
                           total=_brl(link.total_price, lang), pay=pay, url=url(link, request))


def whatsapp_url(link, request=None):
    text = quote(message(link, request))
    return f"https://wa.me/{link.phone_digits}?text={text}" if link.phone_digits else f"https://wa.me/?text={text}"


class LinkDetailsForm(StyledFormMixin, forms.Form):
    """What the customer fills in on the link page."""

    full_name = forms.CharField(max_length=120)
    phone = forms.CharField(max_length=40)
    email = forms.EmailField(required=False)
    pickup_place = forms.CharField(max_length=150)
    dropoff_place = forms.CharField(max_length=150, required=False)
    flight_number = forms.CharField(max_length=20, required=False)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    consent = ConsentField()

    def __init__(self, *args, link=None, **kwargs):
        super().__init__(*args, **kwargs)
        t = texts(link)
        labels = {"full_name": t["name"], "phone": t["phone"], "email": t["email"], "dropoff_place": t["dropoff"],
                  "flight_number": t["flight"], "notes": t["notes"],
                  "pickup_place": t["pickup"] if link.is_transfer else t["pickup_tour"]}
        for name, label in labels.items():
            self.fields[name].label = label
        if not link.is_transfer:
            del self.fields["dropoff_place"], self.fields["flight_number"]
        self.fields["full_name"].widget.attrs["autocomplete"] = "name"
        self.fields["phone"].widget.attrs.update({"autocomplete": "tel", "inputmode": "tel"})
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.apply_styles()


def create_booking(link, data):
    """The confirmed booking made from a filled-in link."""
    deposit = link.deposit if payments_on() else None
    booking = BookingRequest.objects.create(
        experience=link.experience, experience_title=link.experience_title or (link.experience.title_en if link.experience else ""),
        service_language=link.service_language, source=link.source, status=BookingRequest.Status.CONFIRMED,
        preferred_date=link.preferred_date, pickup_time=link.pickup_time,
        round_trip=link.round_trip, return_date=link.return_date if link.round_trip else None,
        return_time=link.return_time if link.round_trip else None,
        people=link.people, children_ages=link.children_ages, with_transport=link.with_transport,
        total_price=link.total_price, quoted_total=link.total_price, deposit_amount=deposit,
        quote_summary=f"Valor combinado pelo link de reserva: R$ {link.total_price:.2f}".replace(".", ","),
        full_name=data["full_name"].strip(), phone=data["phone"].strip(), email=data.get("email", ""),
        pickup_place=data["pickup_place"].strip(), dropoff_place=data.get("dropoff_place", "").strip(),
        flight_number=data.get("flight_number", "").strip(), notes=data.get("notes", "").strip(),
        consent_at=timezone.now(),
    )
    link.booking = booking
    link.save(update_fields=["booking"])
    return booking

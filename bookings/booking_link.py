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
        "trip_type": "Tipo de transfer", "one_way": "Só ida", "both_ways": "Ida e volta",
        "route": "Trajeto", "stay": "Onde você vai ficar", "hotel": "Nome do hotel ou pousada",
        "hotel_address": "Endereço do hotel", "hotel_tour": "Hotel, pousada ou ponto de encontro",
        "address_tour": "Endereço (opcional)", "from_place": "Endereço de busca (hotel ou casa)",
        "to_place": "Endereço de destino (hotel ou casa)", "time_arrival": "Horário de chegada do voo",
        "time_departure": "Horário de partida do voo", "time_road": "Horário de saída",
        "luggage": "Quantas malas (opcional)", "child_seat": "Preciso de cadeirinha para criança",
        "bags": "Malas", "seat": "Cadeirinha de criança: sim",
        "title": "Confirme a sua reserva", "intro": "Combinamos os detalhes pelo WhatsApp. Confira e preencha os seus dados.",
        "service": "Serviço", "date": "Data", "return": "Volta", "people": "Pessoas", "children": "crianças",
        "with_transport": "buscando no seu hotel", "total": "Valor total", "deposit": "Sinal agora, por Pix",
        "due": "Restante, pago no dia ao motorista ou guia", "no_deposit": "Nada a pagar agora: o valor é pago no dia.",
        "your_details": "Seus dados", "name": "Nome completo", "phone": "WhatsApp", "email": "E-mail (opcional)",
        "pickup": "Onde buscamos você (hotel, pousada ou endereço)", "pickup_tour": "Hotel, pousada ou ponto de encontro",
        "dropoff": "Destino (hotel, pousada ou endereço)", "flight": "Código do voo (ex.: G3 1234)", "return_flight": "Código do voo da volta (ex.: G3 1235)",
        "notes": "Observações (opcional)", "submit_pay": "Confirmar e pagar o sinal", "submit": "Confirmar reserva",
        "after": "Depois de confirmar, você paga o sinal por Pix e a sua data fica garantida.",
        "used": "Esta reserva já foi confirmada.", "see_deposit": "Ver o pagamento do sinal",
        "expired": "Este link expirou. Fale com a gente no WhatsApp para gerar outro.",
        "msg": "Olá{name}! Segue o link para confirmar a sua reserva de {title} ({total}). "
               "É só escolher a data, preencher os seus dados{pay}: {url}",
        "msg_pay": " e pagar o sinal{deposit} por Pix",
        "trip": "Sua viagem", "when": "Data", "time": "Horário (opcional)", "time_transfer": "Horário de saída ou de chegada do voo",
        "people_q": "Quantas pessoas (com crianças)", "round_trip": "Ida e volta", "return_date": "Data da volta",
        "return_time": "Horário da volta (opcional)", "past": "Escolha uma data a partir de hoje.",
        "return_needed": "Informe a data da volta.", "return_before": "A volta precisa ser depois da ida.",
    },
    "en": {
        "trip_type": "Transfer type", "one_way": "One way", "both_ways": "Round trip",
        "route": "Route", "stay": "Where you are staying", "hotel": "Hotel or guesthouse name",
        "hotel_address": "Hotel address", "hotel_tour": "Hotel, guesthouse or meeting point",
        "address_tour": "Address (optional)", "from_place": "Pick-up address (hotel or house)",
        "to_place": "Destination address (hotel or house)", "time_arrival": "Flight arrival time",
        "time_departure": "Flight departure time", "time_road": "Departure time",
        "luggage": "How many bags (optional)", "child_seat": "I need a child car seat",
        "bags": "Bags", "seat": "Child car seat: yes",
        "title": "Confirm your booking", "intro": "We agreed the details on WhatsApp. Check them and fill in your details.",
        "service": "Service", "date": "Date", "return": "Return", "people": "People", "children": "children",
        "with_transport": "pick-up at your hotel", "total": "Total", "deposit": "Deposit now, by Pix",
        "due": "Balance, paid on the day to the driver or guide", "no_deposit": "Nothing to pay now: you pay on the day.",
        "your_details": "Your details", "name": "Full name", "phone": "WhatsApp", "email": "E-mail (optional)",
        "pickup": "Where we pick you up (hotel, guesthouse or address)", "pickup_tour": "Hotel, guesthouse or meeting point",
        "dropoff": "Destination (hotel, guesthouse or address)", "flight": "Flight code (e.g. G3 1234)", "return_flight": "Return flight code (e.g. G3 1235)",
        "notes": "Notes (optional)", "submit_pay": "Confirm and pay the deposit", "submit": "Confirm booking",
        "after": "After you confirm, you pay the deposit by Pix and your date is secured.",
        "used": "This booking has already been confirmed.", "see_deposit": "See the deposit payment",
        "expired": "This link has expired. Message us on WhatsApp for a new one.",
        "msg": "Hi{name}! Here is the link to confirm your booking of {title} ({total}). "
               "Just pick the date, fill in your details{pay}: {url}",
        "msg_pay": " and pay the deposit{deposit} by Pix",
        "trip": "Your trip", "when": "Date", "time": "Time (optional)", "time_transfer": "Departure time or flight arrival",
        "people_q": "How many people (children included)", "round_trip": "Round trip", "return_date": "Return date",
        "return_time": "Return time (optional)", "past": "Pick a date from today on.",
        "return_needed": "Please tell us the return date.", "return_before": "The return must be after the outbound trip.",
    },
    "es": {
        "trip_type": "Tipo de traslado", "one_way": "Solo ida", "both_ways": "Ida y vuelta",
        "route": "Trayecto", "stay": "Dónde te alojas", "hotel": "Nombre del hotel o posada",
        "hotel_address": "Dirección del hotel", "hotel_tour": "Hotel, posada o punto de encuentro",
        "address_tour": "Dirección (opcional)", "from_place": "Dirección de recogida (hotel o casa)",
        "to_place": "Dirección de destino (hotel o casa)", "time_arrival": "Hora de llegada del vuelo",
        "time_departure": "Hora de salida del vuelo", "time_road": "Hora de salida",
        "luggage": "Cuántas maletas (opcional)", "child_seat": "Necesito silla de niño para el auto",
        "bags": "Maletas", "seat": "Silla de niño: sí",
        "title": "Confirma tu reserva", "intro": "Acordamos los detalles por WhatsApp. Revísalos y completa tus datos.",
        "service": "Servicio", "date": "Fecha", "return": "Vuelta", "people": "Personas", "children": "niños",
        "with_transport": "recogida en tu hotel", "total": "Total", "deposit": "Seña ahora, por Pix",
        "due": "Resto, pagado el día al conductor o guía", "no_deposit": "Nada que pagar ahora: se paga el día.",
        "your_details": "Tus datos", "name": "Nombre completo", "phone": "WhatsApp", "email": "E-mail (opcional)",
        "pickup": "Dónde te recogemos (hotel, posada o dirección)", "pickup_tour": "Hotel, posada o punto de encuentro",
        "dropoff": "Destino (hotel, posada o dirección)", "flight": "Código de vuelo (ej.: G3 1234)", "return_flight": "Código del vuelo de vuelta (ej.: G3 1235)",
        "notes": "Observaciones (opcional)", "submit_pay": "Confirmar y pagar la seña", "submit": "Confirmar reserva",
        "after": "Después de confirmar, pagas la seña por Pix y tu fecha queda garantizada.",
        "used": "Esta reserva ya fue confirmada.", "see_deposit": "Ver el pago de la seña",
        "expired": "Este enlace expiró. Escríbenos por WhatsApp para generar otro.",
        "msg": "¡Hola{name}! Aquí está el enlace para confirmar tu reserva de {title} ({total}). "
               "Solo elige la fecha, completa tus datos{pay}: {url}",
        "msg_pay": " y paga la seña{deposit} por Pix",
        "trip": "Tu viaje", "when": "Fecha", "time": "Hora (opcional)", "time_transfer": "Hora de salida o de llegada del vuelo",
        "people_q": "Cuántas personas (con niños)", "round_trip": "Ida y vuelta", "return_date": "Fecha de vuelta",
        "return_time": "Hora de vuelta (opcional)", "past": "Elige una fecha a partir de hoy.",
        "return_needed": "Indica la fecha de vuelta.", "return_before": "La vuelta debe ser después de la ida.",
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


AIRPORT_WORDS = ("aeroporto", "airport", "aeropuerto")


def route(link):
    """(a, b, airport_side) for a transfer titled 'A ↔ B' in the customer's language; None if not a route.
    airport_side is "a", "b" or "" (both ends are addresses, e.g. Pipa ↔ Ponta Negra)."""
    from .legs import ROUTE
    match = ROUTE.match(title_for(link) or "")
    if not link.is_transfer or not match:
        return None
    a, b = match.group("a").strip(), match.group("b").strip()
    side = "a" if any(w in a.lower() for w in AIRPORT_WORDS) else "b" if any(w in b.lower() for w in AIRPORT_WORDS) else ""
    return a, b, side


def payments_on():
    from . import mercadopago, stripe_pay
    return mercadopago.configured() or stripe_pay.configured()


def url(link, request=None):
    with translation.override(link.service_language):
        path = reverse("bookings:link", args=[link.token])
    return _absolute(path, request)


def message(link, request=None):
    t, lang = texts(link), link.service_language
    first = f" {link.full_name.split()[0]}" if link.full_name.strip() else ""
    pay = ""
    if payments_on() and link.deposit_amount != 0:
        # A fixed deposit is shown; one from the commission rule depends on the people the customer picks.
        fixed = link.deposit_amount or (link.deposit if fixed_deposit(link) else None)
        of = " of " if lang == "en" else " de "
        pay = t["msg_pay"].format(deposit=f"{of}{_brl(fixed, lang)}" if fixed else "")
    return t["msg"].format(name=first, title=title_for(link), total=_brl(link.total_price, lang), pay=pay,
                           url=url(link, request))


def fixed_deposit(link):
    """True when the deposit does not depend on what the customer picks (people, round trip)."""
    exp = link.experience
    if link.deposit_amount is not None or exp is None:
        return True
    if exp.commission_per_person is not None:
        return False
    if exp.commission_fixed is not None:
        return not (exp.is_transfer or exp.price_unit == "vehicle")
    return True  # 10% of the agreed total


def whatsapp_url(link, request=None):
    text = quote(message(link, request))
    return f"https://wa.me/{link.phone_digits}?text={text}" if link.phone_digits else f"https://wa.me/?text={text}"


class LinkDetailsForm(StyledFormMixin, forms.Form):
    """What the customer fills in on the link page. Transfers ask the route, the hotel and its address, the
    flight (arrival or departure time) and bags; tours ask the hotel or meeting point."""

    direction = forms.ChoiceField(widget=forms.RadioSelect)
    preferred_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    pickup_time = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    people = forms.IntegerField(min_value=1, max_value=60)
    flight_number = forms.CharField(max_length=20, required=False)
    round_trip = forms.ChoiceField(widget=forms.RadioSelect, initial="one", required=False)
    return_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    return_time = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    return_flight_number = forms.CharField(max_length=20, required=False)
    hotel_name = forms.CharField(max_length=80)
    hotel_address = forms.CharField(max_length=150)
    pickup_place = forms.CharField(max_length=150)
    dropoff_place = forms.CharField(max_length=150)
    luggage = forms.IntegerField(min_value=0, max_value=40, required=False)
    child_seat = forms.BooleanField(required=False)
    full_name = forms.CharField(max_length=120)
    phone = forms.CharField(max_length=40)
    email = forms.EmailField(required=False)
    notes = forms.CharField(max_length=1000, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    consent = ConsentField()

    def __init__(self, *args, link=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.link = link
        t = self.t = texts(link)
        self.route = route(link)
        labels = {"full_name": t["name"], "phone": t["phone"], "email": t["email"], "notes": t["notes"],
                  "preferred_date": t["when"], "people": t["people_q"], "flight_number": t["flight"],
                  "round_trip": t["trip_type"], "return_date": t["return_date"], "return_time": t["return_time"],
                  "return_flight_number": t["return_flight"], "hotel_name": t["hotel"],
                  "hotel_address": t["hotel_address"], "pickup_place": t["from_place"], "dropoff_place": t["to_place"],
                  "luggage": t["luggage"], "child_seat": t["child_seat"], "direction": t["route"],
                  "pickup_time": t["time"]}
        for name, label in labels.items():
            self.fields[name].label = label
        self.fields["round_trip"].choices = [("one", t["one_way"]), ("round", t["both_ways"])]
        drop = []
        if not link.is_transfer:
            # Tour: when, how many, where we meet.
            drop = ["direction", "flight_number", "round_trip", "return_date", "return_time", "return_flight_number",
                    "pickup_place", "dropoff_place", "luggage", "child_seat"]
            self.fields["hotel_name"].label = t["hotel_tour"]
            self.fields["hotel_address"].label = t["address_tour"]
            self.fields["hotel_address"].required = False
        elif self.route:
            a, b, side = self.route
            self.fields["direction"].choices = [("ab", f"{a} → {b}"), ("ba", f"{b} → {a}")]
            self.fields["direction"].initial = "ab"
            if side:
                # Airport transfer: the hotel is the other end; the time is the flight's.
                drop = ["pickup_place", "dropoff_place"]
                self.fields["pickup_time"].label = t["time_arrival"] if side == "a" else t["time_departure"]
                self.fields["pickup_time"].widget.attrs.update({"data-label-ab": t["time_arrival" if side == "a" else "time_departure"],
                                                                "data-label-ba": t["time_departure" if side == "a" else "time_arrival"]})
            else:
                # Between two addresses (e.g. Pipa ↔ Ponta Negra): pick-up and destination, no flight.
                drop = ["hotel_name", "hotel_address", "flight_number", "return_flight_number"]
                self.fields["pickup_time"].label = t["time_road"]
        else:
            # A transfer we can't read the route of: the plain pick-up / destination fields.
            drop = ["direction", "hotel_name", "hotel_address"]
            self.fields["pickup_time"].label = t["time_transfer"]
        for name in drop:
            del self.fields[name]
        today = timezone.localdate().isoformat()
        self.fields["preferred_date"].widget.attrs["min"] = today
        if "return_date" in self.fields:
            self.fields["return_date"].widget.attrs["min"] = today
        self.fields["people"].widget.attrs["inputmode"] = "numeric"
        if "luggage" in self.fields:
            self.fields["luggage"].widget.attrs["inputmode"] = "numeric"
        self.fields["full_name"].widget.attrs["autocomplete"] = "name"
        self.fields["phone"].widget.attrs.update({"autocomplete": "tel", "inputmode": "tel"})
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.apply_styles()

    def clean_preferred_date(self):
        value = self.cleaned_data["preferred_date"]
        if value < timezone.localdate():
            raise forms.ValidationError(self.t["past"])
        return value

    def clean_round_trip(self):
        return self.cleaned_data.get("round_trip") == "round"

    def clean(self):
        data = super().clean()
        if data.get("round_trip"):
            back, go = data.get("return_date"), data.get("preferred_date")
            if not back:
                self.add_error("return_date", self.t["return_needed"])
            elif go and back < go:
                self.add_error("return_date", self.t["return_before"])
        return data

    def places(self):
        """(pickup, dropoff) for the booking, from the route, the direction and the hotel."""
        data = self.cleaned_data
        hotel = " — ".join(x for x in (data.get("hotel_name", "").strip(), data.get("hotel_address", "").strip()) if x)
        if not self.link.is_transfer:
            return hotel, ""
        if self.route and "hotel_name" in self.fields:
            a, b, side = self.route
            ends = {"a": a, "b": b}
            start, end = ("a", "b") if data.get("direction") == "ab" else ("b", "a")
            return (ends[start] if start == side else hotel), (ends[end] if end == side else hotel)
        return data.get("pickup_place", "").strip(), data.get("dropoff_place", "").strip()

    def extra_notes(self):
        data, lines = self.cleaned_data, []
        if data.get("luggage") is not None:
            lines.append(f"{self.t['bags']}: {data['luggage']}")
        if data.get("child_seat"):
            lines.append(self.t["seat"])
        if data.get("notes", "").strip():
            lines.append(data["notes"].strip())
        return "\n".join(lines)


def create_booking(link, form):
    """The confirmed booking made from a filled-in link."""
    data = form.cleaned_data
    pickup, dropoff = form.places()
    round_trip = bool(data.get("round_trip"))
    deposit = link.deposit_for(data["people"], round_trip) if payments_on() else None
    booking = BookingRequest.objects.create(
        experience=link.experience, experience_title=link.experience_title or (link.experience.title_en if link.experience else ""),
        service_language=link.service_language, source=link.source, status=BookingRequest.Status.CONFIRMED,
        preferred_date=data["preferred_date"], pickup_time=data.get("pickup_time"),
        round_trip=round_trip, return_date=data.get("return_date") if round_trip else None,
        return_time=data.get("return_time") if round_trip else None,
        people=data["people"], children_ages=link.children_ages, with_transport=link.with_transport,
        total_price=link.total_price, quoted_total=link.total_price, deposit_amount=deposit,
        quote_summary=f"Valor combinado pelo link de reserva: R$ {link.total_price:.2f}".replace(".", ","),
        full_name=data["full_name"].strip(), phone=data["phone"].strip(), email=data.get("email", ""),
        pickup_place=pickup[:150], dropoff_place=dropoff[:150],
        flight_number=data.get("flight_number", "").strip(), notes=form.extra_notes(),
        return_flight_number=data.get("return_flight_number", "").strip() if round_trip else "",
        consent_at=timezone.now(),
    )
    link.booking = booking
    link.save(update_fields=["booking"])
    return booking


def deposit_table(link, max_people=20):
    """Deposit and balance for each number of people (and round trip), for the live amounts on the page."""
    lang = link.service_language
    table = {}
    for rt in ((False, True) if link.is_transfer else (False,)):
        for n in range(1, max_people + 1):
            dep = link.deposit_for(n, rt) if payments_on() else None
            table[f"{n}-{int(rt)}"] = {"dep": _brl(dep, lang) if dep else "",
                                       "due": _brl(max(link.total_price - (dep or 0), 0), lang)}
    return table

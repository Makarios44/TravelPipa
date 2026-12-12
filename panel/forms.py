"""Forms for the TravelPipa management panel."""
from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm

from bookings.models import BookingLink, BookingRequest
from core.i18n import SUFFIXES
from core.images import ALLOWED_EXTENSIONS, MAX_UPLOAD_MB, optimize_image_field
from core.models import SiteSettings, Testimonial
from tours.models import PriceSeason, Category, Experience, ExperienceImage

LANG_TABS = [("pt", "Português"), ("en", "Inglês"), ("es", "Espanhol")]


def style_widgets(form):
    """Bootstrap classes for every widget (switches for checkboxes)."""
    for name, field in form.fields.items():
        widget = field.widget
        if isinstance(widget, forms.HiddenInput):
            continue
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault("class", "form-check-input")
            widget.attrs.setdefault("role", "switch")
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault("class", "form-select")
        elif isinstance(widget, forms.FileInput):
            widget.attrs.setdefault("class", "form-control")
        else:
            widget.attrs.setdefault("class", "form-control")
        if isinstance(widget, forms.Textarea):
            widget.attrs.setdefault("rows", 4)
    for name in form.errors:
        if name in form.fields:
            widget = form.fields[name].widget
            widget.attrs["class"] = widget.attrs.get("class", "") + " is-invalid"


class PanelFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_widgets(self)

    def full_clean(self):
        super().full_clean()
        style_widgets(self)

    def fields_named(self, names):
        return [self[name] for name in names if name in self.fields]

    def lang_fields(self, bases, suffix):
        return self.fields_named([f"{base}_{suffix}" for base in bases])


# --------------------------------------------------------------------------
# Auth
# --------------------------------------------------------------------------
class PanelLoginForm(PanelFormMixin, AuthenticationForm):
    error_messages = {
        "invalid_login": "Usuário ou senha incorretos.",
        "inactive": "Este usuário está desativado.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Usuário"
        self.fields["password"].label = "Senha"
        self.fields["username"].widget.attrs.update({"autocomplete": "username", "autofocus": True})

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise forms.ValidationError("Este usuário não tem acesso ao painel.", code="no_access")


class PanelPasswordChangeForm(PanelFormMixin, PasswordChangeForm):
    pass


# --------------------------------------------------------------------------
# Experiences
# --------------------------------------------------------------------------
EXPERIENCE_TEXT_BASES = ["title", "summary", "description", "duration", "itinerary", "included",
                         "not_included", "important_info", "cancellation_policy"]
EXPERIENCE_SEO_BASES = ["meta_title", "meta_description"]
EXPERIENCE_STATUS = ["active", "featured", "tide_dependent", "cadastur_guide", "is_demo"]


class ExperienceForm(PanelFormMixin, forms.ModelForm):
    class Meta:
        model = Experience
        fields = (
            ["category", "slug", "order"] + EXPERIENCE_STATUS
            + ["price", "currency", "price_unit", "people_per_vehicle", "price_is_starting",
               "child_free_until_age", "child_half_until_age", "commission_per_person",
               "transport_extra_per_person", "commission_fixed"]
            + [f"{b}_{s}" for b in EXPERIENCE_TEXT_BASES + EXPERIENCE_SEO_BASES for s in SUFFIXES]
            + [f"{b}_{s}" for b in ("origin", "destination") for s in SUFFIXES]
            + ["transfer_type", "max_passengers", "transfer_rates", "group_from", "video", "video_poster"]
        )
        widgets = {
            **{f"{b}_{s}": forms.Textarea(attrs={"rows": 6 if b == "description" else 4})
               for b in ("description", "itinerary", "included", "not_included", "important_info",
                         "cancellation_policy") for s in SUFFIXES},
            "transfer_rates": forms.Textarea(attrs={"rows": 4, "placeholder": "3: 240 / 230\n4: 280 / 270\n5: 300 / 290",
                                                    "class": "font-monospace"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.order_by("order", "name_pt")
        self.fields["category"].label_from_instance = lambda c: c.name_pt or c.name_en
        self.fields["slug"].required = False

    def text_tabs(self):
        return [
            {"code": code, "label": label, "fields": self.lang_fields(EXPERIENCE_TEXT_BASES, code),
             "seo": self.lang_fields(EXPERIENCE_SEO_BASES, code),
             "transfer": self.lang_fields(["origin", "destination"], code)}
            for code, label in LANG_TABS
        ]


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """Several images in one field (pattern from the Django documentation)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={
            "accept": ",".join(f".{ext}" for ext in ALLOWED_EXTENSIONS), "class": "form-control"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        files = data if isinstance(data, (list, tuple)) else [data]
        files = [f for f in files if f]
        if not files:
            raise forms.ValidationError("Selecione pelo menos uma foto.")
        cleaned = []
        for upload in files:
            ext = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
            if ext not in ALLOWED_EXTENSIONS:
                raise forms.ValidationError(f"“{upload.name}”: use fotos JPG, PNG ou WEBP.")
            if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
                raise forms.ValidationError(f"“{upload.name}”: a foto deve ter no máximo {MAX_UPLOAD_MB} MB.")
            cleaned.append(single(upload, initial))
        return cleaned


class PhotoUploadForm(forms.Form):
    photos = MultipleImageField(label="Fotos")


class PhotoAltForm(PanelFormMixin, forms.ModelForm):
    class Meta:
        model = ExperienceImage
        fields = ["album", "alt_pt", "alt_en", "alt_es"]
        labels = {"album": "Álbum", "alt_pt": "Descrição (PT)", "alt_en": "Descrição (EN)",
                  "alt_es": "Descrição (ES)"}


# --------------------------------------------------------------------------
# Categories / testimonials / bookings / settings
# --------------------------------------------------------------------------
SEASON_GRID_ROWS = 15


class PriceSeasonForm(PanelFormMixin, forms.ModelForm):
    """Season form. Transfers get a grid like a spreadsheet: one row per number of people, with the price
    one way, each leg of a round trip and the number of cars (fields grid_ow_N, grid_rt_N, grid_cars_N).
    An empty row = quote by hand."""

    class Meta:
        model = PriceSeason
        fields = ["name", "experience", "start_date", "end_date", "price", "active"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def grid_size(self):
        current = self.instance.grid_max if self.instance and self.instance.pk else 0
        return max(SEASON_GRID_ROWS, current)

    def grid_rows(self):
        """Rows for the template: the values typed (on error) or saved."""
        rows = []
        for n in range(1, self.grid_size() + 1):
            if self.is_bound:
                ow, rt, cars = (self.data.get(f"grid_{k}_{n}", "") for k in ("ow", "rt", "cars"))
            else:
                cell = (self.instance.grid or {}).get(str(n), {}) if self.instance else {}
                ow, rt, cars = cell.get("ow", ""), cell.get("rt", ""), str(cell.get("cars", "1") or "1")
                ow, rt = (v[:-3] if str(v).endswith(".00") else v for v in (ow, rt))
            rows.append({"n": n, "ow": ow, "rt": rt, "cars": cars or "1",
                         "error": (self.grid_errors or {}).get(n)})
        return rows

    grid_errors = None

    @staticmethod
    def _money(text):
        from decimal import Decimal, InvalidOperation
        raw = (text or "").strip().replace("R$", "").strip()
        if not raw:
            return None
        if "," in raw:
            raw = raw.replace(".", "").replace(",", ".")
        try:
            value = Decimal(raw)
        except InvalidOperation:
            raise forms.ValidationError("valor inválido")
        if value < 0:
            raise forms.ValidationError("valor negativo")
        return value.quantize(Decimal("0.01"))

    def clean(self):
        data = super().clean()
        grid, errors = {}, {}
        for n in range(1, self.grid_size() + 1):
            try:
                ow = self._money(self.data.get(f"grid_ow_{n}"))
                rt = self._money(self.data.get(f"grid_rt_{n}"))
            except forms.ValidationError as e:
                errors[n] = e.messages[0]
                continue
            if ow is None and rt is None:
                continue
            if ow is None:
                errors[n] = "falta o valor de só ida"
                continue
            if rt is not None and rt > ow:
                errors[n] = "ida e volta (por trecho) maior que só ida"
                continue
            cars = 2 if self.data.get(f"grid_cars_{n}") == "2" else 1
            grid[str(n)] = {"ow": str(ow), "rt": str(rt if rt is not None else ow), "cars": cars}
        self.grid_errors = errors
        if errors:
            raise forms.ValidationError("Confira as linhas destacadas na tabela: " + "; ".join(
                f"{n} pessoa{'s' if n > 1 else ''}: {msg}" for n, msg in errors.items()))
        self.instance.grid = grid
        experience = data.get("experience")
        if experience is not None and experience.is_transfer and not grid and data.get("price") is None:
            raise forms.ValidationError("Preencha pelo menos uma linha da tabela.")
        return data


class CategoryForm(PanelFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name_pt", "name_en", "name_es", "description_pt", "description_en", "description_es",
                  "slug", "icon", "image", "is_transfer", "order", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False


class TestimonialForm(PanelFormMixin, forms.ModelForm):
    class Meta:
        model = Testimonial
        fields = ["author_name", "author_country", "experience", "rating", "source", "review_date",
                  "text_pt", "text_en", "text_es", "confirmed_real", "active", "order"]
        widgets = {"review_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["experience"].queryset = Experience.objects.order_by("title_pt", "title_en")
        self.fields["experience"].label_from_instance = lambda e: e.title_pt or e.title_en
        if self.instance.pk and self.instance.from_customer:
            # The customer's own words, rating and name are never edited by the team.
            for name in ("author_name", "rating", "text_pt", "text_en", "text_es", "source", "review_date",
                         "confirmed_real"):
                self.fields[name].disabled = True
                self.fields[name].help_text = "Escrito pelo cliente: não pode ser alterado."


PANEL_MAX_PEOPLE = 200


def fill_suggested_price(booking):
    """Total of a booking typed without a price: from the experience, people, children and trip."""
    exp = booking.experience
    if exp and booking.total_price is None:
        from tours.pricing import suggested_total
        from tours.transfer_pricing import quote, summary_pt
        is_round = bool(booking.round_trip and exp.is_transfer)
        total, detail = suggested_total(exp, booking.people, booking.children_list, is_round,
                                        booking.with_transport, day=booking.preferred_date)
        if booking.with_transport and exp.transport_extra_per_person:
            detail = f"buscando no hotel: {detail}"
        if total is not None:
            booking.total_price = booking.quoted_total = total
            q = quote(exp, booking.people, is_round, booking.preferred_date) if exp.is_transfer else None
            booking.quote_summary = (summary_pt(q, exp.currency) if q else "") or detail
    if exp:
        booking.experience_title = exp.title_en
    return booking


class ExtraServiceForm(forms.Form):
    """One more service (tour or transfer) of the same client, typed on the new-booking page.

    Not a PanelFormMixin: that styles widgets by reading form.errors in __init__, which would validate before
    the formset adds its DELETE field."""
    experience = forms.ModelChoiceField(
        Experience.objects.select_related("category").order_by("category__order", "order"),
        label="Serviço", required=False, empty_label="— outro serviço —")
    experience_title = forms.CharField(label="Ou descreva o serviço", max_length=200, required=False)
    preferred_date = forms.DateField(label="Data", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    pickup_time = forms.TimeField(label="Horário", required=False,
                                  widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    people = forms.IntegerField(label="Adultos", min_value=1, max_value=PANEL_MAX_PEOPLE, initial=2)
    children_ages = forms.CharField(label="Crianças (idades)", max_length=200, required=False,
                                    widget=forms.TextInput(attrs={"placeholder": "Ex.: 4, 10", "inputmode": "numeric"}))
    round_trip = forms.BooleanField(label="Ida e volta", required=False)
    return_date = forms.DateField(label="Data da volta", required=False,
                                  widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    return_time = forms.TimeField(label="Horário da volta", required=False,
                                  widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    pickup_place = forms.CharField(label="Buscar em / encontro", max_length=200, required=False)
    dropoff_place = forms.CharField(label="Levar para", max_length=200, required=False)
    flight_number = forms.CharField(label="Voo", max_length=20, required=False,
                                    widget=forms.TextInput(attrs={"placeholder": "Ex.: G3 1234"}))
    total_price = forms.DecimalField(label="Valor total (R$)", max_digits=10, decimal_places=2, min_value=0,
                                     required=False, help_text="Vazio = calculado pelo site.")
    deposit_received = forms.DecimalField(label="Sinal recebido (R$)", max_digits=10, decimal_places=2,
                                          min_value=0, required=False)
    driver_amount = forms.DecimalField(label="Parceiro (R$)", max_digits=10, decimal_places=2,
                                       min_value=0, required=False)
    notes = forms.CharField(label="Observações", max_length=1000, required=False,
                            widget=forms.Textarea(attrs={"rows": 2}))

    def full_clean(self):
        super().full_clean()
        style_widgets(self)  # Bootstrap classes, and red borders on the fields with errors

    def clean_children_ages(self):
        from tours.pricing import parse_ages
        try:
            ages = parse_ages(self.cleaned_data.get("children_ages"))
        except ValueError:
            raise forms.ValidationError("Use só as idades (0 a 17), separadas por vírgula. Ex.: 4, 10")
        return ", ".join(str(a) for a in ages)

    def clean(self):
        data = super().clean()
        exp = data.get("experience")
        if not exp and not (data.get("experience_title") or "").strip() and "experience" not in self.errors:
            self.add_error("experience", "Escolha o serviço ou descreva.")
        kids = len([a for a in (data.get("children_ages") or "").split(",") if a.strip()])
        if data.get("people") and data["people"] + kids > PANEL_MAX_PEOPLE:
            self.add_error("people", f"Máximo de {PANEL_MAX_PEOPLE} pessoas por serviço.")
        if exp and not exp.is_transfer:
            data["round_trip"], data["dropoff_place"], data["flight_number"] = False, "", ""
        if data.get("round_trip"):
            back, go = data.get("return_date"), data.get("preferred_date")
            if not back:
                self.add_error("return_date", "Informe a data da volta.")
            elif go and back < go:
                self.add_error("return_date", "A volta não pode ser antes da ida.")
        else:
            data["return_date"] = data["return_time"] = None
        total, driver, deposit = data.get("total_price"), data.get("driver_amount"), data.get("deposit_received")
        if total is not None and driver is not None and driver > total:
            self.add_error("driver_amount", "Não pode ser maior que o valor total.")
        if total is not None and deposit is not None and deposit > total:
            self.add_error("deposit_received", "Não pode ser maior que o valor total.")
        return data

    def build(self, client):
        """An unsaved booking for this service, with the client's data copied from the main booking."""
        d = self.cleaned_data
        kids = [a for a in (d.get("children_ages") or "").split(",") if a.strip()]
        booking = BookingRequest(
            parent=client.parent or client, source=client.source, status=client.status,
            full_name=client.full_name, phone=client.phone, email=client.email,
            service_language=client.service_language, consent_at=client.consent_at,
            experience=d.get("experience"), experience_title=(d.get("experience_title") or "").strip(),
            preferred_date=d["preferred_date"], pickup_time=d.get("pickup_time"),
            people=d["people"] + len(kids), children_ages=d.get("children_ages") or "",
            round_trip=bool(d.get("round_trip")), return_date=d.get("return_date"), return_time=d.get("return_time"),
            pickup_place=d.get("pickup_place") or "", dropoff_place=d.get("dropoff_place") or "",
            flight_number=(d.get("flight_number") or "").strip().upper(),
            total_price=d.get("total_price"), driver_amount=d.get("driver_amount"),
            deposit_received=d.get("deposit_received") or 0, notes=d.get("notes") or "")
        return fill_suggested_price(booking)


class _ExtraServiceFormSet(forms.BaseFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        for field in form.fields.values():  # unbound / empty forms are not cleaned: style them here
            w = field.widget
            if not isinstance(w, (forms.HiddenInput, forms.CheckboxInput)):
                w.attrs.setdefault("class", "form-select" if isinstance(w, forms.Select) else "form-control")
            elif isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "form-check-input")


ExtraServiceFormSet = forms.formset_factory(ExtraServiceForm, formset=_ExtraServiceFormSet, extra=0, can_delete=True,
                                            max_num=30, validate_max=True)


class ManualBookingForm(PanelFormMixin, forms.ModelForm):
    """A booking that came in outside the site (WhatsApp, Instagram, referral) or editing a booking's data."""
    class Meta:
        model = BookingRequest
        fields = ["source", "status", "experience", "experience_title", "full_name", "phone", "email",
                  "service_language", "people", "children_ages", "with_transport", "preferred_date", "pickup_time", "round_trip",
                  "return_date",
                  "return_time", "pickup_place", "dropoff_place", "flight_number", "total_price", "deposit_received",
                  "driver_amount", "notes", "internal_notes"]
        labels = {"experience": "Experiência", "experience_title": "Ou descreva o serviço",
                  "people": "Adultos", "children_ages": "Crianças (idades)",
                  "preferred_date": "Data (ou da ida)", "notes": "Observações do cliente",
                  "deposit_received": "Sinal já recebido (R$)", "total_price": "Valor total combinado (R$)",
                  "driver_amount": "Valor do motorista (R$)"}
        help_texts = {"experience_title": "Só se não for nenhuma experiência do site.",
                      "deposit_received": "Pix ou dinheiro que o cliente já pagou à agência.",
                      "total_price": "Calculado pela experiência, pessoas e idades das crianças. Pode alterar.",
                      "children_ages": "Uma idade por criança, separadas por vírgula. Ex.: 4, 10",
                      "round_trip": "Para transfers: marque e informe a data da volta."}
        widgets = {"preferred_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "return_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "pickup_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "return_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "notes": forms.Textarea(attrs={"rows": 2}), "internal_notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["experience"].queryset = Experience.objects.select_related("category").order_by(
            "category__order", "order")
        self.fields["experience"].required = False
        self.fields["experience"].empty_label = "— outro serviço —"
        if not self.instance.pk:
            self.initial.setdefault("source", BookingRequest.Source.WHATSAPP)
            self.initial.setdefault("status", BookingRequest.Status.CONFIRMED)
            self.initial.setdefault("service_language", BookingRequest.Language.PT)
            self.initial.setdefault("people", 2)
        elif self.instance.children_list:
            self.initial["people"] = max(self.instance.people - len(self.instance.children_list), 1)
        self.fields["children_ages"].widget.attrs.update({"placeholder": "Ex.: 4, 10", "inputmode": "numeric"})
        if self.instance.pk and self.instance.payment_status == BookingRequest.PaymentStatus.PAID:
            del self.fields["deposit_received"]  # paid through Mercado Pago

    def clean_children_ages(self):
        from tours.pricing import parse_ages
        try:
            ages = parse_ages(self.cleaned_data.get("children_ages"))
        except ValueError:
            raise forms.ValidationError("Use só as idades (0 a 17), separadas por vírgula. Ex.: 4, 10")
        self.ages = ages
        return ", ".join(str(a) for a in ages)

    def pricing_data(self):
        """Prices of each experience, for the live total on the page (see static/js/panel-booking.js)."""
        from tours.pricing import panel_payload
        return {str(exp.pk): panel_payload(exp) for exp in self.fields["experience"].queryset}

    def clean(self):
        data = super().clean()
        exp = data.get("experience")
        if not exp and not (data.get("experience_title") or "").strip():
            self.add_error("experience", "Escolha a experiência ou descreva o serviço.")
        if data.get("people"):
            data["people"] += len(getattr(self, "ages", []))  # "Adultos" on screen; people = everyone
            if data["people"] > PANEL_MAX_PEOPLE:
                self.add_error("people", f"Máximo de {PANEL_MAX_PEOPLE} pessoas por serviço.")
        if not (exp and exp.transport_extra_per_person):
            data["with_transport"] = False
        if exp and not exp.is_transfer:
            # Tours: no return leg, no flight and no drop-off.
            data["round_trip"] = False
            data["flight_number"] = data["dropoff_place"] = ""
        if data.get("round_trip"):
            back, go = data.get("return_date"), data.get("preferred_date")
            if not back:
                self.add_error("return_date", "Informe a data da volta.")
            elif go and back < go:
                self.add_error("return_date", "A volta não pode ser antes da ida.")
        else:
            data["return_date"], data["return_time"] = None, None
        total, deposit, driver = data.get("total_price"), data.get("deposit_received"), data.get("driver_amount")
        if total is not None:
            if deposit is not None and deposit > total:
                self.add_error("deposit_received", "O sinal não pode ser maior que o valor total.")
            if driver is not None and driver > total:
                self.add_error("driver_amount", "Esse valor não pode ser maior que o valor total.")
        return data

    def save(self, commit=True):
        booking = fill_suggested_price(super().save(commit=False))
        if commit:
            booking.save()
        return booking


class BookingUpdateForm(PanelFormMixin, forms.ModelForm):
    class Meta:
        model = BookingRequest
        fields = ["status", "deposit_amount", "internal_notes"]
        widgets = {"internal_notes": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [(value, label.split(" (")[0])
                                         for value, label in BookingRequest.Status.choices]
        self.fields["deposit_amount"].label = "Valor do sinal (R$)"
        self.fields["deposit_amount"].help_text = (
            "O cliente paga este valor por Pix pelo Mercado Pago. Vazio = sem cobrança online.")
        rule = self.instance.commission_by_rule if self.instance.pk else None
        if rule:
            if self.instance.total_price is not None:
                rule = min(rule, self.instance.total_price)
            self.fields["deposit_amount"].help_text += (
                f" Sua comissão neste serviço: R$ {rule:.2f}".replace(".", ",")
                + f" ({self.instance.commission_rule_text}) — é o sinal sugerido.")
            if self.instance.deposit_amount is None and self.instance.payment_status != BookingRequest.PaymentStatus.PAID:
                self.initial["deposit_amount"] = rule
        if self.instance.payment_status == BookingRequest.PaymentStatus.PAID:
            self.fields["deposit_amount"].disabled = True
            self.fields["deposit_amount"].help_text = "Sinal já pago: não pode ser alterado."

    def clean_deposit_amount(self):
        value = self.cleaned_data.get("deposit_amount")
        if value is not None and value < 1:
            raise forms.ValidationError("Use pelo menos R$ 1,00 ou deixe vazio.")
        return value

    def save(self, commit=True):
        booking = super().save(commit=False)
        if "deposit_amount" in self.changed_data:
            # The old Mercado Pago link carries the old amount: a new one is created on the next visit.
            booking.mp_preference_id = ""
            booking.mp_init_point = ""
            if booking.payment_status == BookingRequest.PaymentStatus.WAITING:
                booking.payment_status = BookingRequest.PaymentStatus.NONE
        if commit:
            booking.save()
        return booking


class ReturnLegForm(PanelFormMixin, forms.ModelForm):
    """The return trip of a round trip: its own pickup, flight, guest notes, driver and amount to collect."""
    class Meta:
        model = BookingRequest
        fields = ["return_time", "return_pickup_place", "return_dropoff_place", "return_flight_number",
                  "return_notes", "return_collect", "return_driver_name", "return_driver_phone",
                  "return_vehicle_model", "return_vehicle_plate"]
        widgets = {"return_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "return_notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, prefix="ret", **kwargs)
        b = self.instance
        if not b.return_pickup_place and b.dropoff_place:
            self.fields["return_pickup_place"].widget.attrs["placeholder"] = b.dropoff_place
        if not b.return_dropoff_place and b.pickup_place:
            self.fields["return_dropoff_place"].widget.attrs["placeholder"] = b.pickup_place
        if b.driver_name:
            self.fields["return_driver_name"].widget.attrs["placeholder"] = f"{b.driver_name} (mesmo da ida)"

    def clean_return_vehicle_plate(self):
        return "".join(self.cleaned_data.get("return_vehicle_plate", "").split()).upper()

    def clean(self):
        data = super().clean()
        collect, total = data.get("return_collect"), self.instance.total_price
        if collect is not None and total is not None and collect > total:
            self.add_error("return_collect", "Não pode ser maior que o valor total.")
        if data.get("return_driver_name") and not data.get("return_vehicle_plate"):
            self.add_error("return_vehicle_plate", "Informe a placa do carro da volta.")
        return data


class VoucherForm(PanelFormMixin, forms.ModelForm):
    """Trip details and amounts printed on the customer and driver vouchers."""
    class Meta:
        model = BookingRequest
        fields = ["pickup_time", "pickup_place", "dropoff_place", "flight_number",
                  "total_price", "deposit_received"]
        widgets = {"pickup_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, prefix="vch", **kwargs)
        booking = self.instance
        if not booking.is_transfer:
            # Tours: no destination and no flight, only where and when the guide meets the client.
            del self.fields["dropoff_place"], self.fields["flight_number"]
            self.fields["pickup_time"].label = "Horário do passeio"
            self.fields["pickup_place"].label = "Local de encontro / busca"
            self.fields["pickup_place"].help_text = "Ex.: Pousada Sol, Pipa — ou ponto de encontro do passeio"
        if booking.total_price is None and booking.quoted_total is not None:
            self.initial["total_price"] = booking.quoted_total
            self.fields["total_price"].help_text = "Sugerido pelo valor calculado na reserva; confira."
        if booking.payment_status == BookingRequest.PaymentStatus.PAID:
            del self.fields["deposit_received"]

    def clean(self):
        data = super().clean()
        total, deposit = data.get("total_price"), data.get("deposit_received")
        if total is not None and total < 0:
            self.add_error("total_price", "Valor inválido.")
        if deposit is not None and total is not None and deposit > total:
            self.add_error("deposit_received", "O sinal não pode ser maior que o valor total.")
        return data


class DriverForm(PanelFormMixin, forms.ModelForm):
    """Driver and car for one booking; sent to the customer by e-mail or WhatsApp."""
    class Meta:
        model = BookingRequest
        fields = ["driver_name", "vehicle_model", "vehicle_plate", "driver_phone", "vehicle_der",
                  "driver_photo", "vehicle_photo"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, prefix="drv", **kwargs)
        for name in ("driver_photo", "vehicle_photo"):
            self.fields[name].widget.attrs["accept"] = "image/*"
        if self.instance.pk and not self.instance.is_transfer:
            from bookings.wording import as_guide
            for field in self.fields.values():
                field.label = as_guide(str(field.label))
                if field.help_text:
                    field.help_text = as_guide(str(field.help_text))
            del self.fields["vehicle_der"]  # DER/RN is for transfers (passenger transport) only
            self.fields["vehicle_model"].label = "Veículo / embarcação (opcional)"
            self.fields["vehicle_plate"].label = "Placa (opcional)"

    def clean_vehicle_plate(self):
        plate = "".join(self.cleaned_data.get("vehicle_plate", "").split()).upper()
        if not plate and self.instance.is_transfer and self.cleaned_data.get("driver_name"):
            raise forms.ValidationError("Informe a placa do carro.")
        if plate and not (7 <= len(plate.replace("-", "")) <= 8 and plate.replace("-", "").isalnum()):
            raise forms.ValidationError("Placa inválida. Ex.: TOV8H80 ou ABC-1234.")
        return plate

    def save(self, commit=True):
        booking = super().save(commit=False)
        for name in ("driver_photo", "vehicle_photo"):
            if name in self.changed_data:
                optimize_image_field(getattr(booking, name))
        if commit:
            booking.save()
        return booking


SETTINGS_GROUPS = [
    ("Contato", ["whatsapp", "phone", "email", "address", "google_maps_url"]),
    ("Redes sociais", ["instagram", "facebook", "tiktok", "youtube", "tripadvisor"]),
    ("Imagens do site", ["hero_image", "about_image", "logo", "og_image"]),
    ("Google (avaliações)", ["google_place_id"]),
    ("Selos de confiança", ["trust_cadastur_guides", "trust_der_vehicles"]),
    ("Dados da empresa (aparecem no rodapé)", ["site_name", "company_legal_name", "company_document", "cadastur"]),
]
SETTINGS_TEXT_BASES = ["opening_hours", "about_intro", "about_body", "pipa_region", "default_cancellation"]
SETTINGS_LEGAL_BASES = ["privacy_policy", "terms"]


class SiteSettingsForm(PanelFormMixin, forms.ModelForm):
    class Meta:
        model = SiteSettings
        fields = ([name for _, names in SETTINGS_GROUPS for name in names]
                  + [f"{b}_{s}" for b in SETTINGS_TEXT_BASES + SETTINGS_LEGAL_BASES for s in SUFFIXES])
        widgets = {f"{b}_{s}": forms.Textarea(attrs={"rows": 8 if b in ("about_body", "privacy_policy", "terms") else 4})
                   for b in SETTINGS_TEXT_BASES[1:] + SETTINGS_LEGAL_BASES for s in SUFFIXES}

    def groups(self):
        return [(title, self.fields_named(names)) for title, names in SETTINGS_GROUPS]

    def text_tabs(self):
        return [{"code": code, "label": label, "fields": self.lang_fields(SETTINGS_TEXT_BASES, code),
                 "legal": self.lang_fields(SETTINGS_LEGAL_BASES, code)} for code, label in LANG_TABS]


class BookingLinkForm(PanelFormMixin, forms.ModelForm):
    """A booking agreed on WhatsApp: service, date and price; the customer fills in the rest from the link."""

    class Meta:
        model = BookingLink
        # The customer picks date, time, people, round trip and flight on the link page.
        fields = ["experience", "experience_title", "total_price", "deposit_amount", "full_name", "phone",
                  "service_language", "source", "message", "expires_on"]
        widgets = {"expires_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["experience"].queryset = Experience.objects.select_related("category").order_by(
            "category__order", "order")
        self.fields["experience"].empty_label = "— outro serviço —"
        self.fields["experience"].label_from_instance = lambda e: e.title_pt or e.title_en
        self.fields["experience"].required = False
        self.fields["deposit_amount"].help_text = (
            "Vazio = sua comissão no serviço, calculada pelas pessoas que o cliente escolher (ou 10% se não tiver "
            "comissão). 0 = sem pagamento online.")

    def clean(self):
        data = super().clean()
        if not data.get("experience") and not (data.get("experience_title") or "").strip():
            self.add_error("experience", "Escolha a experiência ou descreva o serviço.")
        total, deposit = data.get("total_price"), data.get("deposit_amount")
        if total is not None and total <= 0:
            self.add_error("total_price", "Digite o valor combinado.")
        if total is not None and deposit is not None and deposit > total:
            self.add_error("deposit_amount", "O sinal não pode ser maior que o valor total.")
        return data

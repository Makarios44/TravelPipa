import secrets
import uuid
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from core.models import IMAGE_VALIDATORS, TimeStampedModel

REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I to avoid confusion


def driver_upload_to(instance, filename):
    """Random names: these photos are only shared with the customer of the booking."""
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "jpg").lower()[:5]
    return f"drivers/{uuid.uuid4().hex}.{ext}"


def generate_reference():
    return "TP-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(7))


PAID_WITH_CHOICES = [("pix", "Pix (Mercado Pago)"), ("card", "Cartão (Stripe)")]


class BookingRequest(TimeStampedModel):
    """A booking *request*. It is never confirmed automatically and no payment is taken."""

    class Status(models.TextChoices):
        PENDING = "pending", "Nova — falta contato (New)"
        CONTACTED = "contacted", "Contatado (Contacted)"
        CONFIRMED = "confirmed", "Confirmada (Confirmed)"
        DONE = "done", "Concluída (Done)"
        REJECTED = "rejected", "Recusada (Rejected)"
        CANCELLED = "cancelled", "Cancelada (Cancelled)"

    class Source(models.TextChoices):
        SITE = "site", "Site"
        GOOGLE_ADS = "google_ads", "Google Ads"
        WHATSAPP = "whatsapp", "WhatsApp"
        INSTAGRAM = "instagram", "Instagram"
        REFERRAL = "referral", "Indicação"
        OTHER = "other", "Outro"

    class Language(models.TextChoices):
        EN = "en", "English"
        PT = "pt-br", "Português"
        ES = "es", "Español"

    uuid = models.UUIDField("identificador único", default=uuid.uuid4, unique=True, editable=False)
    source = models.CharField("origem", max_length=12, choices=Source.choices, default=Source.SITE, db_index=True)
    reference = models.CharField("código da solicitação", max_length=12, unique=True, editable=False)
    experience = models.ForeignKey("tours.Experience", verbose_name="experiência", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="booking_requests")
    experience_title = models.CharField("experiência (no momento do pedido)", max_length=150, blank=True,
                                        help_text="Guardado para manter o histórico se a experiência for excluída.")
    preferred_date = models.DateField("data do passeio / da ida")
    round_trip = models.BooleanField("ida e volta", default=False,
                                     help_text="Só para transfers: o cliente quer ida e volta.")
    return_date = models.DateField("data da volta", null=True, blank=True)
    quoted_total = models.DecimalField(
        "valor mostrado ao cliente", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Total calculado pelo site no momento da reserva (transfers com tabela de preços).")
    quote_summary = models.CharField("resumo do valor", max_length=200, blank=True,
                                     help_text="Ex.: 2 carros (3 + 3) · ida e volta · R$ 460 por trecho")

    # --- Deposit paid online (Mercado Pago Checkout Pro) --------------------------
    class PaymentStatus(models.TextChoices):
        NONE = "", "Sem cobrança online"
        WAITING = "waiting", "Link gerado — aguardando pagamento"
        IN_PROCESS = "in_process", "Pagamento em análise"
        PAID = "paid", "Sinal pago"
        REJECTED = "rejected", "Pagamento recusado"
        CANCELLED = "cancelled", "Pagamento cancelado"
        REFUNDED = "refunded", "Pagamento devolvido"

    deposit_amount = models.DecimalField(
        "valor do sinal", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Calculado pela sua comissão no serviço (ou 10% se a experiência não tem comissão). Pode ser ajustado antes de enviar o link.")
    payment_status = models.CharField("pagamento do sinal", max_length=12, choices=PaymentStatus.choices,
                                      blank=True, default=PaymentStatus.NONE, db_index=True)
    mp_preference_id = models.CharField("Mercado Pago — preferência", max_length=80, blank=True, editable=False)
    mp_init_point = models.URLField("Mercado Pago — link de pagamento", max_length=500, blank=True, editable=False)
    mp_payment_id = models.CharField("Mercado Pago — pagamento", max_length=40, blank=True, editable=False)
    stripe_session_id = models.CharField("Stripe — sessão de pagamento", max_length=255, blank=True, editable=False)
    paid_with = models.CharField("pago com", max_length=6, choices=PAID_WITH_CHOICES, blank=True, editable=False)
    paid_amount = models.DecimalField("valor pago", max_digits=10, decimal_places=2, null=True, blank=True,
                                      editable=False)
    paid_at = models.DateTimeField("sinal pago em", null=True, blank=True, editable=False)
    deposit_received_at = models.DateTimeField("sinal recebido em (fora do site)", null=True, blank=True,
                                               editable=False)
    # Driver and car, sent to the customer up to 12 hours before the trip.
    driver_name = models.CharField("nome do motorista", max_length=80, blank=True)
    driver_phone = models.CharField("WhatsApp do motorista", max_length=30, blank=True,
                                    help_text="Opcional. Só envie se o motorista concordar.")
    vehicle_model = models.CharField("carro (modelo e cor)", max_length=60, blank=True,
                                     help_text="Ex.: BYD Song Pro branco")
    vehicle_plate = models.CharField("placa", max_length=10, blank=True)
    vehicle_der = models.BooleanField("veículo cadastrado no DER/RN", default=False,
                                      help_text="Marque só se este carro tem o certificado do DER/RN. "
                                                "A mensagem ao cliente cita o DER/RN apenas quando marcado.")
    driver_photo = models.ImageField("foto do motorista", upload_to=driver_upload_to, blank=True,
                                     validators=IMAGE_VALIDATORS)
    vehicle_photo = models.ImageField("foto do carro", upload_to=driver_upload_to, blank=True,
                                      validators=IMAGE_VALIDATORS)
    driver_sent_at = models.DateTimeField("motorista enviado ao cliente em", null=True, blank=True,
                                          editable=False)
    # Trip details for the vouchers (customer and driver).
    pickup_time = models.TimeField("horário de saída", null=True, blank=True)
    pickup_place = models.CharField("local de embarque", max_length=150, blank=True,
                                    help_text="Ex.: Aeroporto de Natal — saída do desembarque")
    dropoff_place = models.CharField("destino", max_length=150, blank=True,
                                     help_text="Ex.: Pousada Xyz, Rua dos Golfinhos, Pipa")
    flight_number = models.CharField("voo", max_length=20, blank=True, help_text="Ex.: G3 1234 — chega 14:35")
    return_time = models.TimeField("horário da volta", null=True, blank=True)
    total_price = models.DecimalField("valor total (R$)", max_digits=10, decimal_places=2, null=True, blank=True)
    deposit_received = models.DecimalField(
        "sinal recebido por fora (R$)", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Só se o cliente pagou o sinal direto (Pix para a agência), fora do Mercado Pago.")
    # Agency accounting: the driver keeps driver_amount; the rest of the total is the TravelPipa commission.
    driver_amount = models.DecimalField(
        "valor do motorista (R$)", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Quanto fica com o motorista ou guia. A comissão da TravelPipa é o total menos esse valor.")
    commission_received = models.DecimalField(
        "comissão recebida além do sinal (R$)", max_digits=10, decimal_places=2, null=True, blank=True,
        editable=False)
    commission_expected = models.DecimalField(
        "comissão combinada (ao fechar)", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="A comissão prevista no momento do fechamento, para avisar quando entrou menos.")
    commission_received_at = models.DateTimeField("comissão confirmada em", null=True, blank=True, editable=False)
    outbound_done_at = models.DateTimeField("ida concluída em", null=True, blank=True, editable=False)
    return_done_at = models.DateTimeField("volta concluída em", null=True, blank=True, editable=False)
    # Return leg (round trips): its own pickup, flight, guest notes and driver. Empty fields fall back to a
    # suggestion (pickup = outbound destination, destination = outbound pickup, same driver).
    return_pickup_place = models.CharField("busca na volta", max_length=150, blank=True,
                                           help_text="Vazio = destino da ida (ex.: a pousada).")
    return_dropoff_place = models.CharField("destino da volta", max_length=150, blank=True,
                                            help_text="Vazio = local de embarque da ida (ex.: o aeroporto).")
    return_flight_number = models.CharField("voo da volta", max_length=20, blank=True,
                                            help_text="Ex.: G3 1235 — sai 18:40")
    return_notes = models.TextField("observações do hóspede para a volta", blank=True)
    return_collect = models.DecimalField(
        "valor a cobrar na volta (R$)", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Vazio = tudo é cobrado na ida.")
    return_driver_name = models.CharField("motorista da volta", max_length=80, blank=True,
                                          help_text="Vazio = o mesmo motorista da ida.")
    return_driver_phone = models.CharField("WhatsApp do motorista da volta", max_length=30, blank=True)
    return_vehicle_model = models.CharField("carro da volta", max_length=60, blank=True)
    return_vehicle_plate = models.CharField("placa da volta", max_length=10, blank=True)
    return_driver_token = models.UUIDField("código do voucher do motorista da volta", null=True, blank=True,
                                           editable=False, db_index=True)
    outbound_reminded_at = models.DateTimeField("lembrete da ida enviado em", null=True, blank=True, editable=False)
    return_reminded_at = models.DateTimeField("lembrete da volta enviado em", null=True, blank=True, editable=False)
    driver_token = models.UUIDField("código do voucher do motorista", null=True, blank=True, editable=False,
                                    db_index=True)
    people = models.PositiveSmallIntegerField("quantidade de pessoas",
                                              validators=[MinValueValidator(1), MaxValueValidator(200)])
    parent = models.ForeignKey("self", verbose_name="reserva principal do cliente", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="extras",
                               help_text="Outro serviço do mesmo cliente (ex.: passeio somado ao transfer).")
    with_transport = models.BooleanField("buscando no hotel", default=False,
                                         help_text="Passeios com acréscimo de transporte por pessoa.")
    children_ages = models.CharField("idades das crianças", max_length=60, blank=True,
                                     help_text="Separadas por vírgula, ex.: 4, 10. As crianças contam em “pessoas”.")
    full_name = models.CharField("nome completo", max_length=150)
    email = models.EmailField("e-mail", blank=True,
                              help_text="Obrigatório nas reservas pelo site; opcional nas cadastradas no painel.")
    phone = models.CharField("WhatsApp / telefone", max_length=40)
    service_language = models.CharField("idioma de atendimento", max_length=8, choices=Language.choices,
                                        default=Language.EN)
    site_language = models.CharField("idioma do site no envio", max_length=8, blank=True)
    notes = models.TextField("observações do cliente", blank=True)
    status = models.CharField("status", max_length=12, choices=Status.choices, default=Status.PENDING,
                              db_index=True)
    internal_notes = models.TextField("observações internas", blank=True,
                                      help_text="Visível apenas para a equipe.")
    consent_at = models.DateTimeField("consentimento LGPD em", null=True, blank=True)
    notification_sent = models.BooleanField("notificação enviada", default=False, editable=False)

    class Meta:
        verbose_name = "solicitação de reserva"
        verbose_name_plural = "solicitações de reserva"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "-created_at"]),
            models.Index(fields=["preferred_date"]),
        ]

    def __str__(self):
        return f"{self.reference} — {self.full_name}"

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = generate_reference()
            while BookingRequest.objects.filter(reference=ref).exists():
                ref = generate_reference()
            self.reference = ref
        if self.experience_id and not self.experience_title:
            self.experience_title = self.experience.title_en
        if self.deposit_received and not self.deposit_received_at:
            self.deposit_received_at = timezone.now()  # the date on the deposit receipt
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = [*kwargs["update_fields"], "deposit_received_at"]
        super().save(*args, **kwargs)

    @property
    def status_label(self):
        """Portuguese status name only, e.g. "Nova — falta contato"."""
        return self.get_status_display().split(" (")[0]

    @property
    def deposit_paid(self):
        """Deposit already received: Mercado Pago payment, or the amount the team typed in."""
        if self.payment_status == self.PaymentStatus.PAID and self.paid_amount:
            return self.paid_amount
        return self.deposit_received or Decimal("0")

    def _rule(self):
        """(commission, explanation) from the experience's rule, or (None, "")."""
        from tours.pricing import commission_for
        if not self.experience_id:
            return None, ""
        return commission_for(self.experience, self.people, self.round_trip)

    @property
    def commission_by_rule(self):
        """The experience's commission for this booking (per person, per trip, per vehicle or per booking)."""
        return self._rule()[0]

    @property
    def commission_rule_text(self):
        return self._rule()[1]

    @property
    def commission_rule(self):
        """Commission per person set on the experience (e.g. R$ 50 × people), or None."""
        if self.driver_amount is None and self.total_price is not None:
            rule = self.commission_by_rule
            if rule is not None:
                return min(rule, self.total_price)
        return None

    @property
    def commission(self):
        """TravelPipa's share: total minus what the driver/guide keeps, or the experience's per-person rule."""
        if self.total_price is None:
            return None
        if self.driver_amount is not None:
            return self.total_price - self.driver_amount
        return self.commission_rule

    @property
    def commission_shortfall(self):
        """How much less than agreed came in when the service was closed (None when nothing is missing)."""
        if self.commission_received_at and self.commission_expected is not None and self.commission is not None:
            missing = self.commission_expected - self.commission
            return missing if missing > 0 else None
        return None

    @property
    def partner_amount(self):
        """What the driver, guide or partner keeps."""
        if self.driver_amount is not None:
            return self.driver_amount
        commission = self.commission
        return None if commission is None else self.total_price - commission

    @property
    def links_paid(self):
        """Extra amounts the customer paid online through payment links (besides the deposit)."""
        return sum((p.paid_amount or p.amount for p in self.payment_links.all() if p.status == "paid"),
                   Decimal("0"))

    @property
    def client_paid(self):
        """Everything the customer already paid to TravelPipa: the deposit plus the payment links."""
        return self.deposit_paid + self.links_paid

    @property
    def commission_to_complete(self):
        """Commission still to come in after what the customer paid us (negative = the agency owes the driver)."""
        if self.commission is None:
            return None
        return self.commission - self.agency_cash  # = deposit + links when no payment was recorded leg by leg

    @property
    def cash_in(self):
        """What actually reached TravelPipa: the deposit plus the confirmed rest of the commission."""
        return self.deposit_paid + (self.commission_received or Decimal("0"))

    @property
    def amount_due(self):
        """What the customer still has to pay (on the day, to the driver or guide): the sale minus the deposit,
        the payment links and the payments recorded in the movements."""
        if self.total_price is None:
            return None
        return max(self.total_price - self.client_paid_total, Decimal("0"))

    # -- movements: who paid whom, leg by leg ----------------------------------------------
    def _moved(self, kind):
        return sum((m.amount for m in self.movements.all() if m.kind == kind), Decimal("0"))

    @property
    def client_paid_total(self):
        """Everything the customer paid so far: deposit, payment links and the recorded payments (to the
        agency or straight to the driver/guide)."""
        return (self.client_paid + self._moved(BookingMovement.Kind.CLIENT_AGENCY)
                + self._moved(BookingMovement.Kind.CLIENT_PARTNER))

    @property
    def agency_cash(self):
        """What stayed with TravelPipa: deposit, links and payments it received, minus what it passed on to
        the driver/guide, plus what the driver/guide handed over."""
        K = BookingMovement.Kind
        return (self.client_paid + self._moved(K.CLIENT_AGENCY) - self._moved(K.AGENCY_PARTNER)
                + self._moved(K.PARTNER_AGENCY))

    @property
    def partner_received(self):
        """What the driver/guide already got: straight from the customer or passed on by the agency."""
        K = BookingMovement.Kind
        return self._moved(K.CLIENT_PARTNER) + self._moved(K.AGENCY_PARTNER) - self._moved(K.PARTNER_AGENCY)

    @property
    def has_movements(self):
        return bool(self.movements.all())

    @property
    def paid_via(self):
        """Where the online payment was made, for the panel and the team notifications."""
        return "Stripe (cartão)" if self.paid_with == "card" else "Mercado Pago (Pix)"

    @property
    def deal(self):
        """What the customer agreed to pay and where it stands, for the panel: closed on the site for how much,
        what was paid (deposit and the rest) and what is still to collect."""
        site_total = self.quoted_total
        total = self.total_price
        return {
            "site_total": site_total,
            "total": total,
            "changed": site_total is not None and total is not None and total != site_total,
            "from_site": self.source == "site",
            "paid": self.client_paid_total,
            "deposit_online": self.payment_status == self.PaymentStatus.PAID,
            "due": self.amount_due,
            "summary": self.quote_summary,
        }

    @property
    def ledger(self):
        """The three balances of the service, for the panel: customer, driver/guide and commission."""
        if self.total_price is None:
            return None
        partner, commission = self.partner_amount, self.commission
        return {
            "client_paid": self.client_paid_total,
            "client_left": self.total_price - self.client_paid_total,
            "partner_got": self.partner_received,
            "partner_left": None if partner is None else partner - self.partner_received,
            "cash": self.agency_cash,
            "commission_left": None if commission is None else commission - self.agency_cash,
        }

    @property
    def trip_title_pt(self):
        exp = self.experience
        return (exp.title_pt or exp.title_en) if exp else self.experience_title

    @property
    def is_transfer(self):
        """Transfers have a driver and a car; tours have a guide (and maybe no plate at all, like a boat)."""
        if self.experience_id:
            return self.experience.is_transfer
        title = (self.experience_title or "").lower()
        return bool(self.round_trip or self.flight_number or "transfer" in title or "traslado" in title)

    @property
    def service_label(self):
        return "Transfer" if self.is_transfer else "Passeio"

    @property
    def service_title(self):
        if self.experience_id:
            return self.experience.title_pt or self.experience.title_en
        return self.experience_title

    def client_group(self):
        """All services of this client: the main booking and everything added to it."""
        root = self.parent or self
        ids = [root.pk, *root.extras.values_list("pk", flat=True)]
        return (type(self).objects.filter(pk__in=ids).select_related("experience__category")
                .prefetch_related("payment_links", "movements").order_by("preferred_date", "pickup_time", "pk"))

    @property
    def staff_word(self):
        return "motorista" if self.is_transfer else "guia"

    @property
    def children_list(self):
        from tours.pricing import parse_ages
        try:
            return parse_ages(self.children_ages)
        except ValueError:
            return []

    @property
    def has_driver(self):
        return bool(self.driver_name and (self.vehicle_plate or not self.is_transfer))

    @property
    def phone_digits(self):
        return "".join(ch for ch in self.phone if ch.isdigit())


class BookingMovement(models.Model):
    """One payment of a service, leg by leg: the customer paying the agency or the driver, the agency passing
    the driver's share on, or the driver handing the agency its commission. Sales made on WhatsApp are often
    paid in parts (deposit, then each leg), and these entries keep the three balances straight."""

    class Kind(models.TextChoices):
        CLIENT_AGENCY = "client_agency", "Cliente pagou a você"
        CLIENT_PARTNER = "client_partner", "Cliente pagou ao motorista/guia"
        AGENCY_PARTNER = "agency_partner", "Você repassou ao motorista/guia"
        PARTNER_AGENCY = "partner_agency", "Motorista/guia repassou a você"

    booking = models.ForeignKey(BookingRequest, on_delete=models.CASCADE, related_name="movements")
    kind = models.CharField("movimento", max_length=20, choices=Kind.choices)
    amount = models.DecimalField("valor (R$)", max_digits=10, decimal_places=2)
    date = models.DateField("data", default=timezone.localdate)
    note = models.CharField("referente a", max_length=120, blank=True, help_text="Ex.: ida, volta, 1ª corrida")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "pk"]
        verbose_name = "movimentação"
        verbose_name_plural = "movimentações"

    def __str__(self):
        return f"{self.get_kind_display()}: R$ {self.amount}"

    @property
    def to_agency(self):
        """Money that came into the agency (+) or went out of it (-), None when it did not touch it."""
        K = self.Kind
        return {K.CLIENT_AGENCY: self.amount, K.PARTNER_AGENCY: self.amount,
                K.AGENCY_PARTNER: -self.amount}.get(self.kind)


class Expense(models.Model):
    """A cost of running the agency in a month (Google Ads, Mercado Pago fees...), for the net profit in Sales."""

    class Category(models.TextChoices):
        GOOGLE_ADS = "google_ads", "Google Ads"
        SOCIAL_ADS = "social_ads", "Instagram / Facebook Ads"
        MERCADO_PAGO = "mercado_pago", "Taxas do Mercado Pago"
        SOFTWARE = "software", "Site e sistemas"
        OTHER = "other", "Outros"

    date = models.DateField("data")
    category = models.CharField("tipo", max_length=20, choices=Category.choices, default=Category.GOOGLE_ADS)
    description = models.CharField("descrição", max_length=120, blank=True)
    amount = models.DecimalField("valor (R$)", max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = "despesa"

    def __str__(self):
        return f"{self.get_category_display()} {self.amount} ({self.date:%d/%m/%Y})"



def _link_expiry():
    return timezone.localdate() + timezone.timedelta(days=7)


class BookingLink(models.Model):
    """A booking already agreed on WhatsApp: the team sets service, date and price, sends the link, and the
    customer fills in their details and pays the deposit. Used once; it becomes a confirmed booking."""

    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    experience = models.ForeignKey("tours.Experience", verbose_name="experiência", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="booking_links")
    experience_title = models.CharField("ou descreva o serviço", max_length=200, blank=True)
    service_language = models.CharField("idioma do cliente", max_length=8,
                                        choices=BookingRequest.Language.choices, default=BookingRequest.Language.PT)
    source = models.CharField("origem", max_length=12, choices=BookingRequest.Source.choices,
                              default=BookingRequest.Source.WHATSAPP)
    preferred_date = models.DateField("data (ou da ida)", null=True, blank=True,
                                      help_text="Vazio = o cliente escolhe a data no link.")
    pickup_time = models.TimeField("horário", null=True, blank=True)
    round_trip = models.BooleanField("ida e volta", default=False)
    return_date = models.DateField("data da volta", null=True, blank=True)
    return_time = models.TimeField("horário da volta", null=True, blank=True)
    people = models.PositiveSmallIntegerField("pessoas (total, com crianças)", null=True, blank=True,
                                              validators=[MinValueValidator(1), MaxValueValidator(200)])
    children_ages = models.CharField("idades das crianças", max_length=60, blank=True)
    with_transport = models.BooleanField("buscando no hotel", default=False)
    total_price = models.DecimalField("valor total combinado (R$)", max_digits=10, decimal_places=2)
    deposit_amount = models.DecimalField(
        "sinal a pagar agora (R$)", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Vazio = sua comissão no serviço (ou 10% se não tiver comissão). 0 = sem pagamento online.")
    full_name = models.CharField("nome do cliente (opcional)", max_length=120, blank=True)
    phone = models.CharField("WhatsApp do cliente (opcional)", max_length=40, blank=True,
                             help_text="Para abrir a conversa com o link já escrito.")
    message = models.CharField("recado para o cliente (opcional)", max_length=300, blank=True)
    expires_on = models.DateField("válido até", default=_link_expiry)
    booking = models.OneToOneField(BookingRequest, verbose_name="reserva criada", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="link")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "link de reserva"
        verbose_name_plural = "links de reserva"

    def __str__(self):
        return f"{self.title} R$ {self.total_price}"

    @property
    def title(self):
        if self.experience_id:
            return self.experience.title_pt or self.experience.title_en
        return self.experience_title

    @property
    def is_transfer(self):
        if self.experience_id:
            return self.experience.is_transfer
        title = self.experience_title.lower()
        return self.round_trip or "transfer" in title or "traslado" in title

    @property
    def is_used(self):
        return self.booking_id is not None

    @property
    def is_expired(self):
        return not self.is_used and timezone.localdate() > self.expires_on

    def deposit_for(self, people=None, round_trip=None):
        """What the customer pays now: the typed amount, else the commission rule (for the people and trip
        the customer chose), else 10%."""
        if self.deposit_amount is not None:
            return self.deposit_amount or None
        from .mercadopago import deposit_for
        people = people or self.people or 1
        round_trip = self.round_trip if round_trip is None else round_trip
        return deposit_for(self.total_price, self.experience, people, round_trip)

    @property
    def deposit(self):
        return self.deposit_for()

    @property
    def phone_digits(self):
        digits = "".join(ch for ch in self.phone if ch.isdigit())
        if len(digits) in (10, 11):
            digits = "55" + digits
        return digits


class PaymentLink(models.Model):
    """An extra amount the team asks the customer to pay online for a booking (the balance, an upgrade, a
    second car...). The customer opens the link and pays by Pix on Mercado Pago; the site confirms it with
    Mercado Pago itself."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Aguardando pagamento"
        IN_PROCESS = "in_process", "Pagamento em análise"
        PAID = "paid", "Pago"
        CANCELLED = "cancelled", "Cancelado"
        REFUNDED = "refunded", "Devolvido"

    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    booking = models.ForeignKey(BookingRequest, verbose_name="reserva", on_delete=models.CASCADE,
                                related_name="payment_links")
    amount = models.DecimalField("valor (R$)", max_digits=10, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("1.00"))])
    description = models.CharField("referente a (opcional)", max_length=120, blank=True,
                                   help_text="Aparece para o cliente. Ex.: restante do transfer, cadeirinha extra.")
    status = models.CharField("situação", max_length=12, choices=Status.choices, default=Status.WAITING,
                              db_index=True)
    mp_preference_id = models.CharField(max_length=80, blank=True, editable=False)
    mp_init_point = models.URLField(max_length=500, blank=True, editable=False)
    mp_payment_id = models.CharField(max_length=40, blank=True, editable=False)
    stripe_session_id = models.CharField(max_length=255, blank=True, editable=False)
    paid_with = models.CharField("pago com", max_length=6, choices=PAID_WITH_CHOICES, blank=True, editable=False)
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, editable=False)
    paid_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "link de pagamento"
        verbose_name_plural = "links de pagamento"

    def __str__(self):
        return f"{self.booking.reference} — R$ {self.amount}"

    @property
    def paid_via(self):
        """Where the online payment was made, for the panel and the team notifications."""
        return "Stripe (cartão)" if self.paid_with == "card" else "Mercado Pago (Pix)"

    @property
    def is_paid(self):
        return self.status == self.Status.PAID

    @property
    def is_open(self):
        return self.status in (self.Status.WAITING, self.Status.IN_PROCESS)

    @property
    def external_reference(self):
        return f"pay:{self.token}"


class SentEmail(models.Model):
    """An e-mail the team wrote in the panel and sent to the customer from the site."""

    booking = models.ForeignKey(BookingRequest, verbose_name="reserva", on_delete=models.CASCADE,
                                related_name="emails")
    to = models.EmailField("para")
    subject = models.CharField("assunto", max_length=200)
    body = models.TextField("mensagem")
    ok = models.BooleanField("enviado", default=True)
    sent_by = models.CharField("enviado por", max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "e-mail enviado"
        verbose_name_plural = "e-mails enviados"

    def __str__(self):
        return f"{self.booking.reference} — {self.subject}"

"""
Trips as legs: a round trip is two legs (outbound and return), anything else one.
Used by "Viagens confirmadas", the reminders (pendências) and "Vendas do mês".
"""
import datetime
from dataclasses import dataclass

from django.db import models
from django.utils import timezone

from bookings.legs import LegView
from bookings.models import BookingRequest

S = BookingRequest.Status
OPEN_STATUSES = (S.PENDING, S.CONTACTED, S.CONFIRMED)
SOLD_STATUSES = (S.CONFIRMED, S.DONE)
REMIND_DAYS = 2  # reminders cover today and the next 2 days


@dataclass
class Leg:
    booking: BookingRequest
    kind: str  # "ida", "volta" or "unica"
    date: datetime.date
    time: datetime.time | None
    done_at: datetime.datetime | None

    DEFAULT_TIME = datetime.time(8, 0)  # trips without a time are treated as 8h for reminders

    @property
    def starts_at(self):
        return timezone.make_aware(datetime.datetime.combine(self.date, self.time or self.DEFAULT_TIME))

    @property
    def title(self):
        """Trip name in this leg's direction, e.g. "Transfer Pipa → Aeroporto de Natal" on the return."""
        return self.view.title(self.booking.trip_title_pt)

    @property
    def reminded_at(self):
        return self.booking.return_reminded_at if self.kind == "volta" else self.booking.outbound_reminded_at

    def mark_reminded(self):
        field = "return_reminded_at" if self.kind == "volta" else "outbound_reminded_at"
        setattr(self.booking, field, timezone.now())
        self.booking.save(update_fields=[field])

    @property
    def done(self):
        return self.done_at is not None

    @property
    def label(self):
        return {"ida": "Ida", "volta": "Volta"}.get(self.kind, "")

    @property
    def is_first_open(self):
        """The remaining amount is shown on the first leg still to happen."""
        return next((leg for leg in legs_for(self.booking) if not leg.done), None) == self

    def __eq__(self, other):
        return isinstance(other, Leg) and (self.booking.pk, self.kind) == (other.booking.pk, other.kind)

    @property
    def view(self):
        """This leg's own details (pickup, flight, notes, driver, amount to collect)."""
        return LegView(self.booking, self.kind)

    @property
    def missing(self):
        """What is still to do before this leg (reminder checklist)."""
        b, v, items = self.booking, self.view, []
        if b.status != S.CONFIRMED:
            items.append("confirmar a reserva com o cliente")
        if not v.has_driver:
            items.append(("definir motorista e carro" if v.booking.is_transfer else "definir o guia")
                         + (" da volta" if v.is_return else ""))
        elif not v.is_return and not b.driver_sent_at:
            items.append(f"enviar os dados do {v.booking.staff_word} ao cliente")
        if not v.time:
            items.append("horário" + (" da volta" if v.is_return else " de saída"))
        if not v.pickup:
            items.append("local de busca da volta" if v.is_return else "local de embarque")
        if b.total_price is None:
            items.append("valor total")
        if not b.deposit_paid:
            items.append("sinal não recebido")
        return items


def legs_for(booking):
    if booking.round_trip and booking.return_date:
        return [Leg(booking, "ida", booking.preferred_date, booking.pickup_time, booking.outbound_done_at),
                Leg(booking, "volta", booking.return_date, booking.return_time, booking.return_done_at)]
    return [Leg(booking, "unica", booking.preferred_date, booking.pickup_time, booking.outbound_done_at)]


def _sort_key(leg):
    return (leg.date, leg.time or datetime.time(23, 59), leg.booking.pk)


def legs(bookings, done=None):
    out = [leg for b in bookings for leg in legs_for(b) if done is None or leg.done == done]
    return sorted(out, key=_sort_key)


def group_by_day(legs_list):
    days = []
    for leg in legs_list:
        if not days or days[-1][0] != leg.date:
            days.append((leg.date, []))
        days[-1][1].append(leg)
    return days


def reminders(today=None):
    """Legs from today to today + REMIND_DAYS (and overdue open ones) that still have something to do."""
    today = today or timezone.localdate()
    limit = today + datetime.timedelta(days=REMIND_DAYS)
    qs = BookingRequest.objects.select_related("experience__category").filter(status__in=OPEN_STATUSES)
    open_legs = [leg for leg in legs(qs, done=False) if leg.date <= limit]
    return [leg for leg in open_legs if leg.missing or leg.date < today]


def due_reminders(now=None, hours=24):
    """Open legs starting within the next `hours` that were not reminded yet (cancelled ones never)."""
    now = now or timezone.now()
    limit = now + datetime.timedelta(hours=hours)
    today = timezone.localdate(now)
    qs = BookingRequest.objects.select_related("experience__category").filter(status__in=OPEN_STATUSES).filter(
        models.Q(preferred_date__range=(today, limit.date())) | models.Q(return_date__range=(today, limit.date())))
    return [leg for leg in legs(qs, done=False)
            if not leg.reminded_at and now <= leg.starts_at <= limit]


def today_legs(today=None):
    today = today or timezone.localdate()
    qs = BookingRequest.objects.select_related("experience__category").filter(status__in=OPEN_STATUSES).filter(
        models.Q(preferred_date=today) | models.Q(return_date=today))
    return [leg for leg in legs(qs, done=False) if leg.date == today]


def mark_leg(booking, kind, done=True):
    """Mark a leg done (or undo it); a booking whose legs are all done becomes "Concluída"."""
    now = timezone.now() if done else None
    if kind == "volta":
        booking.return_done_at = now
    else:
        booking.outbound_done_at = now
    all_done = all(leg.done for leg in legs_for(booking))
    if all_done:
        booking.status = S.DONE
    elif booking.status == S.DONE:
        booking.status = S.CONFIRMED
    booking.save(update_fields=["outbound_done_at", "return_done_at", "status", "updated_at"])

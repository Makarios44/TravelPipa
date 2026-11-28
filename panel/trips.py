"""
Trips as legs: a round trip is two legs (outbound and return), anything else one.
Used by "Viagens confirmadas", the reminders (pendências) and "Vendas do mês".
"""
import datetime
from dataclasses import dataclass

from django.utils import timezone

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
    def missing(self):
        """What is still to do before this leg (reminder checklist)."""
        b, items = self.booking, []
        if b.status != S.CONFIRMED:
            items.append("confirmar a reserva com o cliente")
        if not b.has_driver:
            items.append("definir motorista e carro")
        elif not b.driver_sent_at:
            items.append("enviar os dados do motorista ao cliente")
        if not (b.return_time if self.kind == "volta" else b.pickup_time):
            items.append("horário" + (" da volta" if self.kind == "volta" else " de saída"))
        if not b.pickup_place and self.kind != "volta":
            items.append("local de embarque")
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
    qs = BookingRequest.objects.select_related("experience").filter(status__in=OPEN_STATUSES)
    open_legs = [leg for leg in legs(qs, done=False) if leg.date <= limit]
    return [leg for leg in open_legs if leg.missing or leg.date < today]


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

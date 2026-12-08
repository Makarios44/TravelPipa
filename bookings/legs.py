"""
One trip leg seen on its own: outbound ("ida"), return ("volta") or a single trip ("unica").
Vouchers, the panel, reminders and Telegram all read trip details through this, so the return leg
shows its own pickup, flight, notes, driver and amount — never the outbound ones.
"""
import re
import unicodedata
from decimal import Decimal

ROUTE = re.compile(r"^\s*(?P<prefix>transfer|traslado)?\s*(?P<a>.+?)\s*(?:↔|⇄|<->|<=>)\s*(?P<b>.+?)\s*$", re.I)


def _words(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z]{4,}", plain)}


def route_title(title, kind, pickup=""):
    """'Transfer Aeroporto de Natal ↔ Pipa' → 'Transfer Aeroporto de Natal → Pipa' (ida) or '… Pipa → Aeroporto…' (volta).

    The outbound direction follows the title unless the outbound pickup clearly matches the other end.
    """
    match = ROUTE.match(title or "")
    if not match or kind == "unica" and not pickup:
        return title
    prefix, a, b = (match.group("prefix") or "").strip(), match.group("a"), match.group("b")
    words = _words(pickup)
    if words and len(words & _words(b)) > len(words & _words(a)):
        a, b = b, a  # the client's outbound starts at the second place of the title
    if kind == "volta":
        a, b = b, a
    return f"{prefix} {a} → {b}".strip()

KINDS = ("ida", "volta", "unica")


class LegView:
    def __init__(self, booking, kind):
        if kind not in KINDS:
            raise ValueError(kind)
        self.booking, self.kind = booking, kind

    @classmethod
    def all_for(cls, booking):
        if booking.round_trip and booking.return_date:
            return [cls(booking, "ida"), cls(booking, "volta")]
        return [cls(booking, "unica")]

    @property
    def is_return(self):
        return self.kind == "volta"

    @property
    def label(self):
        return {"ida": "Ida", "volta": "Volta"}.get(self.kind, "")

    def title(self, base_title):
        """The trip's name in this leg's direction."""
        return route_title(base_title, self.kind, self.booking.pickup_place)

    # -- when and where ---------------------------------------------------------------
    @property
    def date(self):
        return self.booking.return_date if self.is_return else self.booking.preferred_date

    @property
    def time(self):
        return self.booking.return_time if self.is_return else self.booking.pickup_time

    @property
    def pickup(self):
        b = self.booking
        return (b.return_pickup_place or b.dropoff_place) if self.is_return else b.pickup_place

    @property
    def dropoff(self):
        b = self.booking
        if not b.is_transfer:
            return ""  # tours have no destination
        return (b.return_dropoff_place or b.pickup_place) if self.is_return else b.dropoff_place

    @property
    def flight(self):
        if not self.booking.is_transfer:
            return ""
        return self.booking.return_flight_number if self.is_return else self.booking.flight_number

    @property
    def notes(self):
        return self.booking.return_notes if self.is_return else self.booking.notes

    # -- driver -------------------------------------------------------------------------
    @property
    def own_driver(self):
        """The return has its own driver only when one was filled in."""
        return self.is_return and bool(self.booking.return_driver_name)

    def _driver(self, field):
        b = self.booking
        return getattr(b, f"return_{field}") if self.own_driver else getattr(b, field)

    @property
    def driver_name(self):
        return self._driver("driver_name")

    @property
    def driver_phone(self):
        return self._driver("driver_phone")

    @property
    def vehicle_model(self):
        return self._driver("vehicle_model")

    @property
    def vehicle_plate(self):
        return self._driver("vehicle_plate")

    @property
    def has_driver(self):
        return bool(self.driver_name and (self.vehicle_plate or not self.booking.is_transfer))

    # -- money --------------------------------------------------------------------------
    @property
    def collect(self):
        """What the driver collects from the customer on this leg (None = nothing / unknown)."""
        b = self.booking
        if self.is_return:
            return b.return_collect
        due = b.amount_due
        if due is None:
            return None
        if self.kind == "ida" and b.return_collect:
            return max(due - b.return_collect, Decimal("0"))
        return due

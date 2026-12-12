"""Suggested total for a booking typed in the panel, counting children's ages.

Children pay according to the experience's own rule (e.g. half price up to 6 years old, free up to 2);
the team can always change the total by hand.
"""
import re
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")


def parse_ages(text):
    """'4, 10' → [4, 10]. Raises ValueError on anything that is not a list of ages."""
    ages = []
    for part in re.split(r"[,;/\s]+", (text or "").strip()):
        if not part:
            continue
        if not part.isdigit() or int(part) > 17:
            raise ValueError(part)
        ages.append(int(part))
    return ages


def child_factor(experience, age):
    """Share of the full price a child of this age pays (1 = full price)."""
    if experience.child_free_until_age is not None and age <= experience.child_free_until_age:
        return Decimal("0")
    if experience.child_half_until_age is not None and age <= experience.child_half_until_age:
        return Decimal("0.5")
    return Decimal("1")


def _brl(value):
    text = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {text}"


def suggested_total(experience, people, ages=(), round_trip=False, with_transport=False, day=None):
    """(total, explanation) for this group, or (None, "") when the price depends on a quote.

    ``people`` is everyone travelling, children included.
    """
    from tours.models import Experience
    from tours.transfer_pricing import quote

    ages = list(ages or [])
    if experience is None or not people:
        return None, ""
    season = experience.season_on(day) if day else None
    if experience.is_transfer:
        q = quote(experience, people, bool(round_trip), day)
        if q is None:
            price = experience.price_on(day)
            if price is None:
                return None, ""
            legs = 2 if round_trip else 1
            return price * legs, (f"preço de temporada: {season.name}" if season and season.price is not None else "")
        if q.is_group:
            return None, ""
        return q.total, (f"tabela de temporada: {season.name}" if season and season.transfer_rates.strip() else "")
    price = experience.price_on(day)
    if price is None:
        return None, ""
    if with_transport and experience.transport_extra_per_person:
        price += experience.transport_extra_per_person
    unit = experience.price_unit
    if unit == Experience.PriceUnit.GROUP:
        return price, "valor do grupo"
    if unit == Experience.PriceUnit.VEHICLE:
        vehicles = experience.vehicles_for(people) or 1
        return price * vehicles, f"{vehicles} veículo{'s' if vehicles != 1 else ''} × {_brl(price)}"
    adults = max(people - len(ages), 0)
    total = price * adults
    parts = [f"{adults} adulto{'s' if adults != 1 else ''} × {_brl(price)}"] if adults else []
    for age in ages:
        child = (price * child_factor(experience, age)).quantize(CENT, ROUND_HALF_UP)
        total += child
        parts.append(f"criança {age} ano{'s' if age != 1 else ''}: {_brl(child) if child else 'grátis'}")
    if season and season.price is not None:
        parts.append(f"preço de temporada: {season.name}")
    return total, " + ".join(parts)


def panel_payload(experience, max_people=20):
    """What the manual-booking page needs to show the total while the team types."""
    data = {"price": str(experience.price) if experience.price is not None else None,
            "unit": experience.price_unit, "ppv": experience.people_per_vehicle,
            "transfer": experience.is_transfer, "starting": experience.price_is_starting,
            "half": experience.child_half_until_age, "free": experience.child_free_until_age,
            "transport": str(experience.transport_extra_per_person) if experience.transport_extra_per_person else None,
            "cpp": _str(experience.commission_per_person), "cfix": _str(experience.commission_fixed)}
    if experience.is_transfer:
        data["ow"] = {n: _str(suggested_total(experience, n)[0]) for n in range(1, max_people + 1)}
        data["rt"] = {n: _str(suggested_total(experience, n, round_trip=True)[0]) for n in range(1, max_people + 1)}
    # Price seasons: the page picks the one covering the date typed.
    seasons = []
    for season in experience.upcoming_seasons():
        day = season.start_date
        item = {"from": day.isoformat(), "to": season.end_date.isoformat(), "name": season.name,
                "price": _str(season.price) if season.price is not None else None}
        if experience.is_transfer and season.transfer_rates.strip():
            item["ow"] = {n: _str(suggested_total(experience, n, day=day)[0]) for n in range(1, max_people + 1)}
            item["rt"] = {n: _str(suggested_total(experience, n, round_trip=True, day=day)[0])
                          for n in range(1, max_people + 1)}
        seasons.append(item)
    if seasons:
        data["seasons"] = seasons
    return data


def _str(value):
    return None if value is None else str(value)


def _brl_plain(value):
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def commission_for(experience, people, round_trip=False):
    """(commission, explanation) the agency keeps on this service, from the experience's rule, or (None, "").

    The commission is also the deposit the client pays to book: the rest goes straight to the driver or guide.
    Per person wins; otherwise the fixed amount counts per trip and car (transfers), per vehicle or per booking.
    """
    from tours.models import Experience
    from tours.transfer_pricing import quote

    if experience is None or not people:
        return None, ""
    if experience.commission_per_person is not None:
        return (experience.commission_per_person * people,
                f"{_brl_plain(experience.commission_per_person)} por pessoa × {people}")
    fixed = experience.commission_fixed
    if fixed is None:
        return None, ""
    if experience.is_transfer:
        q = quote(experience, people, bool(round_trip))
        cars = len(q.cars) if q is not None and not q.is_group and q.cars else 1  # q.cars = people per car
        trips = 2 if round_trip else 1
        units = trips * cars
        if round_trip:
            word = "viagens (ida e volta)" if cars == 1 else f"viagens ({cars} carros, ida e volta)"
        else:
            word = "viagem" if cars == 1 else f"viagens ({cars} carros)"
    elif experience.price_unit == Experience.PriceUnit.VEHICLE:
        units = experience.vehicles_for(people) or 1
        word = "veículo" if units == 1 else "veículos"
    else:
        units, word = 1, "reserva"
    return fixed * units, f"{_brl_plain(fixed)} fixo × {units} {word}"

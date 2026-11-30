"""Tours have a guide, transfers have a driver: the same texts, with the words swapped for tours."""
import re

_SWAPS = {
    "pt-br": [("motorista ou guia", "guia"), ("Motorista", "Guia"), ("motorista", "guia"),
              ("Carro", "Veículo"), ("carro", "veículo")],
    "en": [("driver or guide", "guide"), ("Driver", "Guide"), ("driver", "guide"),
           ("Car", "Vehicle"), ("car", "vehicle")],
    "es": [("conductor o guía", "guía"), ("Conductor", "Guía"), ("conductor", "guía"),
           ("Coche", "Vehículo"), ("coche", "vehículo")],
}


def as_guide(text, lang="pt-br"):
    for old, new in _SWAPS.get(lang, _SWAPS["en"]):
        text = re.sub(rf"\b{re.escape(old)}\b", new, text)
    return text


def for_booking(texts, booking, lang="pt-br"):
    """A copy of a dict of texts, reworded for a guide when the booking is a tour."""
    if booking.is_transfer:
        return texts
    return {k: as_guide(v, lang) if isinstance(v, str) else v for k, v in texts.items()}

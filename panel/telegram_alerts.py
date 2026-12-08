"""Telegram texts for trips: the 24-hour reminder of each leg and the daily agenda."""
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from core import telegram

from . import trips

t = telegram.esc


def _url(booking):
    return (settings.SITE_URL or "") + reverse("panel:booking_detail", args=[booking.pk])


def _wa(phone):
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    return f"https://wa.me/{digits}" if digits else ""


def _brl(value):
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").replace(",00", "")


def leg_reminder(leg):
    b = leg.booking
    today = timezone.localdate()
    day = "hoje" if leg.date == today else ("amanhã" if (leg.date - today).days == 1 else f"{leg.date:%d/%m}")
    hour = f" às {leg.time:%H:%M}" if leg.time else " (sem horário definido)"
    label = f" — {leg.label}" if leg.label else ""
    lines = [f"⏰ <b>Lembrete: {t(leg.view.title(b.trip_title_pt))}{t(label)}</b>", f"📅 {day}{hour}", "",
             f"👤 {t(b.full_name)} · {b.people} pessoa{'s' if b.people != 1 else ''}"
             + (f" · <a href=\"{_wa(b.phone)}\">WhatsApp</a>" if _wa(b.phone) else "")]
    v = leg.view
    route = " → ".join(x for x in (v.pickup, v.dropoff) if x)
    if route:
        lines.append(f"📍 {t(route)}")
    if v.flight:
        lines.append(f"✈️ Voo {t(v.flight)}")
    if v.notes:
        lines.append(f"📝 {t(v.notes[:300])}")
    word = b.staff_word
    plate = f" · {t(v.vehicle_plate)}" if v.vehicle_plate else ""
    lines.append(f"🚗 {t(v.driver_name)}{plate}" if v.has_driver else f"🚗 ⚠️ sem {word} definido")
    if v.collect:
        lines.append(f"💵 {word.capitalize()} cobra nesta viagem: {_brl(v.collect)}")
    if leg.missing:
        lines += ["", "<b>Falta:</b>"] + [f"• {t(x)}" for x in leg.missing]
    else:
        lines += ["", "✅ Tudo pronto."]
    lines += ["", f"<a href=\"{_url(b)}\">Abrir no painel</a>"]
    return "\n".join(lines)


def daily_agenda(today=None):
    today = today or timezone.localdate()
    agenda = trips.today_legs(today)
    pending = [leg for leg in trips.reminders(today) if leg.date != today or leg.missing]
    lines = [f"☀️ <b>Bom dia! Agenda TravelPipa — {today:%d/%m}</b>", ""]
    if agenda:
        lines.append(f"<b>Hoje ({len(agenda)})</b>")
        for leg in agenda:
            b = leg.booking
            hour = f"{leg.time:%H:%M}" if leg.time else "sem hora"
            label = f" ({leg.label})" if leg.label else ""
            driver = f"{t(leg.view.driver_name)}" if leg.view.has_driver else f"⚠️ sem {b.staff_word}"
            lines.append(f"• <b>{hour}</b> <a href=\"{_url(b)}\">{t(b.full_name)}</a> — {t(leg.view.title(b.trip_title_pt))}{t(label)} · {driver}")
    else:
        lines.append("Nenhuma viagem hoje.")
    future = [leg for leg in pending if leg.date > today or leg.date < today]
    todays_todo = [leg for leg in pending if leg.date == today]
    if todays_todo or future:
        lines += ["", "<b>Pendências</b>"]
        names = {0: "Hoje", 1: "Amanhã"}
        for leg in todays_todo + future:
            b = leg.booking
            delta = (leg.date - today).days
            day = "⚠️ Atrasada" if delta < 0 else names.get(delta, f"{leg.date:%d/%m}")
            todo = (["marcar como concluída ou atualizar"] if delta < 0 else []) + leg.missing
            lines.append(f"• {day} · <a href=\"{_url(b)}\">{t(b.full_name)}</a>: {t('; '.join(todo))}")
    return "\n".join(lines)

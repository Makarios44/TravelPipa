"""
Daily to-do list on Telegram: trips from today to the next 2 days that still have something to do.
Run once a day (Railway cron service): python manage.py telegram_pendencias
"""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.urls import reverse
from django.utils import timezone

from core import telegram
from panel import trips


class Command(BaseCommand):
    help = "Envia para o Telegram as pendências das viagens de hoje e dos próximos 2 dias."

    def add_arguments(self, parser):
        parser.add_argument("--sempre", action="store_true", help="Envia mesmo sem pendências.")

    def handle(self, *args, **options):
        today = timezone.localdate()
        items = trips.reminders(today)
        base = settings.SITE_URL or ""
        t = telegram.esc
        if not items:
            if options["sempre"]:
                telegram.send_now("☀️ <b>Bom dia!</b> Nenhuma pendência nas viagens de hoje e dos próximos 2 dias.")
            self.stdout.write("Sem pendências.")
            return
        names = {0: "Hoje", 1: "Amanhã"}
        lines = [f"☀️ <b>Pendências TravelPipa</b> — {today:%d/%m}", ""]
        for leg in items:
            b = leg.booking
            delta = (leg.date - today).days
            day = "⚠️ Atrasada" if delta < 0 else names.get(delta, f"{leg.date:%d/%m}")
            hour = f" {leg.time:%H:%M}" if leg.time else ""
            label = f" ({leg.label})" if leg.label else ""
            url = base + reverse("panel:booking_detail", args=[b.pk])
            lines.append(f"<b>{day}{hour}</b> · <a href=\"{url}\">{t(b.full_name)}</a> — {t(b.trip_title_pt)}{t(label)}")
            todo = (["marcar como concluída ou atualizar"] if delta < 0 else []) + leg.missing
            lines += [f"   • {t(x)}" for x in todo] + [""]
        sent = telegram.send_now("\n".join(lines).strip())
        self.stdout.write(f"{len(items)} pendência(s); enviado={sent}")

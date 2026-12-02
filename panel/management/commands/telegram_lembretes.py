"""
Run every hour (Railway cron "0 * * * *"):
  • a reminder ~24 h before each trip leg (once per leg);
  • at 8h (local time) the daily agenda: today's trips + pending items of the next 2 days (once a day).
"""
from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.utils import timezone

from core import telegram
from panel import trips
from panel.telegram_alerts import daily_agenda, leg_reminder

AGENDA_HOUR = 8
AGENDA_UNTIL = 14  # after a restart at night, don't send the day's agenda late


class Command(BaseCommand):
    help = "Lembretes no Telegram: 24 h antes de cada viagem e agenda do dia às 8h."

    def add_arguments(self, parser):
        parser.add_argument("--agenda", action="store_true", help="Envia a agenda do dia agora.")

    def handle(self, *args, **options):
        if not telegram.configured():
            self.stdout.write("Telegram não configurado.")
            return
        now = timezone.localtime()
        sent = 0
        for leg in trips.due_reminders(now):
            if telegram.send_now(leg_reminder(leg)):
                leg.mark_reminded()
                sent += 1
        key = f"telegram-agenda-{now:%Y-%m-%d}"
        agenda = False
        if options["agenda"] or (AGENDA_HOUR <= now.hour < AGENDA_UNTIL and not cache.get(key)):
            if telegram.send_now(daily_agenda(now.date())):
                cache.set(key, True, 60 * 60 * 36)
                agenda = True
        self.stdout.write(f"lembretes={sent} agenda={agenda}")

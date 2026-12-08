"""Sends the daily agenda now (same text as the 8h message of telegram_lembretes)."""
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Envia agora a agenda do dia e as pendências para o Telegram."

    def handle(self, *args, **options):
        call_command("telegram_lembretes", "--agenda", stdout=self.stdout)

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse

from agents import notify


class Command(BaseCommand):
    help = ("Liga os botões do Telegram dos agentes: registra o webhook "
            "SITE_URL/telegram/agentes/ com TELEGRAM_WEBHOOK_SECRET. Use --off para desligar.")

    def add_arguments(self, parser):
        parser.add_argument("--off", action="store_true", help="Remove o webhook.")

    def handle(self, *args, **options):
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError("Falta TELEGRAM_BOT_TOKEN.")
        if options["off"]:
            notify.api("deleteWebhook", {})
            self.stdout.write(self.style.SUCCESS("Webhook removido."))
            return
        secret = settings.TELEGRAM_WEBHOOK_SECRET
        if not secret:
            raise CommandError("Falta TELEGRAM_WEBHOOK_SECRET (gere com: python -c \"import secrets; "
                               "print(secrets.token_urlsafe(32))\").")
        if not settings.SITE_URL.startswith("https://"):
            raise CommandError("O Telegram só chama endereços https: confira SITE_URL.")
        url = settings.SITE_URL.rstrip("/") + reverse("telegram_agents_webhook")
        notify.api("setWebhook", {"url": url, "secret_token": secret,
                                  "allowed_updates": ["message", "callback_query"], "drop_pending_updates": True})
        self.stdout.write(self.style.SUCCESS(f"Webhook ligado: {url}"))

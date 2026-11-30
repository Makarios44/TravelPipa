from django.core.management.base import BaseCommand, CommandError

from core import telegram


class Command(BaseCommand):
    help = "Envia uma mensagem de teste para o Telegram configurado (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)."

    def handle(self, *args, **options):
        if not telegram.configured():
            raise CommandError("Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID nas variáveis do Railway.")
        if not telegram.send_now("✅ <b>TravelPipa</b>: avisos do site conectados ao Telegram."):
            raise CommandError("O Telegram recusou a mensagem: confira o token, o chat id e se você já mandou "
                               "/start para o bot.")
        self.stdout.write(self.style.SUCCESS("Mensagem de teste enviada."))

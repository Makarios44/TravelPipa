from django.core.management.base import BaseCommand

from agents import runner


class Command(BaseCommand):
    help = "Agentes de IA: roda a rodada semanal (no dia/hora configurados) e os pedidos que estiverem na fila."

    def handle(self, *args, **options):
        done = runner.run_pending()
        for task in done:
            self.stdout.write(f"{task.get_agent_display()}: {task.get_status_display()}"
                              + (f" — {task.error}" if task.error else ""))

"""December 2026 high season on the Natal airport ↔ Pipa transfer: up to 4 people R$ 300 one way,
R$ 280 per leg on a round trip (normal: 280 / 270)."""
import datetime

from django.db import migrations


def forwards(apps, schema_editor):
    Experience = apps.get_model("tours", "Experience")
    PriceSeason = apps.get_model("tours", "PriceSeason")
    exp = Experience.objects.filter(slug="natal-airport-pipa-transfer").first()
    if exp is None or PriceSeason.objects.filter(experience=exp, start_date=datetime.date(2026, 12, 1)).exists():
        return
    PriceSeason.objects.create(name="Alta temporada de dezembro", experience=exp,
                               start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2026, 12, 31),
                               transfer_rates="4: 300 / 280", active=True)


class Migration(migrations.Migration):
    dependencies = [("tours", "0026_price_seasons")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

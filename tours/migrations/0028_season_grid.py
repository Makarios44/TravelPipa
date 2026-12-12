"""(The old column is removed in 0029: on Postgres a table cannot be altered in the same
transaction right after its rows change.)

Price seasons become a grid (price per number of people, like a spreadsheet) and the
high season (01/12/2026 to 28/02/2027) is loaded on both transfers:

    Natal airport ↔ Pipa         1–3 people R$ 250 · 4–5 R$ 300 · 6–10 (2 cars) R$ 600
    Natal city (Ponta Negra) ↔ Pipa  1–3 R$ 240 · 4–5 R$ 290 · 6–10 (2 cars) R$ 580
    11 or more: quote by hand. Round trip: same price on each leg.

The December season (4 people R$ 300 / R$ 280) is replaced by this one.
"""
import datetime

from django.db import migrations, models

START, END = datetime.date(2026, 12, 1), datetime.date(2027, 2, 28)
NAME = "Alta temporada (dez a fev)"
TABLES = {
    "natal-airport-pipa-transfer": [(1, 3, "250.00", 1), (4, 5, "300.00", 1), (6, 10, "600.00", 2)],
    "pipa-ponta-negra-natal-transfer": [(1, 3, "240.00", 1), (4, 5, "290.00", 1), (6, 10, "580.00", 2)],
}


def grid_of(table):
    grid = {}
    for start, end, price, cars in table:
        for n in range(start, end + 1):
            grid[str(n)] = {"ow": price, "rt": price, "cars": cars}
    return grid


def forwards(apps, schema_editor):
    from tours.transfer_pricing import parse_rates

    Experience = apps.get_model("tours", "Experience")
    PriceSeason = apps.get_model("tours", "PriceSeason")
    # Any other season keeps its prices: base table + its lines, one row per number of people.
    for season in PriceSeason.objects.exclude(transfer_rates=""):
        try:
            merged = {r.max_people: r for r in parse_rates(season.experience.transfer_rates)}
            merged.update({r.max_people: r for r in parse_rates(season.transfer_rates)})
        except Exception:
            continue
        rates, grid, start = [merged[k] for k in sorted(merged)], {}, 1
        for r in rates:
            for n in range(start, r.max_people + 1):
                grid[str(n)] = {"ow": str(r.one_way), "rt": str(r.round_leg), "cars": 1}
            start = r.max_people + 1
        season.grid = grid
        season.save(update_fields=["grid"])
    for slug, table in TABLES.items():
        exp = Experience.objects.filter(slug=slug).first()
        if exp is None:
            continue
        PriceSeason.objects.filter(experience=exp, start_date=START, name="Alta temporada de dezembro").delete()
        if not PriceSeason.objects.filter(experience=exp, start_date=START, end_date=END).exists():
            PriceSeason.objects.create(name=NAME, experience=exp, start_date=START, end_date=END,
                                       grid=grid_of(table), active=True)


class Migration(migrations.Migration):
    dependencies = [("tours", "0027_december_airport_season")]
    operations = [
        migrations.AddField(
            model_name="priceseason", name="grid",
            field=models.JSONField(blank=True, default=dict, verbose_name="tabela da temporada (transfers)",
                                   help_text='Preço por quantidade de pessoas: {"4": {"ow": "300", "rt": "300", "cars": 1}}. '
                                             'Quantidade fora da tabela = orçamento à mão.')),
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]

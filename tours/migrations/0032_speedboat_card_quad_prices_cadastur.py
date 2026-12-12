"""Dec 2026 price updates:

- Dolphin Bay speedboat: R$ 90 per person whatever the payment (the "R$ 75 by card" line was left over from
  the old R$ 70 price and made the card cheaper than Pix).
- Quad bike route 1: R$ 250 per vehicle (was 200); route 2: R$ 350 (was 300).
- The agency's Cadastur registration (number 70.463.680/0001-65, valid 08/12/2026 to 08/12/2028) goes into the
  site settings when that field is still empty, so the "Registered agency" badge shows it.
"""
import re
from decimal import Decimal

from django.db import migrations, models

SPEEDBOAT = "pipa-dolphin-bay-speedboat-tour"
SHARED_LINE = [
    (r"Lancha coletiva: R\$ ?\d+[^\n]*", "Lancha coletiva: R$ 90 por pessoa (dinheiro, Pix ou cartão)"),
    (r"Shared boat: R\$ ?\d+[^\n]*", "Shared boat: R$ 90 per person (cash, Pix or card)"),
    (r"Lancha compartida: R\$ ?\d+[^\n]*", "Lancha compartida: R$ 90 por persona (efectivo, Pix o tarjeta)"),
]
QUADS = {"quad-bike-tour-route-1": (Decimal("200"), Decimal("250")),
         "quad-bike-tour-route-2": (Decimal("300"), Decimal("350"))}
CADASTUR = "70.463.680/0001-65"


def forwards(apps, schema_editor):
    Experience = apps.get_model("tours", "Experience")
    fields = [f.name for f in Experience._meta.fields if isinstance(f, (models.CharField, models.TextField))]
    for exp in Experience.objects.filter(slug=SPEEDBOAT):
        changed = []
        for name in fields:
            value = getattr(exp, name) or ""
            new = value
            for pattern, repl in SHARED_LINE:
                new = re.sub(pattern, repl, new)
            if new != value:
                setattr(exp, name, new)
                changed.append(name)
        if exp.price != 90:
            exp.price = Decimal("90")
            changed.append("price")
        if changed:
            exp.save(update_fields=changed)
    for slug, (old, new) in QUADS.items():
        for exp in Experience.objects.filter(slug=slug):
            fields_changed = []
            if exp.price in (None, old):
                exp.price = new
                fields_changed.append("price")
            for name in fields:   # any text that quoted the old price
                value = getattr(exp, name) or ""
                text = re.sub(r"(R\$\s?)%d(,00)?\b" % int(old), r"\g<1>%d\2" % int(new), value)
                if text != value:
                    setattr(exp, name, text)
                    fields_changed.append(name)
            if fields_changed:
                exp.save(update_fields=fields_changed)
    SiteSettings = apps.get_model("core", "SiteSettings")
    for site in SiteSettings.objects.all():
        if not (site.cadastur or "").strip():
            site.cadastur = CADASTUR
            site.save(update_fields=["cadastur"])


class Migration(migrations.Migration):
    dependencies = [("tours", "0031_round_trip_same_price"), ("core", "0005_partner_der_wording")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

"""Dolphin Bay speedboat tour: R$ 90 per person (was R$ 70), in the price and in any text that quoted it."""
import re

from django.db import migrations, models

SPEEDBOAT = "pipa-dolphin-bay-speedboat-tour"


def forwards(apps, schema_editor):
    Experience = apps.get_model("tours", "Experience")
    fields = [f.name for f in Experience._meta.fields if isinstance(f, (models.CharField, models.TextField))]
    for exp in Experience.objects.filter(slug=SPEEDBOAT):
        exp.price = 90
        changed = ["price"]
        for name in fields:
            value = getattr(exp, name)
            if value and "70" in value:
                new = re.sub(r"(R\$\s?)70(,00)?\b", r"\g<1>90\2", value)
                if new != value:
                    setattr(exp, name, new)
                    changed.append(name)
        exp.save(update_fields=changed)


class Migration(migrations.Migration):
    dependencies = [("tours", "0024_deposit_texts_without_percent")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

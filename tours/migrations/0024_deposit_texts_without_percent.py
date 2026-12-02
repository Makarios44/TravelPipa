"""The deposit is now the agency's commission, not 10%: drop "10%" from the experiences' texts."""
import re

from django.db import migrations, models


def _clean(text):
    text = re.sub(r"Deposit \(10%\)", "Deposit", text)
    text = re.sub(r"\b10% deposit", "deposit", text)
    text = re.sub(r"Sinal \(10%\)", "Sinal", text)
    text = re.sub(r"sinal de 10%", "sinal", text)
    text = re.sub(r"Seña \(10%\)", "Seña", text)
    return re.sub(r"seña del 10%", "seña", text)


def forwards(apps, schema_editor):
    Experience = apps.get_model("tours", "Experience")
    fields = [f.name for f in Experience._meta.fields if isinstance(f, (models.CharField, models.TextField))]
    for exp in Experience.objects.all():
        changed = []
        for name in fields:
            value = getattr(exp, name)
            if value and "10%" in value:
                new = _clean(value)
                if new != value:
                    setattr(exp, name, new)
                    changed.append(name)
        if changed:
            exp.save(update_fields=changed)


class Migration(migrations.Migration):
    dependencies = [("tours", "0023_deposit_is_commission")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

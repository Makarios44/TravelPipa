"""Drops the old text table of price seasons, already copied into the grid by 0028.

Separate migration, so it runs in its own transaction: Postgres refuses ALTER TABLE on a table whose rows
were changed earlier in the same transaction ("pending trigger events")."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("tours", "0028_season_grid")]
    operations = [migrations.RemoveField(model_name="priceseason", name="transfer_rates")]

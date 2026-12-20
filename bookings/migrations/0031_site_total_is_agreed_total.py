"""Bookings made on the site kept the price the customer accepted only in quoted_total, so the panel showed
"sem valor total" even with the deposit paid. Copy it to total_price where the team has not set one."""
from django.db import migrations
from django.db.models import F


def forward(apps, schema_editor):
    BookingRequest = apps.get_model("bookings", "BookingRequest")
    BookingRequest.objects.filter(total_price__isnull=True, quoted_total__isnull=False).update(
        total_price=F("quoted_total"))


class Migration(migrations.Migration):
    dependencies = [("bookings", "0030_stripe_card_payments")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]

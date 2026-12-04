from django.db import migrations


def confirm_paid(apps, schema_editor):
    """Bookings whose deposit was paid online but were left as "Nova" or "Contatado" become "Confirmada"."""
    BookingRequest = apps.get_model("bookings", "BookingRequest")
    BookingRequest.objects.filter(payment_status="paid", status__in=["pending", "contacted"]).update(status="confirmed")


class Migration(migrations.Migration):
    dependencies = [("bookings", "0024_payment_links")]
    operations = [migrations.RunPython(confirm_paid, migrations.RunPython.noop)]

import io
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from bookings.models import BookingRequest
from tours.models import Category, Experience


@override_settings(TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_CHAT_ID="999", TELEGRAM_SYNC=True,
                   FORM_MIN_FILL_SECONDS=0, FORM_RATE_LIMIT_PER_HOUR=100)
class TelegramTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name_en="Transfers", slug="transfers", is_transfer=True)
        self.exp = Experience.objects.create(category=cat, slug="boat", title_en="Boat", title_pt="Lancha <b>",
                                             active=True)

    def sent_texts(self, mocked):
        import json
        return [json.loads(c.args[0].data)["text"] for c in mocked.call_args_list]

    def test_new_booking_alert(self):
        page = self.client.get("/pt-br/reservar/")
        payload = {"experience": self.exp.pk, "preferred_date": (timezone.localdate() + timedelta(days=5)).isoformat(),
                   "people": 2, "full_name": "Ana <script>", "email": "a@example.com", "phone": "+55 84 99999-0000",
                   "service_language": "pt-br", "consent": "on", "website": "",
                   "form_ts": page.context["form"].initial["form_ts"]}
        with mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok": true}'
            self.client.post("/pt-br/reservar/", payload)
        texts = self.sent_texts(urlopen)
        self.assertEqual(len(texts), 1)
        self.assertIn("Nova reserva", texts[0])
        self.assertIn("Ana &lt;script&gt;", texts[0])  # escaped
        self.assertIn("Lancha &lt;b&gt;", texts[0])
        self.assertIn("https://wa.me/5584999990000", texts[0])

    def test_failure_never_breaks_the_booking(self):
        page = self.client.get("/pt-br/reservar/")
        payload = {"experience": self.exp.pk, "preferred_date": (timezone.localdate() + timedelta(days=5)).isoformat(),
                   "people": 2, "full_name": "Bia", "email": "b@example.com", "phone": "+55 84 98888-0000",
                   "service_language": "pt-br", "consent": "on", "website": "",
                   "form_ts": page.context["form"].initial["form_ts"]}
        with mock.patch("core.telegram.urllib.request.urlopen", side_effect=OSError("down")):
            response = self.client.post("/pt-br/reservar/", payload)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(BookingRequest.objects.filter(full_name="Bia").exists())

    def ok(self, urlopen):
        urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok": true}'

    def test_reminder_24h_before_each_leg_once(self):
        import datetime
        now = timezone.localtime()
        soon = now + timedelta(hours=20)
        b = BookingRequest.objects.create(
            experience=self.exp, preferred_date=soon.date(), pickup_time=soon.time().replace(second=0, microsecond=0),
            people=2, full_name="Rafael", email="", phone="+55 84 97777-0000", status="confirmed", round_trip=True,
            return_date=(now + timedelta(days=5)).date(), pickup_place="Aeroporto", dropoff_place="Pousada X")
        with mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            self.ok(urlopen)
            call_command("telegram_lembretes", stdout=open("/dev/null", "w"))
            call_command("telegram_lembretes", stdout=open("/dev/null", "w"))  # second run: nothing new
        reminders = [x for x in self.sent_texts(urlopen) if "Lembrete" in x]
        self.assertEqual(len(reminders), 1)
        self.assertIn("Rafael", reminders[0])
        self.assertIn("Aeroporto → Pousada X", reminders[0])
        self.assertIn("sem motorista", reminders[0])
        self.assertIn("(Ida)", reminders[0].replace("— Ida", "(Ida)"))
        b.refresh_from_db()
        self.assertIsNotNone(b.outbound_reminded_at)
        self.assertIsNone(b.return_reminded_at)  # the return is in 5 days: not yet

    def test_cancelled_and_far_trips_get_no_reminder(self):
        now = timezone.localtime()
        BookingRequest.objects.create(experience=self.exp, preferred_date=(now + timedelta(hours=10)).date(),
                                      people=1, full_name="Cancelada", email="", phone="1", status="cancelled")
        BookingRequest.objects.create(experience=self.exp, preferred_date=(now + timedelta(days=3)).date(),
                                      people=1, full_name="Longe", email="", phone="1", status="confirmed")
        from panel import trips
        self.assertEqual([leg.booking.full_name for leg in trips.due_reminders(now)], [])

    def test_daily_agenda_once_a_day(self):
        from django.core.cache import cache
        cache.clear()
        today = timezone.localdate()
        BookingRequest.objects.create(experience=self.exp, preferred_date=today, people=2, full_name="Hoje Cliente",
                                      email="", phone="1", status="confirmed", driver_name="Rodrigo",
                                      vehicle_plate="PLZ2E15")
        BookingRequest.objects.create(experience=self.exp, preferred_date=today + timedelta(days=1), people=2,
                                      full_name="Amanhã Cliente", email="", phone="1", status="contacted")
        with mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            self.ok(urlopen)
            call_command("telegram_pendencias", stdout=open("/dev/null", "w"))
        agenda = [x for x in self.sent_texts(urlopen) if "Agenda" in x][0]
        self.assertIn("Hoje Cliente", agenda)
        self.assertIn("Rodrigo", agenda)
        self.assertIn("Amanhã Cliente", agenda)
        self.assertIn("confirmar a reserva com o cliente", agenda)

    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_off_without_token(self):
        with mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            call_command("telegram_lembretes", "--agenda", stdout=open("/dev/null", "w"))
        urlopen.assert_not_called()


@override_settings(TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_CHAT_ID="42", TELEGRAM_SYNC=True)
class AgendaWindowTests(TestCase):
    def run_at(self, hour):
        import datetime as dt
        from django.core.cache import cache
        cache.clear()
        fake = timezone.localtime().replace(hour=hour, minute=5)
        with mock.patch("panel.management.commands.telegram_lembretes.timezone.localtime", return_value=fake), \
                mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok": true}'
            out = io.StringIO()
            call_command("telegram_lembretes", stdout=out)
        return out.getvalue()

    def test_agenda_only_in_the_morning(self):
        self.assertIn("agenda=True", self.run_at(9))
        self.assertIn("agenda=False", self.run_at(21))  # a restart at night does not send the day's agenda
        self.assertIn("agenda=False", self.run_at(6))

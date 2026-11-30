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
        cat = Category.objects.create(name_en="Tours", slug="tours")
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

    def test_daily_reminders(self):
        BookingRequest.objects.create(experience=self.exp, preferred_date=timezone.localdate() + timedelta(days=1),
                                      people=2, full_name="Rafael", email="", phone="1", status="contacted")
        with mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok": true}'
            call_command("telegram_pendencias", stdout=open("/dev/null", "w"))
        text = self.sent_texts(urlopen)[0]
        self.assertIn("Amanhã", text)
        self.assertIn("confirmar a reserva com o cliente", text)

    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_off_without_token(self):
        with mock.patch("core.telegram.urllib.request.urlopen") as urlopen:
            call_command("telegram_pendencias", "--sempre", stdout=open("/dev/null", "w"))
        urlopen.assert_not_called()

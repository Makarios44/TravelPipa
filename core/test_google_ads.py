"""Google Ads tag: only on the public site, only when enabled, and allowed by the CSP."""
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from core.middleware import CONTENT_SECURITY_POLICY


@override_settings(GOOGLE_ADS_ENABLED=True, GOOGLE_ADS_ID="AW-123", GOOGLE_ADS_WHATSAPP_LABEL="abcLabel")
class GoogleAdsEnabledTests(TestCase):
    def test_tag_and_whatsapp_conversion_on_public_pages(self):
        html = self.client.get("/pt-br/").content.decode()
        self.assertIn("https://www.googletagmanager.com/gtag/js?id=AW-123", html)
        self.assertIn('data-id="AW-123"', html)
        self.assertIn('data-whatsapp="AW-123/abcLabel"', html)
        self.assertIn("js/google-ads.js", html)

    def test_csp_allows_the_google_tag_on_public_pages(self):
        csp = self.client.get("/en/")["Content-Security-Policy"]
        self.assertIn("script-src 'self' https://www.googletagmanager.com", csp)
        self.assertIn("https://googleads.g.doubleclick.net", csp)
        self.assertIn("frame-ancestors 'none'", csp)

    def test_panel_keeps_the_strict_policy_and_no_tag(self):
        for path in (reverse("panel:login"), "/" + settings.PANEL_URL + "does-not-exist/"):
            response = self.client.get(path)
            self.assertEqual(response["Content-Security-Policy"], CONTENT_SECURITY_POLICY, path)
            self.assertNotIn("googletagmanager", response.content.decode(), path)

    @override_settings(GOOGLE_ADS_WHATSAPP_LABEL="")
    def test_tag_without_conversion_label(self):
        html = self.client.get("/en/").content.decode()
        self.assertIn('data-whatsapp=""', html)


@override_settings(GOOGLE_ADS_ENABLED=False)
class GoogleAdsDisabledTests(TestCase):
    def test_no_tag_and_strict_csp(self):
        response = self.client.get("/en/")
        self.assertNotIn("googletagmanager", response.content.decode())
        self.assertEqual(response["Content-Security-Policy"], CONTENT_SECURITY_POLICY)
        self.assertNotIn("googletagmanager", CONTENT_SECURITY_POLICY)


@override_settings(FORM_MIN_FILL_SECONDS=0, FORM_RATE_LIMIT_PER_HOUR=100)
class AdSourceTests(TestCase):
    def test_booking_from_an_ad_click_is_marked_google_ads(self):
        from datetime import timedelta
        from django.utils import timezone
        from bookings.models import BookingRequest
        from tours.models import Category, Experience
        cat = Category.objects.create(name_en="Tours", slug="tours")
        exp = Experience.objects.create(category=cat, slug="boat", title_en="Boat", active=True)
        self.client.get("/pt-br/?gclid=abc123")
        self.assertEqual(self.client.session["ad_source"]["source"], "google_ads")
        payload = {"experience": exp.pk, "preferred_date": (timezone.localdate() + timedelta(days=5)).isoformat(),
                   "people": 2, "full_name": "Maria Ads", "email": "m@example.com", "phone": "+55 84 99999-0000",
                   "service_language": "pt-br", "consent": "on", "website": ""}
        page = self.client.get("/pt-br/reservar/")
        payload["form_ts"] = page.context["form"].initial["form_ts"]
        self.client.post("/pt-br/reservar/", payload)
        booking = BookingRequest.objects.filter(full_name="Maria Ads").first()
        self.assertIsNotNone(booking, "booking was not created")
        self.assertEqual(booking.source, "google_ads")

    def test_normal_visit_sets_no_session(self):
        response = self.client.get("/pt-br/")
        self.assertNotIn("sessionid", response.cookies)


class ProductionChecksTests(TestCase):
    def test_warns_about_weak_key_and_unsigned_webhook(self):
        from core.checks import production_settings
        with override_settings(DEBUG=False, SECRET_KEY="change-me", MERCADOPAGO_ACCESS_TOKEN="APP_USR-1",
                               MERCADOPAGO_WEBHOOK_SECRET=""):
            ids = {w.id for w in production_settings(None)}
        self.assertEqual(ids, {"travelpipa.W001", "travelpipa.W002"})
        with override_settings(DEBUG=False, SECRET_KEY="k" * 10 + "Zx9-Qw8_Lp7" * 6, MERCADOPAGO_ACCESS_TOKEN="APP_USR-1",
                               MERCADOPAGO_WEBHOOK_SECRET="abc"):
            self.assertEqual(production_settings(None), [])

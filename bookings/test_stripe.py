"""Card payments with Stripe Checkout (all Stripe answers are simulated; no network)."""
import datetime
import hashlib
import hmac
import json
import time
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from bookings import stripe_pay
from bookings.models import BookingRequest, PaymentLink
from core.tests import BaseTestCase

SECRET = "whsec_test_secret"
STRIPE = override_settings(STRIPE_SECRET_KEY="sk_test_abc123", STRIPE_WEBHOOK_SECRET=SECRET,
                           MERCADOPAGO_ACCESS_TOKEN="")
MAIL = override_settings(EMAIL_ENABLED=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                         NOTIFICATION_EMAILS=["team@example.com"])
SESSION = "cs_test_a1B2c3D4e5F6g7H8i9J0"
CHECKOUT_URL = "https://checkout.stripe.com/c/pay/" + SESSION


def session(reference, amount_cents=4600, currency="brl", status="complete", payment_status="paid", sid=SESSION):
    return {"id": sid, "object": "checkout.session", "status": status, "payment_status": payment_status,
            "amount_total": amount_cents, "currency": currency, "client_reference_id": reference}


def signed(payload, secret=SECRET, ts=None):
    ts = int(ts or time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


@STRIPE
class StripeDepositTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.transfer.transfer_rates = "3: 240 / 230\n4: 280 / 270\n5: 300 / 290"
        self.transfer.group_from = 7
        self.transfer.price = Decimal("240")
        self.transfer.save()

    def staff(self):
        from django.contrib.auth import get_user_model
        return get_user_model().objects.create_superuser("chefe", "chefe@example.com", "S3cure-pass-123")

    def book(self, **extra):
        day = (timezone.localdate() + datetime.timedelta(days=15)).isoformat()
        data = self.booking_payload(experience=self.transfer.pk, trip_type="round_trip", return_date=day, **extra)
        self.client.post(reverse("bookings:request"), data)
        return BookingRequest.objects.latest("created_at")

    def deposit_page(self, booking, **query):
        return self.client.get(reverse("bookings:deposit", args=[booking.uuid]), query)

    # --- the page ------------------------------------------------------------------
    def test_card_button_only_when_stripe_is_configured(self):
        booking = self.book()
        card_url = reverse("bookings:deposit_card", args=[booking.uuid])
        page = self.deposit_page(booking)
        self.assertContains(page, card_url)
        self.assertContains(page, "by card")
        self.assertNotContains(page, "with Pix")  # Mercado Pago is off in this test
        with override_settings(STRIPE_SECRET_KEY=""):
            self.assertNotContains(self.deposit_page(booking), card_url)
            response = self.client.post(card_url)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response["Location"].endswith(reverse("bookings:deposit", args=[booking.uuid])))

    def test_browser_may_follow_the_card_form_to_stripe(self):
        # Without this, the browser silently blocks the redirect after the card button (form-action).
        page = self.deposit_page(self.book())
        form_action = next(d for d in page["Content-Security-Policy"].split(";") if "form-action" in d)
        self.assertIn("https://checkout.stripe.com", form_action)
        self.assertTrue(CHECKOUT_URL.startswith("https://checkout.stripe.com/"))

    @mock.patch.object(stripe_pay, "_call")
    def test_card_button_works_without_a_csrf_cookie(self, call):
        # Real browsers can arrive without a valid CSRF cookie (login in another tab, privacy settings).
        from django.test import Client
        booking = self.book()
        link = PaymentLink.objects.create(booking=booking, amount=Decimal("50.00"))
        call.return_value = {"id": SESSION, "url": CHECKOUT_URL}
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(reverse("bookings:deposit_card", args=[booking.uuid]),
                                     HTTP_ORIGIN="null").status_code, 303)
        self.assertEqual(strict.post(reverse("payment_card", args=[link.token]), HTTP_ORIGIN="null").status_code, 303)

    def test_card_only_by_post(self):
        booking = self.book()
        self.assertEqual(self.client.get(reverse("bookings:deposit_card", args=[booking.uuid])).status_code, 405)

    @mock.patch.object(stripe_pay, "_call")
    def test_opens_stripe_checkout_for_the_deposit(self, call):
        booking = self.book()
        call.return_value = {"id": SESSION, "url": CHECKOUT_URL}
        response = self.client.post(reverse("bookings:deposit_card", args=[booking.uuid]))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], CHECKOUT_URL)
        method, path, body = call.call_args[0][:3]
        self.assertEqual((method, path), ("POST", "/v1/checkout/sessions"))
        item = body["line_items"][0]["price_data"]
        self.assertEqual((item["currency"], item["unit_amount"]), ("brl", 4600))
        self.assertEqual(body["allowed_payment_method_types"], ["card"])
        self.assertNotIn("payment_method_types", body)  # refused by Stripe since API 2026-09-30
        self.assertEqual(body["client_reference_id"], str(booking.uuid))
        self.assertIn("stripe_session={CHECKOUT_SESSION_ID}", body["success_url"])
        encoded = dict(stripe_pay._flatten(body))
        self.assertEqual(encoded["line_items[0][price_data][unit_amount]"], "4600")
        booking.refresh_from_db()
        self.assertEqual((booking.stripe_session_id, booking.payment_status), (SESSION, "waiting"))

    @mock.patch.object(stripe_pay, "_call", side_effect=stripe_pay.StripeError("down"))
    def test_stripe_down_shows_a_friendly_message(self, _call):
        booking = self.book()
        response = self.client.post(reverse("bookings:deposit_card", args=[booking.uuid]), follow=True)
        self.assertContains(response, "We could not open the payment page right now")

    # --- coming back from Stripe ----------------------------------------------------------
    @MAIL
    @mock.patch.object(stripe_pay, "_call")
    def test_return_marks_the_deposit_paid_after_asking_stripe(self, call):
        booking = self.book()
        call.return_value = session(str(booking.uuid))
        page = self.deposit_page(booking, stripe_session=SESSION)
        call.assert_called_with("GET", f"/v1/checkout/sessions/{SESSION}")
        self.assertContains(page, "Deposit paid")
        booking.refresh_from_db()
        self.assertEqual((booking.payment_status, booking.paid_with, booking.paid_amount, booking.status),
                         ("paid", "card", Decimal("46.00"), "confirmed"))
        self.assertEqual(booking.paid_via, "Stripe (cartão)")
        self.assertTrue(any("Stripe" in m.body for m in mail.outbox))
        # Coming back again does not notify twice.
        sent = len(mail.outbox)
        self.deposit_page(booking, stripe_session=SESSION)
        self.assertEqual(len(mail.outbox), sent)

    @mock.patch.object(stripe_pay, "_call")
    def test_unpaid_short_or_foreign_sessions_are_not_trusted(self, call):
        booking = self.book()
        for answer in (session(str(booking.uuid), payment_status="unpaid", status="open"),
                       session(str(booking.uuid), amount_cents=1000),
                       session(str(booking.uuid), currency="usd"),
                       session("00000000-0000-0000-0000-000000000000")):
            call.return_value = answer
            self.deposit_page(booking, stripe_session=SESSION)
            booking.refresh_from_db()
            self.assertNotEqual(booking.payment_status, "paid", answer)

    @mock.patch.object(stripe_pay, "_call")
    def test_bad_session_ids_never_reach_stripe(self, call):
        booking = self.book()
        for bad in ("../v1/charges", "cs_test_", "pi_123", "cs_live_abc/../../x"):
            self.deposit_page(booking, stripe_session=bad)
        call.assert_not_called()

    # --- webhook ------------------------------------------------------------------------------
    def webhook(self, payload, header):
        return self.client.post(reverse("stripe_webhook"), payload, content_type="application/json",
                                HTTP_STRIPE_SIGNATURE=header)

    @mock.patch.object(stripe_pay, "_call")
    def test_webhook_needs_a_valid_signature(self, call):
        booking = self.book()
        call.return_value = session(str(booking.uuid))
        payload = json.dumps({"type": "checkout.session.completed", "data": {"object": {"id": SESSION}}}).encode()
        self.assertEqual(self.webhook(payload, signed(payload, secret="whsec_other")).status_code, 400)
        self.assertEqual(self.webhook(payload, signed(payload, ts=time.time() - 3600)).status_code, 400)
        self.assertEqual(self.webhook(payload, "").status_code, 400)
        call.assert_not_called()
        self.assertEqual(self.webhook(payload, signed(payload)).status_code, 200)
        booking.refresh_from_db()
        self.assertEqual((booking.payment_status, booking.paid_with), ("paid", "card"))

    @mock.patch.object(stripe_pay, "_call")
    def test_webhook_ignores_other_events(self, call):
        payload = json.dumps({"type": "payment_intent.created", "data": {"object": {"id": "pi_1"}}}).encode()
        self.assertEqual(self.webhook(payload, signed(payload)).status_code, 200)
        call.assert_not_called()

    def test_webhook_without_secret_refuses(self):
        payload = b'{"type": "checkout.session.completed"}'
        with override_settings(STRIPE_WEBHOOK_SECRET=""):
            self.assertEqual(self.webhook(payload, signed(payload)).status_code, 400)

    # --- payment links --------------------------------------------------------------------
    @mock.patch.object(stripe_pay, "_call")
    def test_payment_link_by_card(self, call):
        booking = self.book()
        link = PaymentLink.objects.create(booking=booking, amount=Decimal("215.00"))
        page = self.client.get(reverse("payment", args=[link.token]))
        card_url = reverse("payment_card", args=[link.token])
        self.assertContains(page, card_url)
        call.return_value = {"id": SESSION, "url": CHECKOUT_URL}
        self.assertEqual(self.client.post(card_url)["Location"], CHECKOUT_URL)
        body = call.call_args[0][2]
        self.assertEqual(body["client_reference_id"], f"pay:{link.token}")
        self.assertEqual(body["line_items"][0]["price_data"]["unit_amount"], 21500)
        call.return_value = session(f"pay:{link.token}", amount_cents=21500)
        self.client.get(reverse("payment", args=[link.token]), {"stripe_session": SESSION})
        link.refresh_from_db()
        self.assertEqual((link.status, link.paid_with, link.paid_amount), ("paid", "card", Decimal("215.00")))
        booking.refresh_from_db()
        self.assertNotEqual(booking.payment_status, "paid")  # a link never marks the deposit

    # --- what the customer agreed to pay (panel) --------------------------------------------
    @mock.patch.object(stripe_pay, "_call")
    def test_panel_shows_what_the_customer_closed_on_the_site(self, call):
        booking = self.book()
        self.assertEqual((booking.quoted_total, booking.total_price), (Decimal("460.00"), Decimal("460.00")))
        call.return_value = session(str(booking.uuid))
        self.deposit_page(booking, stripe_session=SESSION)  # deposit of R$ 46 paid by card
        booking.refresh_from_db()
        self.assertEqual((booking.deal["total"], booking.deal["paid"], booking.deal["due"]),
                         (Decimal("460.00"), Decimal("46.00"), Decimal("414.00")))
        self.client.force_login(self.staff())
        page = self.client.get(reverse("panel:booking_detail", args=[booking.pk]))
        self.assertContains(page, "O que o cliente fechou no site")
        self.assertContains(page, "R$ 460,00")
        self.assertContains(page, "R$ 414,00")
        self.assertContains(page, "Stripe (cartão)")
        trips = self.client.get(reverse("panel:trips"))
        self.assertContains(trips, "Fechou por <strong>R$ 460,00</strong>")
        self.assertNotContains(trips, "sem valor total")

    def test_group_above_the_table_asks_for_the_price(self):
        group = self.book(people=12, email="g@example.com")
        self.assertIsNone(group.total_price)
        self.client.force_login(self.staff())
        page = self.client.get(reverse("panel:booking_detail", args=[group.pk]))
        self.assertContains(page, "Sem valor definido")

    def test_old_site_bookings_get_their_total(self):
        from importlib import import_module
        from django.apps import apps
        booking = self.book()
        BookingRequest.objects.filter(pk=booking.pk).update(total_price=None)
        import_module("bookings.migrations.0031_site_total_is_agreed_total").forward(apps, None)
        booking.refresh_from_db()
        self.assertEqual(booking.total_price, Decimal("460.00"))

    # --- Google Ads purchase conversion ----------------------------------------------------
    @override_settings(GOOGLE_ADS_ENABLED=True, GOOGLE_ADS_ID="AW-1", GOOGLE_ADS_DEPOSIT_LABEL="dep")
    @mock.patch.object(stripe_pay, "_call")
    def test_paid_deposit_page_reports_the_purchase_to_google_ads(self, call):
        booking = self.book()
        page = self.deposit_page(booking)
        self.assertContains(page, 'data-deposit="AW-1/dep"')
        self.assertNotContains(page, "data-ads-purchase")  # not paid yet
        call.return_value = session(str(booking.uuid))
        page = self.deposit_page(booking, stripe_session=SESSION)
        self.assertContains(page, f'data-ads-purchase data-value="46.00" data-transaction="{booking.reference}"')

    # --- texts ------------------------------------------------------------------------------
    def test_texts_mention_card_only_when_it_is_on(self):
        home = self.client.get("/pt-br/")
        self.assertContains(home, "Você paga só o sinal, por Pix ou cartão, ao concluir a reserva")
        faq = self.client.get(reverse("core:faq"))
        self.assertContains(faq, "Stripe")
        with override_settings(STRIPE_SECRET_KEY=""):
            self.assertContains(self.client.get("/pt-br/"), "Você paga só o sinal, por Pix, ao concluir a reserva")
            self.assertNotContains(self.client.get(reverse("core:faq")), "Stripe")

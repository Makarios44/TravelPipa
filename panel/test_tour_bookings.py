"""Return voucher title, tour bookings (guide wording, no transfer fields) and children's prices."""
import datetime
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingRequest
from tours.models import Category, Experience
from tours.pricing import parse_ages, suggested_total

from .tests import PanelTestCase


class ChildPriceTests(PanelTestCase):
    def setUp(self):
        super().setUp()
        self.tour.price, self.tour.price_unit, self.tour.price_is_starting = Decimal("70"), "person", False
        self.tour.child_half_until_age, self.tour.child_free_until_age = 6, 2
        self.tour.save()

    def test_children_by_age(self):
        total, detail = suggested_total(self.tour, 4, [1, 5])  # 2 adults + free baby + half-price child
        self.assertEqual(total, Decimal("175"))
        self.assertIn("criança 5 anos: R$ 35,00", detail)
        self.assertEqual(suggested_total(self.tour, 3, [7])[0], Decimal("210"))
        self.assertEqual(parse_ages("4, 10;2"), [4, 10, 2])
        with self.assertRaises(ValueError):
            parse_ages("4, dez")

    def data(self, **extra):
        return {"source": "whatsapp", "status": "confirmed", "experience": self.tour.pk, "full_name": "Paula Reis",
                "phone": "+55 84 98765-0000", "service_language": "pt-br", "people": "2",
                "preferred_date": (timezone.localdate() + timezone.timedelta(days=2)).isoformat(),
                "pickup_time": "08:00", "pickup_place": "Pousada X", "total_price": "", "deposit_received": "14",
                **extra}

    def test_manual_tour_booking_counts_children(self):
        page = self.client.get(reverse("panel:booking_create"))
        self.assertContains(page, 'id="pricingData"')
        self.assertContains(page, "js/panel-booking.js")
        self.client.post(reverse("panel:booking_create"),
                         self.data(children_ages="5", round_trip="on", flight_number="G3 1", dropoff_place="Aero"))
        b = BookingRequest.objects.get(full_name="Paula Reis")
        self.assertEqual((b.people, b.children_ages, b.total_price), (3, "5", Decimal("175")))
        self.assertEqual(b.amount_due, Decimal("161"))
        # Tours have no return leg, flight or drop-off.
        self.assertEqual((b.round_trip, b.flight_number, b.dropoff_place), (False, "", ""))
        # Editing shows adults (people minus children).
        edit = self.client.get(reverse("panel:booking_edit", args=[b.pk]))
        self.assertEqual(edit.context["form"]["people"].value(), 2)
        detail = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertContains(detail, "crianças: 5 anos")

    def test_bad_ages(self):
        response = self.client.post(reverse("panel:booking_create"), self.data(children_ages="cinco"))
        self.assertContains(response, "Use só as idades")


@override_settings(SITE_URL="https://travelpipa.com.br")
class TourGuideTests(PanelTestCase):
    def test_tour_uses_guide_and_no_plate(self):
        b = BookingRequest.objects.create(
            experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=2), people=2,
            full_name="Rui Alves", email="", phone="+55 84 98888-1111", service_language="en", status="confirmed",
            pickup_time=datetime.time(9), pickup_place="Pousada Sol", total_price=Decimal("140"),
            driver_name="Joana")
        self.assertTrue(b.has_driver)  # a boat guide needs no plate
        detail = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertContains(detail, "Ver voucher do guia")
        self.assertNotContains(detail, "Ver voucher do motorista")
        client = self.client.get(reverse("voucher", args=[b.uuid])).content.decode()
        self.assertIn("Guide", client)
        self.assertNotIn("Driver", client)
        self.assertNotIn("Plate", client)


@override_settings(SITE_URL="https://travelpipa.com.br")
class ReturnTitleTests(PanelTestCase):
    def test_return_voucher_title_is_reversed(self):
        transfers = Category.objects.create(name_en="Transfers", slug="transfers-t", is_transfer=True)
        exp = Experience.objects.create(category=transfers, title_en="Transfer Natal Airport ↔ Pipa",
                                        title_pt="Transfer Aeroporto de Natal ↔ Pipa")
        b = BookingRequest.objects.create(
            experience=exp, preferred_date=timezone.localdate() + timezone.timedelta(days=1), people=2,
            full_name="Ana Lima", phone="+55 84 98888-2222", service_language="pt-br", status="confirmed",
            round_trip=True, return_date=timezone.localdate() + timezone.timedelta(days=5),
            pickup_time=datetime.time(14), return_time=datetime.time(10), pickup_place="Aeroporto de Natal",
            dropoff_place="Pousada Sol, Pipa", total_price=Decimal("460"))
        go = self.client.get(reverse("voucher", args=[b.uuid])).content.decode()
        back = self.client.get(reverse("voucher", args=[b.uuid]) + "?trecho=volta").content.decode()
        self.assertIn("Transfer Aeroporto de Natal → Pipa", go)
        self.assertIn("Transfer Pipa → Aeroporto de Natal", back)


@override_settings(SITE_URL="https://travelpipa.com.br")
class TourHasNoTransferFieldsTests(PanelTestCase):
    def test_no_destination_or_flight_for_tours(self):
        b = BookingRequest.objects.create(
            experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=2), people=2,
            full_name="Rui Alves", phone="+55 84 98888-1111", service_language="pt-br", status="confirmed",
            pickup_time=datetime.time(9), pickup_place="Pousada Sol", dropoff_place="Aeroporto",
            flight_number="G3 1234", total_price=Decimal("140"))
        detail = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertNotContains(detail, 'name="vch-flight_number"')
        self.assertNotContains(detail, 'name="vch-dropoff_place"')
        self.assertContains(detail, "Horário do passeio")
        self.client.post(reverse("panel:booking_detail", args=[b.pk]),
                         {"form": "voucher", "action": "save", "vch-pickup_time": "10:00",
                          "vch-pickup_place": "Praia do Amor", "vch-total_price": "140"})
        b.refresh_from_db()
        self.assertEqual(b.pickup_place, "Praia do Amor")
        page = self.client.get(reverse("voucher", args=[b.uuid])).content.decode()
        self.assertNotIn("G3 1234", page)
        self.assertNotIn("Aeroporto", page)
        self.assertIn("Encontro / busca", page)

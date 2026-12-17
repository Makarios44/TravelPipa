"""Return voucher title, tour bookings (guide wording, no transfer fields) and children's prices."""
import datetime
from unittest import mock
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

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


class ClientServicesTests(PanelTestCase):
    def setUp(self):
        super().setUp()
        transfers = Category.objects.create(name_en="Transfers", slug="transfers-g", is_transfer=True)
        self.transfer = Experience.objects.create(category=transfers, title_en="Transfer Natal Airport ↔ Pipa",
                                                  title_pt="Transfer Aeroporto de Natal ↔ Pipa")
        self.main = BookingRequest.objects.create(
            experience=self.transfer, preferred_date=timezone.localdate() + timezone.timedelta(days=3), people=2,
            full_name="Clara Dias", phone="+55 84 98888-3333", email="clara@example.com", service_language="en",
            status="confirmed", round_trip=True, return_date=timezone.localdate() + timezone.timedelta(days=7),
            pickup_time=datetime.time(14), pickup_place="Aeroporto de Natal", dropoff_place="Pousada Sol",
            flight_number="G3 1234", total_price=Decimal("460"), deposit_received=Decimal("46"))

    def test_transfer_page_says_transfer_and_shows_both_legs(self):
        page = self.client.get(reverse("panel:booking_detail", args=[self.main.pk]))
        self.assertContains(page, '<i class="bi bi-car-front"></i> Transfer</h2>', html=False)
        self.assertNotContains(page, "<dt>Passeio</dt>")
        self.assertContains(page, "Voo G3 1234")
        self.assertContains(page, 'class="leg-box', count=2)

    def test_add_tour_to_transfer_client(self):
        url = reverse("panel:booking_create") + f"?para={self.main.pk}"
        form_page = self.client.get(url)
        self.assertContains(form_page, "Adicionar serviço para Clara Dias")
        self.assertEqual(form_page.context["form"]["phone"].value(), "+55 84 98888-3333")
        self.tour.price, self.tour.price_unit = Decimal("70"), "person"
        self.tour.save()
        self.client.post(url, {
            "source": "whatsapp", "status": "confirmed", "experience": self.tour.pk, "full_name": "Clara Dias",
            "phone": "+55 84 98888-3333", "email": "clara@example.com", "service_language": "en", "people": "2",
            "preferred_date": (timezone.localdate() + timezone.timedelta(days=4)).isoformat(),
            "pickup_time": "08:00", "pickup_place": "Pousada Sol", "total_price": "", "deposit_received": ""})
        extra = BookingRequest.objects.exclude(pk=self.main.pk).get(full_name="Clara Dias")
        self.assertEqual(extra.parent, self.main)
        self.assertEqual(extra.total_price, Decimal("140"))
        # Adding from the extra still attaches to the first booking.
        self.client.get(reverse("panel:booking_create") + f"?para={extra.pk}")
        page = self.client.get(reverse("panel:booking_detail", args=[extra.pk]))
        self.assertEqual([s.pk for s in page.context["group"]], [self.main.pk, extra.pk])
        self.assertEqual(page.context["group_total"], Decimal("600"))
        self.assertEqual(page.context["group_due"], Decimal("554"))
        self.assertContains(page, "Serviços e financeiro")


class ClientAmountsTests(ClientServicesTests):
    def test_each_service_keeps_its_own_values(self):
        extra = BookingRequest.objects.create(
            parent=self.main, experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=4),
            people=2, full_name="Clara Dias", phone="+55 84 98888-3333", service_language="en", status="confirmed",
            pickup_time=datetime.time(8), pickup_place="Pousada Sol")
        url = reverse("panel:client_amounts", args=[extra.pk])
        self.client.post(url, {f"total_{self.main.pk}": "460", f"partner_{self.main.pk}": "180",
                               f"deposit_{self.main.pk}": "46",
                               f"total_{extra.pk}": "650,00", f"partner_{extra.pk}": "500", f"deposit_{extra.pk}": "13"})
        self.main.refresh_from_db(); extra.refresh_from_db()
        self.assertEqual((self.main.driver_amount, self.main.commission), (Decimal("180"), Decimal("280")))
        self.assertEqual((extra.total_price, extra.driver_amount, extra.commission), (Decimal("650"), Decimal("500"), Decimal("150")))
        page = self.client.get(reverse("panel:booking_detail", args=[extra.pk]))
        self.assertEqual(page.context["group_due"], Decimal("414") + Decimal("637"))
        self.assertEqual(page.context["group_commission"], Decimal("430"))
        self.assertContains(page, f'id="svc-{self.main.pk}"')
        self.assertContains(page, f'id="svc-{extra.pk}" open')  # the page's own service starts open
        self.assertContains(page, "Fechar este transfer")
        self.assertContains(page, "Fechar este passeio")
        # A partner amount bigger than the sale is refused.
        self.client.post(url, {f"total_{extra.pk}": "650", f"partner_{extra.pk}": "700"})
        extra.refresh_from_db()
        self.assertEqual(extra.driver_amount, Decimal("500"))

    def test_pasted_flight_notes_are_tidy(self):
        self.main.notes = "Data:\n03/12/2026\nVoo:\nOrigem:\nAEP\nDestino:\nNAT\nChegada:\n03:25"
        self.main.save()
        page = self.client.get(reverse("panel:booking_detail", args=[self.main.pk]))
        self.assertContains(page, "Data: 03/12/2026<br>Voo: Origem AEP · Destino NAT · Chegada 03:25")


class CommissionRuleTests(ClientServicesTests):
    def test_commission_per_person_and_closing_one_service(self):
        self.tour.commission_per_person = Decimal("50")
        self.tour.save()
        extra = BookingRequest.objects.create(
            parent=self.main, experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=4),
            people=2, full_name="Clara Dias", phone="+55 84 98888-3333", service_language="en", status="confirmed",
            pickup_time=datetime.time(8), pickup_place="Pousada Sol", total_price=Decimal("700"))
        # R$ 350 per person, R$ 50 commission per person: R$ 100 for the agency, R$ 600 for the partner.
        self.assertEqual((extra.commission, extra.partner_amount), (Decimal("100"), Decimal("600")))
        page = self.client.get(reverse("panel:booking_detail", args=[extra.pk]))
        self.assertContains(page, "R$ 50,00 por pessoa × 2 = R$ 100,00 de comissão")
        # Typing the transfer's commission sets what the driver keeps.
        self.client.post(reverse("panel:client_amounts", args=[extra.pk]),
                         {"only": self.main.pk, f"total_{self.main.pk}": "460", f"commission_{self.main.pk}": "280",
                          f"partner_{self.main.pk}": "180"})
        self.main.refresh_from_db()
        self.assertEqual(self.main.driver_amount, Decimal("180"))
        # Closing the transfer leaves the tour open.
        self.client.post(reverse("panel:booking_finance", args=[self.main.pk]),
                         {"action": "confirm", "received": "234", "next": f"/gestao/reservas/{extra.pk}/"})
        self.main.refresh_from_db(); extra.refresh_from_db()
        self.assertIsNotNone(self.main.commission_received_at)
        self.assertIsNone(extra.commission_received_at)
        self.assertEqual(extra.commission_to_complete, Decimal("100"))

    def test_der_only_for_transfers_and_kind_tabs(self):
        tour = BookingRequest.objects.create(
            experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=4), people=2,
            full_name="Beto Passeio", phone="+55 84 98888-4444", service_language="pt-br", status="confirmed")
        self.assertNotContains(self.client.get(reverse("panel:booking_detail", args=[tour.pk])), "drv-vehicle_der")
        self.assertContains(self.client.get(reverse("panel:booking_detail", args=[self.main.pk])), "drv-vehicle_der")
        transfers = self.client.get(reverse("panel:bookings") + "?tipo=transfer&status=all")
        tours = self.client.get(reverse("panel:bookings") + "?tipo=passeio&status=all")
        self.assertContains(transfers, "Clara Dias")
        self.assertNotContains(transfers, "Beto Passeio")
        self.assertContains(tours, "Beto Passeio")
        self.assertNotContains(tours, "Clara Dias")


class TransportOptionTests(PanelTestCase):
    def test_with_transport_and_child_ages(self):
        self.tour.price, self.tour.price_unit, self.tour.transport_extra_per_person = Decimal("325"), "person", Decimal("25")
        self.tour.child_free_until_age, self.tour.child_half_until_age = 6, 12
        self.tour.save()
        # 2 adults with transport (350) + child 10 (half of 350) + child 4 (free)
        self.assertEqual(suggested_total(self.tour, 4, [10, 4], with_transport=True)[0], Decimal("875"))
        self.assertEqual(suggested_total(self.tour, 2)[0], Decimal("650"))
        self.client.post(reverse("panel:booking_create"), {
            "source": "whatsapp", "status": "confirmed", "experience": self.tour.pk, "full_name": "Lia Rocha",
            "phone": "+55 84 98765-1111", "service_language": "pt-br", "people": "2", "children_ages": "10",
            "with_transport": "on", "preferred_date": (timezone.localdate() + timezone.timedelta(days=2)).isoformat(),
            "pickup_time": "11:15", "pickup_place": "Pousada X", "total_price": ""})
        b = BookingRequest.objects.get(full_name="Lia Rocha")
        self.assertEqual((b.with_transport, b.total_price), (True, Decimal("875")))


class TransportPricesOnSiteTests(PanelTestCase):
    def test_site_shows_both_prices(self):
        self.tour.price, self.tour.price_unit, self.tour.transport_extra_per_person = Decimal("325"), "person", Decimal("25")
        self.tour.save()
        with translation.override("en"):
            page = self.client.get(self.tour.get_absolute_url()).content.decode()
        self.assertIn("350 with pick-up at your hotel", page)
        self.assertIn("325 without transport", page)
        with translation.override("pt-br"):
            page = self.client.get(self.tour.get_absolute_url()).content.decode()
        self.assertIn("R$ 350 buscando no seu hotel", page)
        self.assertIn("R$ 325 sem transporte", page)


class FixedCommissionTests(ClientServicesTests):
    def test_fixed_commission_per_trip_vehicle_and_booking(self):
        self.transfer.commission_fixed = Decimal("30")
        self.transfer.save()
        self.main.refresh_from_db()
        # Round trip = 2 trips × R$ 30; the driver keeps the rest.
        self.assertEqual((self.main.commission, self.main.partner_amount), (Decimal("60"), Decimal("400")))
        page = self.client.get(reverse("panel:booking_detail", args=[self.main.pk]))
        self.assertContains(page, "R$ 30,00 fixo × 2 viagens (ida e volta) = R$ 60,00 de comissão")
        # Per-vehicle tour: R$ 40 per quad, 2 per quad → 3 people = 2 quads.
        self.tour.price, self.tour.price_unit, self.tour.people_per_vehicle = Decimal("300"), "vehicle", 2
        self.tour.commission_fixed = Decimal("40")
        self.tour.save()
        quad = BookingRequest.objects.create(
            experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=4), people=3,
            full_name="Quad", phone="+55 84 98888-5555", service_language="pt-br", status="confirmed",
            total_price=Decimal("600"))
        self.assertEqual(quad.commission, Decimal("80"))
        # Per-person wins over fixed; a typed driver amount wins over both.
        self.tour.commission_per_person = Decimal("10")
        self.tour.save()
        quad.refresh_from_db()
        self.assertEqual(quad.commission, Decimal("30"))
        quad.driver_amount = Decimal("500")
        self.assertEqual(quad.commission, Decimal("100"))


@override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token")
class DepositIsCommissionTests(ClientServicesTests):
    def test_deposit_is_the_commission(self):
        from bookings.mercadopago import deposit_for, deposit_hint
        from panel.forms import BookingUpdateForm
        # No commission set: still 10%.
        self.assertEqual(deposit_for(Decimal("460"), self.transfer, 2, True), Decimal("46.00"))
        # Transfer with R$ 50 fixed per trip: round trip = R$ 100 to book.
        self.transfer.commission_fixed = Decimal("50")
        self.transfer.save()
        self.assertEqual(deposit_for(Decimal("460"), self.transfer, 2, True), Decimal("100.00"))
        self.assertEqual(deposit_for(Decimal("230"), self.transfer, 2, False), Decimal("50.00"))
        self.assertIn("50", deposit_hint(self.transfer))
        # Tour with R$ 50 per person, even with a "from" price: 2 people = R$ 100.
        self.tour.price, self.tour.price_unit, self.tour.price_is_starting = Decimal("350"), "person", True
        self.tour.commission_per_person = Decimal("50")
        self.tour.save()
        self.assertEqual(deposit_for(None, self.tour, 2), Decimal("100.00"))
        self.assertEqual(deposit_for(Decimal("70"), self.tour, 2), Decimal("70.00"))  # never more than the sale
        # The panel suggests the commission as the deposit.
        self.main.refresh_from_db()
        form = BookingUpdateForm(instance=self.main)
        self.assertEqual(form.initial["deposit_amount"], Decimal("100"))
        self.assertIn("sinal sugerido", form.fields["deposit_amount"].help_text)


class ExpensesAndProfitTests(ClientServicesTests):
    def test_net_profit_ads_cost_and_shortfall(self):
        from bookings.models import Expense
        month = self.main.preferred_date.strftime("%Y-%m")
        BookingRequest.objects.filter(pk=self.main.pk).update(source="google_ads")
        sales = reverse("panel:sales") + f"?mes={month}"
        self.client.post(reverse("panel:expense_add"), {"mes": month, "category": "google_ads",
                                                         "date": self.main.preferred_date.isoformat(),
                                                         "amount": "210,00", "description": "Novembro"})
        self.client.post(reverse("panel:expense_add"), {"mes": month, "category": "mercado_pago",
                                                         "date": self.main.preferred_date.isoformat(), "amount": "3"})
        self.client.post(reverse("panel:expense_add"), {"mes": month, "category": "other",
                                                         "date": "xx", "amount": "5"})  # refused
        self.assertEqual(Expense.objects.count(), 2)
        # Closing the transfer: R$ 50 agreed (fixed per trip × 2), only R$ 80 came in → warning.
        self.transfer.commission_fixed = Decimal("50")
        self.transfer.save()
        response = self.client.post(reverse("panel:booking_finance", args=[self.main.pk]),
                                    {"action": "confirm", "earned": "80", "next": sales}, follow=True)
        self.assertContains(response, "R$ 20,00 a menos que o combinado")
        self.main.refresh_from_db()
        self.assertEqual((self.main.commission_expected, self.main.commission_shortfall),
                         (Decimal("100"), Decimal("20")))
        page = self.client.get(sales)
        self.assertEqual(page.context["expenses_total"], Decimal("213"))
        self.assertEqual(page.context["net"], Decimal("80") - Decimal("213"))
        self.assertEqual(page.context["ads"]["per_client"], Decimal("210.00"))
        self.assertContains(page, "Recebido menos que o combinado")
        self.client.post(reverse("panel:expense_delete", args=[Expense.objects.first().pk]))
        self.assertEqual(Expense.objects.count(), 1)

    def test_faq_explains_intermediation(self):
        with translation.override("pt-br"):
            page = self.client.get(reverse("core:faq"))
        self.assertContains(page, "A TravelPipa faz os transfers e passeios?")
        self.assertNotContains(page, "90%")


class FixedCommissionWithRatesTests(ClientServicesTests):
    """Regression: a transfer with a price table and a fixed commission broke Sales (q.cars is a list)."""

    def test_sales_with_transfer_rates_and_fixed_commission(self):
        self.transfer.transfer_rates = "3: 240 / 230\n4: 280 / 270\n5: 300 / 290"
        self.transfer.commission_fixed = Decimal("30")
        self.transfer.save()
        self.main.refresh_from_db()
        self.assertEqual(self.main.commission_by_rule, Decimal("60"))  # 1 car, round trip
        month = self.main.preferred_date.strftime("%Y-%m")
        self.assertEqual(self.client.get(reverse("panel:sales") + f"?mes={month}").status_code, 200)
        self.assertEqual(self.client.get(reverse("panel:booking_detail", args=[self.main.pk])).status_code, 200)
        from tours.pricing import commission_for
        self.assertEqual(commission_for(self.transfer, 6, True)[0], Decimal("120"))  # 2 cars × 2 trips
        with translation.override("pt-br"):
            self.assertEqual(self.client.get(reverse("bookings:request")).status_code, 200)


@override_settings(RECEIPT_NAME="Fulano de Tal", RECEIPT_CPF="123.456.789-09", RECEIPT_CITY="Natal/RN",
                   SITE_URL="https://travelpipa.com.br")
class ReceiptTests(ClientServicesTests):
    def test_receipt_page_and_panel_buttons(self):
        from bookings.receipt import masked_cpf
        self.assertEqual(masked_cpf("12345678909"), "***.456.789-**")
        url = reverse("receipt", args=[self.main.uuid])
        # English customer, R$ 46 deposit typed in the panel, R$ 414 left for the driver.
        page = self.client.get(url).content.decode()
        self.assertIn("I received from Clara Dias the amount of R$", page)
        self.assertIn("46", page)
        self.assertIn("***.456.789-**", page)
        self.assertNotIn("123.456.789-09", page)
        self.assertIn("directly to the partner driver", page)
        self.assertIn("Print or save as PDF", page)
        # Linked from the voucher and from the panel.
        self.assertIn(url, self.client.get(reverse("voucher", args=[self.main.uuid])).content.decode())
        detail = self.client.get(reverse("panel:booking_detail", args=[self.main.pk]))
        self.assertContains(detail, "Recibo do sinal")
        self.assertContains(detail, "https://travelpipa.com.br" + url)
        # Portuguese tour customer.
        self.main.service_language = "pt-br"
        self.main.save()
        self.assertIn("Recebi de Clara Dias a quantia de R$", self.client.get(url).content.decode())

    def test_no_receipt_without_deposit_or_when_cancelled(self):
        url = reverse("receipt", args=[self.main.uuid])
        BookingRequest.objects.filter(pk=self.main.pk).update(deposit_received=None)
        self.assertEqual(self.client.get(url).status_code, 404)
        BookingRequest.objects.filter(pk=self.main.pk).update(deposit_received=Decimal("46"), status="cancelled")
        self.assertEqual(self.client.get(url).status_code, 404)

    @override_settings(RECEIPT_NAME="")
    def test_not_configured(self):
        self.assertEqual(self.client.get(reverse("receipt", args=[self.main.uuid])).status_code, 404)
        self.assertContains(self.client.get(reverse("panel:booking_detail", args=[self.main.pk])),
                            "configure RECEIPT_NAME")


@override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token", SITE_URL="https://travelpipa.com.br",
                   NOTIFY_EMAILS=[], TELEGRAM_BOT_TOKEN="")
class BookingLinkTests(PanelTestCase):
    def make_link(self, experience=None, **extra):
        self.tour.commission_per_person = Decimal("50")
        self.tour.save()
        data = {"experience": (experience or self.tour).pk, "service_language": "en", "source": "whatsapp",
                "total_price": "700", "full_name": "Ana Souza", "phone": "(84) 98888-7777",
                "expires_on": (timezone.localdate() + timezone.timedelta(days=7)).isoformat(), **extra}
        response = self.client.post(reverse("panel:booking_links"), data, follow=True)
        from bookings.models import BookingLink
        return BookingLink.objects.order_by("pk").last(), response

    def path(self, link):
        from bookings import booking_link as links
        return links.url(link).replace("https://travelpipa.com.br", "")

    def test_customer_picks_date_and_people(self):
        from bookings import booking_link as links
        link, page = self.make_link()
        self.assertContains(page, "Link pronto")
        self.assertIn("wa.me/5584988887777", page.content.decode())
        self.assertIn("pick the date", links.message(link))
        path = self.path(link)
        self.assertTrue(path.startswith("/en/"))
        customer = self.client.get(path)
        self.assertContains(customer, "Confirm your booking")
        self.assertContains(customer, 'name="preferred_date"')
        self.assertContains(customer, 'name="people"')
        self.assertNotContains(customer, "Flight code")  # a tour, not a transfer
        day = (timezone.localdate() + timezone.timedelta(days=3)).isoformat()
        # A past date is refused.
        past = self.client.post(path, {"preferred_date": "2020-01-01", "people": "3", "full_name": "Ana Souza",
                                       "phone": "1", "hotel_name": "X", "consent": "on"})
        self.assertContains(past, "Pick a date from today on")
        response = self.client.post(path, {"preferred_date": day, "pickup_time": "09:00", "people": "3",
                                           "full_name": "Ana Souza", "phone": "+55 84 98888-7777",
                                           "email": "ana@example.com", "hotel_name": "Pousada Sol",
                                           "hotel_address": "Rua do Céu, 10", "notes": "", "consent": "on"})
        b = BookingRequest.objects.get(full_name="Ana Souza")
        self.assertRedirects(response, reverse("bookings:deposit", args=[b.uuid]), fetch_redirect_response=False)
        # Deposit from the people the customer picked: R$ 50 × 3.
        self.assertEqual((b.status, b.total_price, b.deposit_amount, b.people, b.preferred_date.isoformat()),
                         ("confirmed", Decimal("700"), Decimal("150"), 3, day))
        self.assertEqual(b.pickup_place, "Pousada Sol — Rua do Céu, 10")
        link.refresh_from_db()
        self.assertEqual(link.booking, b)
        self.client.post(path, {"preferred_date": day, "people": "2", "full_name": "Outro", "phone": "1",
                                "hotel_name": "X", "consent": "on"})
        self.assertEqual(BookingRequest.objects.filter(link__isnull=False).count(), 1)
        self.assertContains(self.client.get(path), "already been confirmed")

    def test_airport_transfer_asks_route_hotel_and_flight(self):
        transfers = Category.objects.create(name_en="Transfers", slug="transfers-l", is_transfer=True)
        exp = Experience.objects.create(category=transfers, title_en="Transfer Natal Airport ↔ Pipa",
                                        title_pt="Transfer Aeroporto de Natal ↔ Pipa", commission_fixed=Decimal("50"))
        link, _ = self.make_link(experience=exp, total_price="460", service_language="pt-br")
        path = self.path(link)
        page = self.client.get(path)
        for text in ("Aeroporto de Natal → Pipa", "Pipa → Aeroporto de Natal", "Nome do hotel ou pousada",
                     "Endereço do hotel", "Código do voo (ex.: G3 1234)", "Código do voo da volta",
                     "Horário de chegada do voo", "Quantas malas", "cadeirinha"):
            self.assertContains(page, text)
        day = timezone.localdate() + timezone.timedelta(days=3)
        base = {"direction": "ab", "preferred_date": day.isoformat(), "people": "2", "full_name": "Rui",
                "phone": "+55 84 9", "hotel_name": "Pousada Sol", "hotel_address": "Rua A, 1", "consent": "on"}
        back = self.client.post(path, {**base, "round_trip": "round"})
        self.assertContains(back, "Informe a data da volta")
        missing = self.client.post(path, {**base, "hotel_address": ""})
        self.assertEqual(missing.status_code, 200)  # the hotel address is required
        self.client.post(path, {**base, "pickup_time": "14:35", "round_trip": "round",
                                "return_date": (day + timezone.timedelta(days=5)).isoformat(),
                                "flight_number": "G3 1234", "return_flight_number": "G3 1235",
                                "luggage": "3", "child_seat": "on"})
        b = BookingRequest.objects.get(full_name="Rui")
        self.assertEqual((b.round_trip, b.flight_number, b.return_flight_number, b.deposit_amount),
                         (True, "G3 1234", "G3 1235", Decimal("100")))  # R$ 50 × 2 trips
        self.assertEqual((b.pickup_place, b.dropoff_place), ("Aeroporto de Natal", "Pousada Sol — Rua A, 1"))
        self.assertIn("Malas: 3", b.notes)
        self.assertIn("Cadeirinha", b.notes)

    def test_transfer_to_the_airport_and_between_addresses(self):
        transfers = Category.objects.create(name_en="Transfers", slug="transfers-m", is_transfer=True)
        airport = Experience.objects.create(category=transfers, title_en="Transfer Natal Airport ↔ Pipa",
                                            title_pt="Transfer Aeroporto de Natal ↔ Pipa")
        link, _ = self.make_link(experience=airport, total_price="230", service_language="pt-br")
        day = (timezone.localdate() + timezone.timedelta(days=3)).isoformat()
        self.client.post(self.path(link), {"direction": "ba", "preferred_date": day, "people": "2",
                                           "full_name": "Saida", "phone": "1", "hotel_name": "Hotel Mar",
                                           "hotel_address": "Av. B, 2", "consent": "on"})
        b = BookingRequest.objects.get(full_name="Saida")
        self.assertEqual((b.pickup_place, b.dropoff_place), ("Hotel Mar — Av. B, 2", "Aeroporto de Natal"))
        road = Experience.objects.create(category=transfers, title_en="Transfer Pipa ↔ Ponta Negra (Natal)",
                                         title_pt="Transfer Pipa ↔ Ponta Negra (Natal)")
        link, _ = self.make_link(experience=road, total_price="210", service_language="pt-br")
        page = self.client.get(self.path(link))
        self.assertContains(page, "Endereço de busca")
        self.assertNotContains(page, "Código do voo")
        self.client.post(self.path(link), {"direction": "ba", "preferred_date": day, "people": "2",
                                           "full_name": "Estrada", "phone": "1", "pickup_place": "Hotel PN",
                                           "dropoff_place": "Pousada Pipa", "consent": "on"})
        b = BookingRequest.objects.get(full_name="Estrada")
        self.assertEqual((b.pickup_place, b.dropoff_place), ("Hotel PN", "Pousada Pipa"))

    def test_expired_and_validation(self):
        link, page = self.make_link(deposit_amount="800")
        self.assertContains(page, "O sinal não pode ser maior")
        from bookings.models import BookingLink
        self.assertEqual(BookingLink.objects.count(), 0)
        link, _ = self.make_link(deposit_amount="0")
        self.assertIsNone(link.deposit)  # 0 = nothing to pay online
        BookingLink.objects.filter(pk=link.pk).update(expires_on=timezone.localdate() - timezone.timedelta(days=1))
        self.assertContains(self.client.get(self.path(link)), "expired")


MP_ON = override_settings(MERCADOPAGO_ACCESS_TOKEN="APP_USR-test-token", MERCADOPAGO_WEBHOOK_SECRET="")
PREF = {"id": "pref-9", "init_point": "https://www.mercadopago.com.br/checkout/v1/redirect?pref_id=pref-9"}


@MP_ON
class PaymentLinkTests(PanelTestCase):
    def setUp(self):
        super().setUp()
        self.as_transfer()
        self.booking = BookingRequest.objects.create(
            experience=self.tour, preferred_date=timezone.localdate() + timezone.timedelta(days=5), people=2,
            full_name="Ana Souza", phone="+55 84 99999-9999", service_language="pt-br", status="confirmed",
            total_price=Decimal("460"), deposit_received=Decimal("50"))

    def add(self, amount="200", description="restante do transfer"):
        from bookings.models import PaymentLink
        response = self.client.post(reverse("panel:payment_link_add", args=[self.booking.pk]),
                                    {"amount": amount, "description": description}, follow=True)
        return PaymentLink.objects.order_by("pk").last(), response

    def mp_payment(self, link, status="approved", amount="200.00"):
        return {"id": 555, "status": status, "transaction_amount": float(amount), "currency_id": "BRL",
                "external_reference": link.external_reference}

    def test_team_creates_a_link_and_sends_it(self):
        from bookings import payment_link as payments
        link, page = self.add("200,00")
        self.assertEqual((link.amount, link.description, link.status), (Decimal("200"), "restante do transfer", "waiting"))
        self.assertContains(page, "Link de pagamento de R$ 200,00 criado")
        self.assertContains(page, "wa.me/5584999999999")
        msg = payments.message(link)
        self.assertIn("pagar R$ 200 (restante do transfer)", msg)
        self.assertIn(f"/pagar/{link.token}/", msg)
        # The amount field suggests what is still due (460 - 50).
        self.assertContains(page, 'value="410,00"')

    def test_invalid_amount_and_offline(self):
        from bookings.models import PaymentLink
        _, page = self.add("abc")
        self.assertContains(page, "Digite o valor do link de pagamento")
        with override_settings(MERCADOPAGO_ACCESS_TOKEN=""):
            _, page = self.add("100")
        self.assertContains(page, "não está configurado")
        self.assertFalse(PaymentLink.objects.exists())

    def test_customer_pays_and_the_balance_drops(self):
        from unittest import mock

        from bookings import mercadopago
        link, _ = self.add()
        page_url = reverse("payment", args=[link.token])
        self.client.logout()
        with mock.patch.object(mercadopago, "_call", return_value=PREF) as call:
            page = self.client.get(page_url)
            self.client.get(page_url)
        self.assertEqual(call.call_count, 1)  # the Mercado Pago link is created once
        body = call.call_args.args[2]
        self.assertEqual(body["external_reference"], f"pay:{link.token}")
        self.assertEqual(body["items"][0]["unit_price"], 200.0)
        self.assertContains(page, "Pagar R$ 200 com Pix")
        self.assertContains(page, PREF["init_point"])
        # A smaller payment is not accepted as paid.
        with mock.patch.object(mercadopago, "_call", return_value=self.mp_payment(link, amount="20")):
            self.client.get(page_url + "?payment_id=555&status=approved")
        link.refresh_from_db()
        self.assertEqual(link.status, "in_process")
        # Webhook: Mercado Pago confirms the payment.
        with mock.patch.object(mercadopago, "_call", return_value=self.mp_payment(link)), \
                mock.patch("core.telegram.send") as tg:
            r = self.client.post(reverse("mercadopago_webhook"), data='{"type": "payment", "data": {"id": "555"}}',
                                 content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Link de pagamento pago", tg.call_args.args[0])
        link.refresh_from_db()
        self.assertEqual((link.status, link.paid_amount), ("paid", Decimal("200")))
        self.assertContains(self.client.get(page_url), "Pagamento recebido. Obrigado!")
        # Deposit 50 + link 200: the driver collects 210 on the day; the deposit itself is unchanged.
        b = BookingRequest.objects.get(pk=self.booking.pk)
        self.assertEqual((b.deposit_paid, b.links_paid, b.client_paid, b.amount_due),
                         (Decimal("50"), Decimal("200"), Decimal("250"), Decimal("210")))
        # The booking deposit is untouched by a link payment.
        self.assertEqual(b.payment_status, "")

    def test_closing_counts_only_the_commission(self):
        from bookings.models import PaymentLink
        PaymentLink.objects.create(booking=self.booking, amount=Decimal("200"), status="paid",
                                   paid_amount=Decimal("200"))
        self.client.post(reverse("panel:booking_finance", args=[self.booking.pk]),
                         {"action": "confirm", "earned": "100"})
        b = BookingRequest.objects.get(pk=self.booking.pk)
        # Commission 100 = what entered the till; the link money (200) belongs to the driver.
        self.assertEqual((b.commission, b.cash_in, b.driver_amount), (Decimal("100"), Decimal("100"), Decimal("360")))

    def test_link_payment_owed_to_driver(self):
        from bookings.models import PaymentLink
        self.tour.commission_fixed = Decimal("100")
        self.tour.save()
        PaymentLink.objects.create(booking=self.booking, amount=Decimal("410"), status="paid",
                                   paid_amount=Decimal("410"))
        b = BookingRequest.objects.get(pk=self.booking.pk)
        # Customer paid everything to TravelPipa: nothing due on the day, the agency passes 360 to the driver.
        self.assertEqual((b.amount_due, b.commission_to_complete), (Decimal("0"), Decimal("-360")))
        page = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertContains(page, "Você devolve ao motorista")
        self.assertContains(page, "Pago pelo link")

    def test_cancel_unpaid_only(self):
        from bookings.models import PaymentLink
        link, _ = self.add()
        self.client.post(reverse("panel:payment_link_cancel", args=[link.pk]))
        link.refresh_from_db()
        self.assertEqual(link.status, "cancelled")
        self.client.logout()
        self.assertContains(self.client.get(reverse("payment", args=[link.token])), "foi cancelado")
        paid = PaymentLink.objects.create(booking=self.booking, amount=Decimal("10"), status="paid")
        self.client.force_login(self.staff)
        self.client.post(reverse("panel:payment_link_cancel", args=[paid.pk]))
        paid.refresh_from_db()
        self.assertEqual(paid.status, "paid")

    def test_unknown_or_foreign_references_are_ignored(self):
        from unittest import mock

        from bookings import mercadopago
        link, _ = self.add()
        bogus = {"id": 1, "status": "approved", "transaction_amount": 200.0, "currency_id": "BRL",
                 "external_reference": "pay:not-a-uuid"}
        with mock.patch.object(mercadopago, "_call", return_value=bogus):
            self.assertEqual(mercadopago.sync_payment("1"), (None, False))
        # A link payment never marks the booking deposit as paid on the deposit page.
        with mock.patch.object(mercadopago, "_call", return_value=self.mp_payment(link)):
            self.assertEqual(mercadopago.sync_payment("555", expected_booking=self.booking), (None, False))

    def test_panel_requires_staff(self):
        self.client.logout()
        r = self.client.post(reverse("panel:payment_link_add", args=[self.booking.pk]), {"amount": "10"})
        self.assertEqual(r.status_code, 302)
        from bookings.models import PaymentLink
        self.assertFalse(PaymentLink.objects.exists())


class ConcludeContactedTests(PanelTestCase):
    def test_a_contacted_booking_can_be_concluded(self):
        b = BookingRequest.objects.create(experience=self.tour, preferred_date=timezone.localdate(), people=2,
                                          full_name="Matheus", phone="1", status="contacted")
        page = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertContains(page, reverse("panel:trip_leg", args=[b.pk, "unica"]))
        self.client.post(reverse("panel:trip_leg", args=[b.pk, "unica"]))
        b.refresh_from_db()
        self.assertEqual(b.status, "done")


MAIL_ON = override_settings(EMAIL_ENABLED=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")


@MAIL_ON
class BookingEmailTests(PanelTestCase):
    def setUp(self):
        super().setUp()
        self.booking = BookingRequest.objects.create(
            experience=self.tour, preferred_date=datetime.date(2026, 12, 20), people=2, full_name="Ana Souza",
            email="ana@example.com", phone="+55 84 99999-9999", service_language="en", status="confirmed",
            total_price=Decimal("300"), deposit_received=Decimal("40"))
        self.url = reverse("panel:booking_email", args=[self.booking.pk])

    def test_templates_in_the_customer_language(self):
        page = self.client.get(self.url + "?modelo=confirm")
        self.assertContains(page, "Booking confirmed — " + self.booking.reference)
        self.assertContains(page, "Your booking is confirmed")
        self.assertContains(page, "Balance, paid on the day: R$ 260")
        detail = self.client.get(reverse("panel:booking_detail", args=[self.booking.pk]))
        self.assertContains(detail, self.url)

    def test_payment_link_template(self):
        from bookings.models import PaymentLink
        link = PaymentLink.objects.create(booking=self.booking, amount=Decimal("260"))
        page = self.client.get(self.url + f"?modelo=pay-{link.pk}")
        self.assertContains(page, f"/pagar/{link.token}/")

    def test_send_and_history(self):
        from django.core import mail
        r = self.client.post(self.url, {"to": "ana@example.com", "subject": "Olá\nBcc: x@y.com", "body": "Tudo certo!"},
                             follow=True)
        self.assertContains(r, "E-mail enviado para ana@example.com")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Olá Bcc: x@y.com")  # no header injection
        self.assertEqual(mail.outbox[0].to, ["ana@example.com"])
        self.assertEqual(self.booking.emails.count(), 1)
        self.assertContains(r, "Tudo certo!")

    def test_invalid_and_not_configured(self):
        from django.core import mail
        r = self.client.post(self.url, {"to": "nope", "subject": "a", "body": "b"})
        self.assertContains(r, "inválido")
        with override_settings(EMAIL_ENABLED=False):
            r = self.client.post(self.url, {"to": "ana@example.com", "subject": "a", "body": "b"})
        self.assertContains(r, "não está configurado")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(self.booking.emails.exists())

    def test_staff_only(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


class MultiServiceBookingTests(PanelTestCase):
    def post(self, extras, **main):
        data = {"source": "whatsapp", "status": "confirmed", "experience": self.tour.pk, "full_name": "Grupo Silva",
                "phone": "+55 84 98888-7777", "email": "silva@example.com", "service_language": "pt-br",
                "people": "40", "preferred_date": "2027-01-10", "total_price": "4000",
                "extra-TOTAL_FORMS": str(len(extras)), "extra-INITIAL_FORMS": "0",
                "extra-MIN_NUM_FORMS": "0", "extra-MAX_NUM_FORMS": "30"}
        data.update(main)
        for i, e in enumerate(extras):
            data.update({f"extra-{i}-{k}": v for k, v in e.items()})
        return self.client.post(reverse("panel:booking_create"), data, follow=True)

    def test_one_page_many_services(self):
        page = self.post([
            {"experience_title": "Transfer Natal → Pipa (van)", "preferred_date": "2027-01-09", "pickup_time": "14:30",
             "people": "38", "children_ages": "5, 9", "pickup_place": "Aeroporto", "dropoff_place": "Hotel X",
             "flight_number": "g3 1234", "total_price": "2500", "deposit_received": "300", "driver_amount": "2000"},
            {"experience": self.tour.pk, "preferred_date": "2027-01-11", "people": "12", "total_price": "1200"},
            {"experience_title": "Removido", "preferred_date": "2027-01-12", "people": "2", "DELETE": "on"},
        ])
        self.assertContains(page, "cadastrada com 3 serviços")
        main = BookingRequest.objects.get(full_name="Grupo Silva", parent=None)
        extras = list(main.extras.order_by("preferred_date"))
        self.assertEqual(len(extras), 2)
        transfer, tour = extras
        self.assertEqual((transfer.people, transfer.children_ages, transfer.total_price, transfer.driver_amount),
                         (40, "5, 9", Decimal("2500"), Decimal("2000")))
        self.assertEqual((transfer.phone, transfer.status, transfer.source), (main.phone, "confirmed", "whatsapp"))
        self.assertEqual(transfer.flight_number, "G3 1234")
        self.assertEqual(transfer.deposit_received, Decimal("300"))
        self.assertEqual(tour.people, 12)
        self.assertEqual(len(main.client_group()), 3)
        self.assertContains(page, transfer.reference)

    def test_errors_keep_everything(self):
        page = self.post([{"experience_title": "", "preferred_date": "2027-01-11", "people": "5"}])
        self.assertContains(page, "Escolha o serviço ou descreva.")
        page = self.post([{"experience_title": "Passeio B", "preferred_date": "", "people": "2"}])
        self.assertContains(page, "data-extra-num>2<")
        self.assertFalse(BookingRequest.objects.filter(full_name="Grupo Silva").exists())

    def test_big_groups(self):
        self.post([], people="150")
        self.assertEqual(BookingRequest.objects.get(full_name="Grupo Silva").people, 150)
        page = self.post([], people="250", full_name="Grupo Grande")
        self.assertContains(page, "Máximo de 200 pessoas")

    def test_values_sit_inside_each_service(self):
        main = BookingRequest.objects.create(experience=self.tour, preferred_date=datetime.date(2027, 1, 10),
                                             people=2, full_name="Ana", phone="1")
        page = self.client.get(reverse("panel:booking_create") + f"?para={main.pk}").content.decode()
        first = page.split("data-svc-main")[1].split("</details>")[0]
        self.assertIn('name="total_price"', first)  # service 1's value is in service 1, not far below
        self.assertIn('name="deposit_received"', first)
        self.assertIn("extra-__prefix__-deposit_received", page)

    def test_add_service_page_also_takes_many(self):
        main = BookingRequest.objects.create(experience=self.tour, preferred_date=datetime.date(2027, 1, 10),
                                             people=2, full_name="Ana", phone="1")
        r = self.client.post(reverse("panel:booking_create") + f"?para={main.pk}", {
            "source": "whatsapp", "status": "confirmed", "experience_title": "Passeio A", "full_name": "Ana",
            "phone": "1", "service_language": "pt-br", "people": "2", "preferred_date": "2027-01-11",
            "extra-TOTAL_FORMS": "1", "extra-INITIAL_FORMS": "0", "extra-0-experience_title": "Passeio B",
            "extra-0-preferred_date": "2027-01-12", "extra-0-people": "2"}, follow=True)
        self.assertContains(r, "2 serviços adicionados")
        self.assertEqual(main.extras.count(), 2)


class ExpenseUiTests(PanelTestCase):
    def test_types_month_and_thousands(self):
        from bookings.models import Expense
        r = self.client.post(reverse("panel:expense_add"), {"category": "social_ads", "date": "2026-11-20",
                                                             "amount": "1.500", "mes": "2026-12"}, follow=True)
        e = Expense.objects.get()
        self.assertEqual((e.category, e.amount), ("social_ads", Decimal("1500")))
        self.assertContains(r, "Despesa lançada: Instagram / Facebook Ads R$ 1.500,00 em 20/11/2026")
        self.assertContains(r, "Despesas de novembro de 2026")  # redirected to the expense's month
        self.assertContains(r, 'value="social_ads" checked')  # the chosen type stays selected
        december = self.client.get(reverse("panel:sales") + "?mes=2026-12")
        self.assertContains(december, "Despesas de outros meses")
        self.assertContains(december, "?mes=2026-11#despesas")


class StatementTests(PanelTestCase):
    def test_in_and_out_with_names_and_dates(self):
        from bookings.models import Expense, PaymentLink
        from panel import statement as st
        tz = timezone.get_current_timezone()
        at = lambda d: datetime.datetime.combine(d, datetime.time(12), tz)  # noqa: E731
        d1, d2, d3 = datetime.date(2026, 12, 2), datetime.date(2026, 12, 5), datetime.date(2026, 12, 9)
        b = BookingRequest.objects.create(experience=self.tour, preferred_date=d3, people=2, full_name="Ana Souza",
                                          phone="1", status="confirmed", total_price=Decimal("460"),
                                          deposit_received=Decimal("50"))
        BookingRequest.objects.filter(pk=b.pk).update(deposit_received_at=at(d1))
        PaymentLink.objects.create(booking=b, amount=Decimal("100"), status="paid", paid_amount=Decimal("100"),
                                   paid_at=at(d2), description="cadeirinha")
        # Closed: commission 120 in total → 50 deposit + 100 link = 150 with us → we pass 30 on to the driver.
        BookingRequest.objects.filter(pk=b.pk).update(commission_received=Decimal("70"), commission_received_at=at(d3))
        Expense.objects.create(date=d2, category="google_ads", amount=Decimal("80"), description="campanha")
        Expense.objects.create(date=datetime.date(2026, 11, 30), category="other", amount=Decimal("999"))
        items = st.entries(datetime.date(2026, 12, 1), datetime.date(2026, 12, 31))
        self.assertEqual([(e.date, e.kind, e.amount) for e in items], [
            (d1, "Sinal", Decimal("50")), (d2, "Despesa", Decimal("-80")),
            (d2, "Link de pagamento", Decimal("100")), (d3, "Repasse ao guia", Decimal("-30"))])
        self.assertEqual(st.totals(items), {"in": Decimal("150"), "out": Decimal("110"), "balance": Decimal("40"),
                                            "count": 4})
        page = self.client.get(reverse("panel:statement") + "?de=2026-12-01&ate=2026-12-31")
        self.assertContains(page, "Ana Souza")
        self.assertContains(page, "R$ 150,00")
        pdf = self.client.get(reverse("panel:statement") + "?de=2026-12-01&ate=2026-12-31&formato=pdf")
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertIn("extrato-travelpipa-2026-12-01-a-2026-12-31.pdf", pdf["Content-Disposition"])

    def test_staff_only(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("panel:statement")).status_code, 302)


class DashboardAgendaTests(PanelTestCase):
    def test_next_three_days_with_return_legs(self):
        self.as_transfer()
        today = timezone.localdate()
        BookingRequest.objects.create(experience=self.tour, preferred_date=today - datetime.timedelta(days=3),
                                      round_trip=True, return_date=today + datetime.timedelta(days=1),
                                      return_time=datetime.time(9, 30), people=2, full_name="Volta Amanhã",
                                      phone="1", status="confirmed")
        BookingRequest.objects.create(experience=self.tour, preferred_date=today + datetime.timedelta(days=5),
                                      people=2, full_name="Longe Demais", phone="1", status="confirmed")
        page = self.client.get(reverse("panel:dashboard"))
        agenda = page.content.decode().split('class="agenda"')[1].split("Precisa de você")[0]
        self.assertIn("Volta Amanhã", agenda)
        self.assertIn("09:30", agenda)
        self.assertIn("sem motorista", agenda)
        self.assertNotIn("Longe Demais", agenda)
        self.assertContains(page, "1 saída entre hoje e depois de amanhã")


class HomeProofTests(PanelTestCase):
    def test_featured_review_score_and_concrete_hero(self):
        from core.models import Testimonial
        self.client.logout()
        Testimonial.objects.create(author_name="Camila R.", rating=5, text_pt="Vimos os golfinhos de pertinho!",
                                   text_en="We saw the dolphins up close!", confirmed_real=True, active=True,
                                   review_date=datetime.date(2026, 11, 20))
        page = self.client.get("/pt-br/")
        self.assertContains(page, "proof-quote")
        self.assertContains(page, "Camila R.")
        self.assertContains(page, '<span class="num">5,0</span>')
        self.assertContains(page, "Passeios e transfers em Pipa,")
        self.assertNotContains(page, "Por que a TravelPipa")


class SunsetLoaderTests(PanelTestCase):
    def test_only_on_booking_and_payment_actions(self):
        from bookings.models import PaymentLink
        b = BookingRequest.objects.create(experience=self.tour, preferred_date=datetime.date(2027, 1, 10), people=2,
                                          full_name="Ana", phone="1", service_language="es", status="confirmed")
        link = PaymentLink.objects.create(booking=b, amount=Decimal("50"), mp_init_point="https://mp.example/x")
        with override_settings(MERCADOPAGO_ACCESS_TOKEN="APP_USR-x"):
            page = self.client.get(reverse("payment", args=[link.token]))
        self.assertContains(page, 'href="https://mp.example/x" data-loader')
        self.assertContains(page, "Cargando…")  # the customer's language
        manual = self.client.get(reverse("panel:booking_create"))
        self.assertContains(manual, 'id="manualBooking" data-loader')
        self.assertContains(manual, 'id="pkgSummary"')
        self.assertContains(manual, "data-extra-copy")
        self.client.logout()
        home = self.client.get("/pt-br/").content.decode()
        self.assertNotIn("data-loader", home)  # ordinary pages never show it

    def test_on_site_and_panel_without_inline_script(self):
        page = self.client.get(reverse("panel:dashboard"))
        self.assertContains(page, 'class="tp-loader"')
        self.assertContains(page, "js/loader.js")
        self.client.logout()
        for lang, text in (("pt-br", "Carregando…"), ("en", "Loading…"), ("es", "Cargando…")):
            site = self.client.get(f"/{lang}/")
            self.assertContains(site, 'class="tp-loader"')
            self.assertContains(site, text)
            self.assertIn("script-src 'self'", site["Content-Security-Policy"])


HIGH = {**{str(n): {"ow": "250.00", "rt": "250.00", "cars": 1} for n in (1, 2, 3)},
        **{str(n): {"ow": "300.00", "rt": "280.00", "cars": 1} for n in (4, 5)},
        **{str(n): {"ow": "600.00", "rt": "600.00", "cars": 2} for n in range(6, 11)}}


class PriceSeasonTests(PanelTestCase):
    def setUp(self):
        super().setUp()
        from tours.models import Category, Experience, PriceSeason
        cat = Category.objects.create(name_en="Transfers", name_pt="Transfers", slug="transfers-x", is_transfer=True)
        self.transfer = Experience.objects.create(
            category=cat, title_en="Airport → Pipa", title_pt="Aeroporto → Pipa", slug="airport-pipa-x",
            summary_en="s", description_en="d", transfer_rates="3: 240 / 230\n4: 280 / 270\n5: 300 / 290",
            group_from=7, active=True)
        self.high = PriceSeason.objects.create(name="Alta temporada", experience=self.transfer,
                                               start_date=datetime.date(2026, 12, 1), end_date=datetime.date(2027, 2, 28),
                                               grid=HIGH)

    def test_quote_follows_the_travel_date(self):
        from tours.transfer_pricing import quote
        t = self.transfer
        day = datetime.date(2027, 1, 20)
        self.assertEqual(quote(t, 2, False, day).total, Decimal("250"))
        self.assertEqual(quote(t, 4, False, day).total, Decimal("300"))
        self.assertEqual(quote(t, 4, True, day).total, Decimal("560"))  # 280 per leg
        six = quote(t, 6, False, day)
        self.assertEqual((six.total, six.cars, six.kind), (Decimal("600"), [3, 3], "two_cars"))
        self.assertTrue(quote(t, 11, False, day).is_group)        # out of the grid: by hand
        self.assertEqual(quote(t, 4, False, datetime.date(2027, 3, 5)).total, Decimal("280"))  # normal again
        self.assertTrue(quote(t, 8, False, datetime.date(2027, 3, 5)).is_group)  # normal group_from 7
        self.assertEqual(quote(t, 4, False).total, Decimal("280"))  # no date: normal table
        self.high.active = False
        self.high.save()
        t = type(t).objects.get(pk=t.pk)
        self.assertEqual(quote(t, 4, False, day).total, Decimal("280"))

    def test_tour_season_price(self):
        from tours.models import PriceSeason
        from tours.pricing import suggested_total
        self.tour.price = Decimal("90")
        self.tour.save()
        PriceSeason.objects.create(name="Réveillon", experience=self.tour, start_date=datetime.date(2026, 12, 30),
                                   end_date=datetime.date(2027, 1, 1), price=Decimal("150"))
        tour = type(self.tour).objects.get(pk=self.tour.pk)
        total, detail = suggested_total(tour, 2, day=datetime.date(2026, 12, 31))
        self.assertEqual(total, Decimal("300"))
        self.assertIn("Réveillon", detail)
        self.assertEqual(suggested_total(tour, 2, day=datetime.date(2027, 1, 2))[0], Decimal("180"))

    def test_panel_booking_uses_the_season(self):
        self.client.post(reverse("panel:booking_create"), {
            "source": "whatsapp", "status": "confirmed", "experience": self.transfer.pk, "full_name": "Dezembro",
            "phone": "1", "service_language": "pt-br", "people": "4", "preferred_date": "2026-12-23",
            "round_trip": "on", "return_date": "2026-12-28"}, follow=True)
        b = BookingRequest.objects.get(full_name="Dezembro")
        self.assertEqual(b.total_price, Decimal("560"))
        from tours.pricing import panel_payload
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2026, 12, 11)):
            data = panel_payload(type(self.transfer).objects.get(pk=self.transfer.pk))
        self.assertEqual(data["seasons"][0]["ow"][4], "300.00")
        self.assertEqual(data["seasons"][0]["ow"][8], "600.00")
        self.assertIsNone(data["seasons"][0]["ow"][11])

    def test_site_payload_and_public_table(self):
        from tours.transfer_pricing import client_payload
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2026, 12, 11)):
            exp = type(self.transfer).objects.get(pk=self.transfer.pk)
            data = client_payload(exp)
            season = data["seasons"][0]
            self.assertEqual((season["from"], season["group"]), ("2026-12-01", 11))
            self.assertIn("280", season["rows"]["4"]["leg"])
            self.assertEqual(season["rows"]["7"]["cars"], [4, 3])
            self.assertEqual(data["group"], 7)
            rows = [(r["from"], r["to"], r["cars"]) for r in exp.price_rows_on(datetime.date(2027, 1, 5))]
            self.assertEqual(rows, [(1, 3, 1), (4, 5, 1), (6, 10, 2)])   # equal neighbours joined
            # The public table shows only today's prices: no season note, no future table.
            today = [(r["from"], r["to"], str(r["one_way"])) for r in exp.price_rows_now]
            self.assertEqual(today[0], (1, 3, "250.00"))
            self.assertEqual(exp.group_from_now, 11)
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2026, 11, 20)):
            exp = type(self.transfer).objects.get(pk=self.transfer.pk)
            self.assertEqual(str(exp.price_rows_now[0]["one_way"]), "240.00")   # before the season: normal
            from django.template.loader import render_to_string
            html = render_to_string("includes/transfer_price_table.html", {"t": exp})
            self.assertNotIn("emporada", html)
            self.assertNotIn("High season", html)

    def test_panel_grid_crud_and_validation(self):
        page = self.client.get(reverse("panel:seasons"))
        self.assertContains(page, "Alta temporada")
        self.assertContains(page, "6 a 10 · 2 carros")
        form = self.client.get(reverse("panel:season_edit", args=[self.high.pk]))
        self.assertContains(form, 'name="grid_ow_6" value="600"')
        base = {"name": "Carnaval", "experience": self.transfer.pk, "start_date": "2027-02-12",
                "end_date": "2027-02-17", "active": "on"}
        r = self.client.post(reverse("panel:season_new"), {**base, "end_date": "2027-02-10", "grid_ow_1": "300"})
        self.assertContains(r, "não pode ser antes")
        r = self.client.post(reverse("panel:season_new"), {**base, "grid_ow_2": "abc"})
        self.assertContains(r, "2 pessoas: valor inválido")
        r = self.client.post(reverse("panel:season_new"), base)
        self.assertContains(r, "pelo menos uma linha")
        r = self.client.post(reverse("panel:season_new"), {
            **base, "grid_ow_1": "R$ 1.200,00", "grid_ow_2": "320", "grid_rt_2": "300",  # round-trip box ignored: same price per leg
            "grid_ow_6": "640",
            "grid_cars_6": "2"}, follow=True)
        self.assertContains(r, "Carnaval")
        from tours.models import PriceSeason
        carnaval = PriceSeason.objects.get(name="Carnaval")
        self.assertEqual(carnaval.grid["1"], {"ow": "1200.00", "rt": "1200.00", "cars": 1})
        self.assertEqual(carnaval.grid["6"]["cars"], 2)
        self.assertEqual(carnaval.grid["2"], {"ow": "320.00", "rt": "320.00", "cars": 1})
        self.assertNotIn("3", carnaval.grid)
        self.client.post(reverse("panel:season_delete", args=[carnaval.pk]))
        self.assertFalse(PriceSeason.objects.filter(name="Carnaval").exists())
        self.client.logout()
        self.assertEqual(self.client.get(reverse("panel:seasons")).status_code, 302)


class ConsistentTextsTests(TestCase):
    """Dec 2026: one deposit sentence everywhere, CNPJ in footer and terms, no round-trip discount."""

    @override_settings(MERCADOPAGO_ACCESS_TOKEN="TEST-token")
    def test_same_deposit_sentence_and_cnpj(self):
        from core.models import SiteSettings
        site = SiteSettings.load()
        site.company_document = "70.463.680/0001-65"
        site.save()
        sentence = "Você paga só o sinal, por Pix, ao concluir a reserva; o restante é pago no dia."
        for url in ("/pt-br/", "/pt-br/reservar/", "/pt-br/duvidas-frequentes/", "/pt-br/termos-e-condicoes/"):
            page = self.client.get(url)
            self.assertContains(page, sentence, msg_prefix=url)
            self.assertContains(page, "CNPJ 70.463.680/0001-65", msg_prefix=url)   # footer
            for word in ("desconto", "Negociamos"):
                self.assertNotContains(page, word, msg_prefix=url)
        self.assertContains(self.client.get("/pt-br/termos-e-condicoes/"), "Estes termos são oferecidos por")
        self.assertNotContains(self.client.get("/pt-br/passeios/"), "buggy")
        self.assertContains(self.client.get("/pt-br/duvidas-frequentes/"), "A partir de 11 pessoas")
        site.company_document = "70463680000165"   # typed without punctuation in the panel
        site.save()
        self.assertContains(self.client.get("/pt-br/termos-e-condicoes/"), "CNPJ 70.463.680/0001-65", count=2)


class BookingMovementTests(PanelTestCase):
    """Fernanda (Dec 2026): sale 460 (230 a leg), driver 400, commission 60, deposit 30 paid in advance;
    after the first ride she paid 215, of which 200 went to the driver."""

    def setUp(self):
        super().setUp()
        self.b = BookingRequest.objects.create(
            experience=self.tour, full_name="Fernanda", phone="1", people=2, round_trip=True,
            preferred_date=datetime.date(2026, 12, 20), return_date=datetime.date(2026, 12, 27),
            status=BookingRequest.Status.CONFIRMED, total_price=Decimal("460"), driver_amount=Decimal("400"),
            deposit_received=Decimal("30"))

    def add(self, kind, amount, note=""):
        return self.client.post(reverse("panel:movement_add", args=[self.b.pk]),
                                {"kind": kind, "amount": amount, "note": note, "date": "2026-12-20"})

    def fresh(self):
        return BookingRequest.objects.get(pk=self.b.pk)

    def test_paid_leg_by_leg(self):
        b = self.fresh()
        self.assertEqual((b.commission, b.amount_due, b.commission_to_complete),
                         (Decimal("60"), Decimal("430"), Decimal("30")))
        self.add("client_agency", "215", "ida")
        self.add("agency_partner", "200", "ida")
        b = self.fresh()
        L = b.ledger
        self.assertEqual((L["client_paid"], L["client_left"]), (Decimal("245"), Decimal("215")))
        self.assertEqual((L["partner_got"], L["partner_left"]), (Decimal("200"), Decimal("200")))
        self.assertEqual((L["cash"], L["commission_left"]), (Decimal("45"), Decimal("15")))
        self.assertEqual(b.commission_to_complete, Decimal("15"))
        self.assertEqual(b.amount_due, Decimal("215"))
        page = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertContains(page, "Pagamentos por trecho")
        self.assertContains(page, "Falta entrar de comissão")
        # the return leg: she pays the driver straight, who hands over the commission
        self.add("client_partner", "215", "volta")
        self.add("partner_agency", "15", "volta")
        L = self.fresh().ledger
        self.assertEqual((L["client_left"], L["partner_left"], L["commission_left"]),
                         (Decimal("0"), Decimal("0"), Decimal("0")))
        self.assertEqual(L["cash"], Decimal("60"))
        # closing suggests what is in the cash and books it
        page = self.client.get(reverse("panel:booking_detail", args=[b.pk]))
        self.assertContains(page, 'name="earned" inputmode="decimal" placeholder="Ex.: 50" value="60,00"')
        self.client.post(reverse("panel:booking_finance", args=[b.pk]), {"action": "confirm", "earned": "60"})
        b = self.fresh()
        self.assertEqual((b.commission, b.commission_received, b.cash_in),
                         (Decimal("60.00"), Decimal("30.00"), Decimal("60.00")))

    def test_validation_and_delete(self):
        r = self.add("whatever", "10")
        self.assertEqual(self.fresh().movements.count(), 0)
        self.add("client_agency", "abc")
        self.add("client_agency", "0")
        self.assertEqual(self.fresh().movements.count(), 0)
        self.add("client_agency", "1.500")
        move = self.fresh().movements.get()
        self.assertEqual(move.amount, Decimal("1500"))
        self.client.post(reverse("panel:movement_delete", args=[move.pk]))
        self.assertEqual(self.fresh().movements.count(), 0)
        self.client.logout()
        self.add("client_agency", "10")
        self.assertEqual(self.fresh().movements.count(), 0)

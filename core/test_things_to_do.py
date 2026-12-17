from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from tours.models import Category, Experience

from .things_to_do import JEEP, LAGOON, QUAD_1, SPEEDBOAT, combine_with


class ThingsToDoTests(TestCase):
    """'What to do in Pipa' page (Dec 2026) and the 'Combine with' suggestions."""

    def setUp(self):
        boats = Category.objects.create(name_en="Boat tours", slug="t-boats")
        adventure = Category.objects.create(name_en="Adventure", slug="t-adventure")
        transfers = Category.objects.create(name_en="Transfers", slug="t-transfers", is_transfer=True)

        def make(slug, title, cat, price="100", **extra):
            exp = Experience.objects.filter(slug=slug).first()
            if exp is None:
                exp = Experience.objects.create(slug=slug, title_en=title, title_pt=title, category=cat,
                                                price=price, **extra)
            return exp

        self.speedboat = make(SPEEDBOAT, "Speedboat", boats)
        self.jeep = make(JEEP, "Jeep", adventure)
        self.lagoon = make(LAGOON, "Lagoon", boats)
        self.quad = make(QUAD_1, "Quad 1", adventure)
        self.transfer = make("natal-airport-pipa-transfer", "Transfer", transfers)

    def test_page_in_three_languages(self):
        for lang, path, title in (("pt-br", "/pt-br/o-que-fazer-em-pipa/", "O que fazer em Pipa"),
                                  ("en", "/en/things-to-do-in-pipa/", "What to do in Pipa"),
                                  ("es", "/es/que-hacer-en-pipa/", "Qué hacer en Pipa")):
            with translation.override(lang):
                self.assertEqual(reverse("core:things_to_do"), path)
            page = self.client.get(path)
            self.assertContains(page, f"<h1>{title}</h1>", html=False, msg_prefix=path)
            self.assertContains(page, f"?experience={SPEEDBOAT}", msg_prefix=path)   # booking button
            self.assertContains(page, f"?experience={JEEP}", msg_prefix=path)
            self.assertContains(page, reverse("core:tides_weather").split("/", 2)[-1], msg_prefix=path)
        pt = self.client.get("/pt-br/o-que-fazer-em-pipa/")
        self.assertContains(pt, "Roteiro de 2 ou 3 dias")
        self.assertContains(pt, "Baía dos Golfinhos")
        self.assertNotContains(pt, "desconto")
        for text in ("Como chegar a Pipa", "Cerca de 100 km", "Quando ir a Pipa", "Época de chuvas",
                     "Dicas práticas", "Santuário Ecológico de Pipa", "Praia das Minas", "taxa ambiental"):
            self.assertContains(pt, text)
        es = self.client.get("/es/que-hacer-en-pipa/")
        self.assertContains(es, "Cómo llegar a Pipa")
        self.assertContains(es, "Consejos prácticos")

    def test_linked_from_menu_footer_and_sitemap(self):
        home = self.client.get("/pt-br/")
        self.assertContains(home, 'href="/pt-br/o-que-fazer-em-pipa/"', count=3)   # menu, mobile menu, footer
        self.assertContains(self.client.get("/sitemap.xml"), "o-que-fazer-em-pipa")

    def test_unpublished_tour_is_left_out(self):
        Experience.objects.filter(pk=self.jeep.pk).update(active=False)
        page = self.client.get("/pt-br/o-que-fazer-em-pipa/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, f"?experience={JEEP}")

    def test_combine_with(self):
        self.assertEqual([e.slug for e in combine_with(self.speedboat)][:3], [JEEP, LAGOON, QUAD_1])
        for exp in (self.speedboat, self.jeep, self.transfer):
            items = combine_with(exp)
            self.assertNotIn(exp, items)
            self.assertTrue(all(not e.is_transfer for e in items))
        self.assertEqual(combine_with(None), [])
        page = self.client.get(self.speedboat.get_absolute_url())
        self.assertContains(page, "Combine com" if page.wsgi_request.path.startswith("/pt-br/") else "Combine with")
        self.assertContains(page, self.jeep.get_absolute_url())

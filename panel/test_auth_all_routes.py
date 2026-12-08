from django.test import TestCase
from django.urls import reverse, get_resolver
from panel import urls

ARGS = {"pk": 1, "photo_pk": 1, "action": "delete", "field": "active", "kind": "ida"}
PUBLIC = {"login"}

class PanelAuthTests(TestCase):
    def test_every_panel_route_requires_login(self):
        import re
        problems = []
        for p in urls.urlpatterns:
            if p.name in PUBLIC:
                continue
            names = re.findall(r"<(?:\w+:)?(\w+)>", str(p.pattern))
            url = reverse(f"panel:{p.name}", kwargs={n: ARGS[n] for n in names})
            for method in ("get", "post"):
                r = getattr(self.client, method)(url)
                ok = r.status_code in (302, 405) and (r.status_code == 405 or "/entrar/" in r["Location"])
                if not ok:
                    problems.append((p.name, method, r.status_code))
        print("checked", len(urls.urlpatterns), "routes")
        self.assertEqual(problems, [])

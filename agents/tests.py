import datetime
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bookings.models import BookingRequest
from tours.models import Category, Experience

from . import ai, context, decide, runner
from .models import Agent, Delivery, Task, Usage, WeeklyRound


def claude_reply(items, tin=1000, tout=500):
    """What the Claude API returns when the model calls the 'entregar' tool."""
    return {"model": "claude-haiku-5-5", "stop_reason": "tool_use",
            "usage": {"input_tokens": tin, "output_tokens": tout},
            "content": [{"type": "tool_use", "name": "entregar", "input": {"items": items}}]}


AI_ON = dict(ANTHROPIC_API_KEY="sk-test", AGENTS_MODEL="claude-haiku-5-5", AGENTS_MONTHLY_LIMIT_USD="5",
             AGENTS_SYNC=True, TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="", TELEGRAM_WEBHOOK_SECRET="",
             GOOGLE_PLACES_API_KEY="")


@override_settings(**AI_ON)
class AgentRunTests(TestCase):
    def setUp(self):
        cache.clear()
        cat = Category.objects.create(name_en="Boat", name_pt="Barco", slug="boat")
        self.exp = Experience.objects.create(category=cat, title_en="Dolphin Bay", title_pt="Baía dos Golfinhos",
                                             meta_title_pt="Antigo", price=Decimal("150"))

    def run_agent(self, agent, items, **kw):
        with mock.patch("agents.ai._post", return_value=claude_reply(items)) as post:
            task = runner.request_work(agent, "pedido", user="teste", **kw)
        task.refresh_from_db()
        return task, post

    def test_seo_delivery_waits_then_applies_and_undoes(self):
        task, post = self.run_agent(Agent.SEO, [{
            "kind": "seo_experience", "title": "SEO da lancha", "why": "busca por golfinhos", "body": "palavras",
            "experience_id": self.exp.pk,
            "fields": {"meta_title_pt": "Passeio de barco em Pipa: Baía dos Golfinhos", "title_pt": "hack"}}])
        self.assertEqual(task.status, Task.Status.DONE)
        d = task.deliveries.get()
        self.assertEqual(d.kind, Delivery.Kind.SEO_EXPERIENCE)
        self.assertEqual(d.data["fields"], {"meta_title_pt": "Passeio de barco em Pipa: Baía dos Golfinhos"})
        self.assertIn("campo não permitido: title_pt", d.body)
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.meta_title_pt, "Antigo")  # nothing changes before approval

        prompt = post.call_args.args[0]["messages"][0]["content"]
        self.assertIn(f"[id {self.exp.pk}]", prompt)
        self.assertIn("Fatos da TravelPipa", prompt)

        decide.approve(d, "Makarios")
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.meta_title_pt, "Passeio de barco em Pipa: Baía dos Golfinhos")
        with self.assertRaises(decide.DecisionError):
            decide.approve(d, "outra vez")
        decide.undo(d, "Makarios")
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.meta_title_pt, "Antigo")

    def test_seo_too_long_or_unknown_experience_is_not_applicable(self):
        task, _ = self.run_agent(Agent.SEO, [
            {"kind": "seo_experience", "title": "A", "why": "", "body": "", "experience_id": 9999,
             "fields": {"meta_title_pt": "x"}},
            {"kind": "seo_experience", "title": "B", "why": "", "body": "", "experience_id": self.exp.pk,
             "fields": {"meta_title_pt": "x" * 71}}])
        kinds = list(task.deliveries.values_list("kind", flat=True))
        self.assertEqual(kinds, [Delivery.Kind.TEXT, Delivery.Kind.TEXT])

    def test_change_request_creates_a_new_version(self):
        task, _ = self.run_agent(Agent.SOCIAL, [{"title": "Reels lancha", "why": "w", "body": "roteiro"}])
        d = task.deliveries.get()
        with mock.patch("agents.ai._post", return_value=claude_reply(
                [{"title": "Reels lancha v2", "why": "w", "body": "novo"}, {"title": "extra", "why": "", "body": ""}])) as post:
            new_task = decide.ask_changes(d, "mais curto", "Makarios")
        d.refresh_from_db()
        self.assertEqual(d.status, Delivery.Status.CHANGES)
        new_task.refresh_from_db()
        self.assertEqual(new_task.deliveries.count(), 1)  # a revision is one item
        self.assertEqual(new_task.deliveries.get().title, "Reels lancha v2")
        self.assertIn("mais curto", post.call_args.args[0]["messages"][0]["content"])

    def test_budget_blocks_the_call_and_usage_is_recorded(self):
        self.run_agent(Agent.SOCIAL, [{"title": "x", "why": "", "body": "y"}])
        usage = Usage.objects.get()
        self.assertEqual(usage.cost_usd, Decimal("0.00035"))  # 1000*0.10/1M + 500*0.50/1M
        Usage.objects.create(agent=Agent.SEO, model="m", cost_usd=Decimal("4.999"))
        with mock.patch("agents.ai._post") as post:
            task = runner.request_work(Agent.NUMBERS, "", user="t")
        post.assert_not_called()
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.FAILED)
        self.assertIn("Teto do mês", task.error)

    def test_numbers_context_has_no_personal_data(self):
        today = timezone.localdate()
        BookingRequest.objects.create(experience=self.exp, preferred_date=today, people=3, full_name="Fulana Secreta",
                                      phone="+55 84 98888-7777", email="fulana@example.com",
                                      status=BookingRequest.Status.CONFIRMED, total_price=Decimal("450"))
        text = context.numbers()
        self.assertIn("Serviços vendidos (confirmados/concluídos): 1", text)
        for private in ("Fulana", "98888", "fulana@"):
            self.assertNotIn(private, text)

    def test_weekly_round_runs_once_per_week(self):
        monday = timezone.make_aware(datetime.datetime(2026, 12, 7, 9, 0))
        early = timezone.make_aware(datetime.datetime(2026, 12, 7, 7, 0))
        self.assertEqual(runner.weekly_round(early), [])
        self.assertEqual(len(runner.weekly_round(monday)), 5)
        self.assertEqual(runner.weekly_round(monday + datetime.timedelta(days=2)), [])
        self.assertEqual(WeeklyRound.objects.count(), 5)

    def test_ads_agent_recounts_ad_copy(self):
        body = "Títulos:\n- Transfer Natal Pipa (19)\n- Transfer do Aeroporto de Natal até Pipa (30)\n" \
               "Descrições:\n1. Motorista confirmado com foto 12 h antes. (40)"
        task, post = self.run_agent(Agent.ADS, [{"title": "Anúncio transfer", "why": "", "body": body}])
        d = task.deliveries.get()
        self.assertIn("Transfer Natal Pipa (19)\n", d.body)
        self.assertIn("Transfer do Aeroporto de Natal até Pipa (39) ⚠️ passa de 30", d.body)
        self.assertIn("Motorista confirmado com foto 12 h antes. (41)", d.body)
        self.assertIn("1 linha(s) passam do limite", d.body)
        self.assertIn("Google Ads (dados do site)", post.call_args.args[0]["messages"][0]["content"])

    def test_ads_context(self):
        from bookings.models import Expense
        today = timezone.localdate()
        Expense.objects.create(date=today, category=Expense.Category.GOOGLE_ADS, amount=Decimal("100"))
        BookingRequest.objects.create(experience=self.exp, preferred_date=today, people=2, full_name="X Y",
                                      phone="1", source=BookingRequest.Source.GOOGLE_ADS,
                                      status=BookingRequest.Status.CONFIRMED, total_price=Decimal("300"))
        text = context.ads()
        self.assertIn("Gasto lançado em Despesas > Google Ads: R$ 100,00", text)
        self.assertIn("Pedidos vindos do anúncio: 1 · vendidos: 1", text)
        self.assertNotIn("X Y", text)

    def article(self, **over):
        art = {f"{b}_{l}": f"{b} {l}" for b in ("title", "summary", "meta_title", "meta_description") for l in ("pt", "en", "es")}
        art.update({f"body_{l}": f"## Como chegar\n\nTexto {l} com **dica**.\n\n- item um\n- item dois" for l in ("pt", "en", "es")})
        art["title_en"] = "How to get from Natal airport to Pipa"
        art["experience_ids"] = [self.exp.pk, 9999]
        art.update(over)
        return {"title": "Como chegar", "why": "busca alta", "body": "palavra-chave: transfer natal pipa", "article": art}

    def test_blog_article_publishes_on_approval_and_can_be_unpublished(self):
        from blog.models import Article
        task, post = self.run_agent(Agent.BLOG, [self.article()])
        self.assertEqual(post.call_args.args[0]["max_tokens"], 16000)
        d = task.deliveries.get()
        self.assertEqual(d.kind, Delivery.Kind.BLOG_ARTICLE)
        self.assertEqual(d.data["experience_ids"], [self.exp.pk])
        self.assertFalse(Article.objects.exists())  # nothing public before approval
        decide.approve(d, "Makarios")
        art = Article.objects.get()
        self.assertTrue(art.published and art.by_agent)
        self.assertEqual(art.slug, "how-to-get-from-natal-airport-to-pipa")
        page = self.client.get("/pt-br/blog/" + art.slug + "/")
        self.assertContains(page, "<h2>Como chegar</h2>", html=False)
        self.assertContains(page, "<strong>dica</strong>", html=False)
        self.assertContains(page, "Baía dos Golfinhos")  # related experience card
        self.assertContains(self.client.get("/pt-br/blog/"), "title pt")
        self.assertIn(art.slug, self.client.get("/sitemap.xml").content.decode())
        decide.undo(d, "Makarios")
        art.refresh_from_db()
        self.assertFalse(art.published)
        self.assertEqual(self.client.get("/pt-br/blog/" + art.slug + "/").status_code, 404)

    def test_incomplete_article_is_not_publishable(self):
        task, _ = self.run_agent(Agent.BLOG, [self.article(body_es="")])
        d = task.deliveries.get()
        self.assertEqual(d.kind, Delivery.Kind.TEXT)
        self.assertIn("body_es", d.body)

    def test_article_text_is_escaped(self):
        from blog.templatetags.blog_text import render_article
        html = render_article("## Olá <script>\n\nTexto <b>x</b> e **forte**")
        self.assertNotIn("<script>", html)
        self.assertIn("<h2>Olá &lt;script&gt;</h2>", html)
        self.assertIn("<strong>forte</strong>", html)

    def test_api_error_fails_the_task(self):
        with mock.patch("agents.ai._post", side_effect=OSError("offline")):
            task = runner.request_work(Agent.SEO, "x")
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.FAILED)
        self.assertFalse(Usage.objects.get().ok)

    @override_settings(ANTHROPIC_API_KEY="")
    def test_without_key(self):
        with self.assertRaises(ai.AgentError):
            ai.call(Agent.SEO, "s", "p", {"name": "entregar"})


@override_settings(**AI_ON)
class AgentPanelTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = get_user_model().objects.create_user("equipe", "e@example.com", "Senha-forte-123", is_staff=True)
        self.client.force_login(self.staff)
        task = Task.objects.create(agent=Agent.SOCIAL, status=Task.Status.DONE)
        self.d = Delivery.objects.create(task=task, agent=Agent.SOCIAL, title="Carrossel <b>", body="texto")

    def test_screen_and_decisions(self):
        page = self.client.get(reverse("panel:agents"))
        self.assertContains(page, "Carrossel &lt;b&gt;")
        self.assertContains(page, "Agentes de IA")
        self.assertContains(page, f'data-copy="#copy-{self.d.pk}"')
        self.client.post(reverse("panel:agents_decide", args=[self.d.pk]), {"action": "skip"})
        self.d.refresh_from_db()
        self.assertEqual(self.d.status, Delivery.Status.SKIPPED)
        self.assertEqual(self.d.decided_by, "equipe")

    def test_request_from_panel(self):
        with mock.patch("agents.ai._post", return_value=claude_reply([{"title": "Leitura", "why": "", "body": "x"}])):
            self.client.post(reverse("panel:agents_request"), {"agent": "numbers", "request": "como foi o mês?"})
        self.assertTrue(Delivery.objects.filter(title="Leitura", agent=Agent.NUMBERS).exists())


@override_settings(**{**AI_ON, "TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "42",
                      "TELEGRAM_WEBHOOK_SECRET": "s3cret", "TELEGRAM_SYNC": True})
class TelegramButtonsTests(TestCase):
    def setUp(self):
        task = Task.objects.create(agent=Agent.SOCIAL, status=Task.Status.DONE)
        self.d = Delivery.objects.create(task=task, agent=Agent.SOCIAL, title="Post", body="texto")
        self.url = reverse("telegram_agents_webhook")

    def post(self, update, secret="s3cret"):
        with mock.patch("agents.notify.api", return_value={"message_id": 77}) as api:
            response = self.client.post(self.url, json.dumps(update), content_type="application/json",
                                        HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=secret)
        return response, api

    def callback(self, data, chat=42):
        return {"callback_query": {"id": "q1", "data": data, "from": {"first_name": "Mak"},
                                   "message": {"message_id": 5, "chat": {"id": chat}}}}

    def test_wrong_secret_is_refused(self):
        response, api = self.post(self.callback(f"ag:{self.d.pk}:ok"), secret="nope")
        self.assertEqual(response.status_code, 403)
        self.d.refresh_from_db()
        self.assertTrue(self.d.is_pending)

    def test_other_chat_cannot_approve(self):
        self.post(self.callback(f"ag:{self.d.pk}:ok", chat=666))
        self.d.refresh_from_db()
        self.assertTrue(self.d.is_pending)

    def test_approve_button(self):
        response, _ = self.post(self.callback(f"ag:{self.d.pk}:ok"))
        self.assertEqual(response.status_code, 200)
        self.d.refresh_from_db()
        self.assertEqual((self.d.status, self.d.decided_by), (Delivery.Status.APPROVED, "Mak"))

    def test_change_by_replying(self):
        self.post(self.callback(f"ag:{self.d.pk}:edit"))
        self.d.refresh_from_db()
        self.assertEqual(self.d.telegram_change_prompt, [[42, 77]])
        with mock.patch("agents.ai._post", return_value=claude_reply([{"title": "Post v2", "why": "", "body": "b"}])):
            self.post({"message": {"chat": {"id": 42}, "from": {"first_name": "Mak"}, "text": "sem emoji",
                                   "reply_to_message": {"message_id": 77}}})
        self.d.refresh_from_db()
        self.assertEqual((self.d.status, self.d.feedback), (Delivery.Status.CHANGES, "sem emoji"))
        self.assertTrue(Delivery.objects.filter(title="Post v2").exists())

    def test_announce_has_buttons(self):
        from . import notify
        with mock.patch("agents.notify.api", return_value={"message_id": 9}) as api:
            notify.announce(self.d)
        payload = api.call_args.args[1]
        self.assertEqual(payload["reply_markup"]["inline_keyboard"][0][0]["callback_data"], f"ag:{self.d.pk}:ok")
        self.d.refresh_from_db()
        self.assertEqual(self.d.telegram_messages, [["42", 9]])

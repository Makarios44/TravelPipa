"""
What each agent gets to read. Only business data: no customer names, phones or e-mails
ever leave the site (LGPD) — the numbers agent sees totals, never people.
"""
import datetime
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

FACTS_FILE = Path(__file__).with_name("facts.md")


def facts():
    try:
        return FACTS_FILE.read_text(encoding="utf-8")
    except OSError:
        return ""


def _money(value):
    if value is None:
        return "—"
    return f"R$ {Decimal(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _clip(text, size):
    text = " ".join(str(text or "").split())
    return text if len(text) <= size else text[: size - 1] + "…"


def experiences(full=True):
    """Every published experience, with the texts the SEO and social agents work on (labels in Portuguese)."""
    from django.utils import translation
    with translation.override("pt-br"):
        return _experiences(full)


def _experiences(full):
    from tours.models import Experience
    out = []
    qs = Experience.objects.filter(active=True, is_demo=False).select_related("category").order_by(
        "category__order", "order", "pk")
    for e in qs:
        lines = [f"### [id {e.pk}] {e.title_pt or e.title_en}  (categoria: {e.category})",
                 f"- URL: {settings.SITE_URL}{e.get_absolute_url()}"]
        if e.price is not None:
            lines.append(f"- Preço: {'a partir de ' if e.price_is_starting else ''}{_money(e.price)} "
                         f"({e.get_price_unit_display()})")
        for row in e.price_rows:
            people = f"{row['from']}" if row["from"] == row["to"] else f"{row['from']}–{row['to']}"
            lines.append(f"- Transfer {people} pessoa(s), {row['cars']} carro(s): só ida {_money(row['one_way'])}, "
                         f"ida e volta {_money(row['round_leg'])} por trecho")
        if e.duration_pt:
            lines.append(f"- Duração: {e.duration_pt}")
        lines.append(f"- Depende da maré: {'sim' if e.tide_dependent else 'não'}")
        for lang in ("pt", "en", "es"):
            lines.append(f"- title_{lang}: {getattr(e, 'title_' + lang) or '(vazio)'}")
            lines.append(f"- summary_{lang}: {getattr(e, 'summary_' + lang) or '(vazio)'}")
            lines.append(f"- meta_title_{lang}: {getattr(e, 'meta_title_' + lang) or '(vazio)'}")
            lines.append(f"- meta_description_{lang}: {getattr(e, 'meta_description_' + lang) or '(vazio)'}")
        if full:
            lines.append(f"- Descrição (PT): {_clip(e.description_pt or e.description_en, 900)}")
            if e.included_pt:
                lines.append(f"- Inclui: {_clip(e.included_pt, 300)}")
        out.append("\n".join(lines))
    return "\n\n".join(out) or "(nenhum passeio publicado)"


def articles():
    from blog.models import Article
    rows = [f"- {a.title_pt or a.title_en} ({'publicado' if a.published else 'fora do ar'}) — /blog/{a.slug}/"
            for a in Article.objects.order_by("-created_at")[:60]]
    return "\n".join(rows) or "(nenhum artigo ainda)"


def google_profile():
    """Rating and the latest reviews, read live from Google (never stored by the site)."""
    from core.google_reviews import fetch_google_reviews
    from core.models import SiteSettings
    site = SiteSettings.load()
    if not site.google_place_id:
        return "Perfil do Google: Place ID não preenchido nas configurações do site."
    data = fetch_google_reviews(site.google_place_id, "pt-br")
    if not data:
        return "Perfil do Google: não foi possível ler as avaliações agora (falta GOOGLE_PLACES_API_KEY ou o Google não respondeu)."
    lines = [f"Perfil do Google: nota {data.get('rating') or '—'} com {data.get('count') or 0} avaliações."]
    for r in data.get("reviews") or []:
        lines.append(f"- {r['rating']}★ por {r['author'] or 'anônimo'} ({r['when']}): {_clip(r['text'], 500)}")
    return "\n".join(lines)


def site_overview():
    from core.models import SiteSettings
    from tours.models import Category
    site = SiteSettings.load()
    cats = ", ".join(str(c) for c in Category.objects.filter(active=True).order_by("order"))
    social = [f"{name}: {url}" for name, url in (("Instagram", site.instagram), ("TikTok", site.tiktok),
                                                ("YouTube", site.youtube), ("Tripadvisor", site.tripadvisor)) if url]
    return "\n".join([f"Site: {settings.SITE_URL}", f"Categorias no site: {cats or '—'}",
                      "Redes: " + (", ".join(social) or "nenhuma preenchida nas configurações")])


def month_numbers(first):
    """Totals of one month, the same rules as the 'Vendas do mês' page. No personal data."""
    from bookings.models import BookingRequest, Expense
    from panel import trips
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    S = BookingRequest.Status
    zero = Decimal("0")
    month = BookingRequest.objects.select_related("experience__category").filter(
        preferred_date__gte=first, preferred_date__lt=nxt)
    sold = list(month.filter(status__in=trips.SOLD_STATUSES))
    total = sum((b.total_price or zero for b in sold), zero)
    commission = sum((b.commission or zero for b in sold), zero)
    cash_in = sum((b.cash_in for b in sold), zero)
    people = sum(b.people for b in sold)
    by_exp, by_source = {}, {}
    for b in sold:
        row = by_exp.setdefault(b.trip_title_pt, [0, 0, zero, zero])
        row[0] += 1
        row[1] += b.people
        row[2] += b.total_price or zero
        row[3] += b.commission or zero
        src = by_source.setdefault(b.get_source_display(), [0, zero])
        src[0] += 1
        src[1] += b.commission or zero
    expenses = Expense.objects.filter(date__gte=first, date__lt=nxt)
    spent = {}
    for e in expenses:
        spent[e.get_category_display()] = spent.get(e.get_category_display(), zero) + e.amount
    lines = [
        f"## {first:%m/%Y}" + (" (mês em andamento, até hoje)" if first == timezone.localdate().replace(day=1) else ""),
        f"- Serviços vendidos (confirmados/concluídos): {len(sold)} · pessoas: {people}",
        f"- Valor vendido: {_money(total)} · comissão TravelPipa: {_money(commission)} · entrou no caixa: {_money(cash_in)}",
        f"- Pedidos ainda sem fechar: {month.filter(status__in=(S.PENDING, S.CONTACTED)).count()}"
        f" · recusados: {month.filter(status=S.REJECTED).count()} · cancelados: {month.filter(status=S.CANCELLED).count()}",
    ]
    if by_exp:
        lines.append("- Por serviço (vendas, pessoas, valor, comissão):")
        for title, (n, p, t, c) in sorted(by_exp.items(), key=lambda kv: -kv[1][2]):
            lines.append(f"  - {title}: {n}, {p}, {_money(t)}, {_money(c)}")
    if by_source:
        lines.append("- Por origem (vendas, comissão): " + "; ".join(
            f"{name}: {n}, {_money(c)}" for name, (n, c) in by_source.items()))
    if spent:
        lines.append("- Despesas: " + "; ".join(f"{k}: {_money(v)}" for k, v in spent.items())
                     + f" · total {_money(sum(spent.values(), zero))}")
    return "\n".join(lines)


def ads_month(first):
    """Google Ads results of one month from the site's own data (spend typed in Despesas). No personal data."""
    from bookings.models import BookingRequest, Expense
    from panel import trips
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    zero = Decimal("0")
    S, Src = BookingRequest.Status, BookingRequest.Source
    month = BookingRequest.objects.select_related("experience__category").filter(
        preferred_date__gte=first, preferred_date__lt=nxt)
    from_ads = list(month.filter(source=Src.GOOGLE_ADS))
    sold = [b for b in from_ads if b.status in trips.SOLD_STATUSES]
    all_sold = month.filter(status__in=trips.SOLD_STATUSES).count()
    spend = sum((e.amount for e in Expense.objects.filter(
        date__gte=first, date__lt=nxt, category=Expense.Category.GOOGLE_ADS)), zero)
    commission = sum((b.commission or zero for b in sold), zero)
    cash = sum((b.cash_in for b in sold), zero)
    lost = sum(1 for b in from_ads if b.status in (S.REJECTED, S.CANCELLED))
    lines = [
        f"## {first:%m/%Y}" + (" (mês em andamento)" if first == timezone.localdate().replace(day=1) else ""),
        f"- Gasto lançado em Despesas > Google Ads: {_money(spend)}",
        f"- Pedidos vindos do anúncio: {len(from_ads)} · vendidos: {len(sold)} · recusados/cancelados: {lost}"
        f" · vendas totais do mês (todas as origens): {all_sold}",
        f"- Comissão das vendas do anúncio: {_money(commission)} · entrou no caixa: {_money(cash)}",
        f"- Custo por venda: {_money(spend / len(sold)) if sold else 'sem vendas do anúncio'}"
        f" · resultado (comissão − gasto): {_money(commission - spend)}",
    ]
    per = {}
    for b in from_ads:
        row = per.setdefault(b.trip_title_pt, [0, 0])
        row[0] += 1
        row[1] += b.status in trips.SOLD_STATUSES
    if per:
        lines.append("- Por serviço (pedidos do anúncio, vendidos): " + "; ".join(
            f"{title}: {n}, {s}" for title, (n, s) in sorted(per.items(), key=lambda kv: -kv[1][0])))
    return "\n".join(lines)


def ads():
    this_month = timezone.localdate().replace(day=1)
    months, first = [], this_month
    for _ in range(3):
        months.append(ads_month(first))
        first = (first - datetime.timedelta(days=1)).replace(day=1)
    note = ("Observação: o site marca como 'Google Ads' quem chegou por clique no anúncio (gclid ou utm cpc) "
            "nos 30 dias antes de reservar. Quem clicou no anúncio e chamou direto no WhatsApp pode aparecer como "
            "WhatsApp. O gasto só existe se o dono lançou em Despesas.")
    return "\n\n".join([f"Hoje: {timezone.localdate():%d/%m/%Y}.", note] + months)


def numbers():
    today = timezone.localdate()
    this_month = today.replace(day=1)
    last = (this_month - datetime.timedelta(days=1)).replace(day=1)
    before = (last - datetime.timedelta(days=1)).replace(day=1)
    from bookings.models import BookingRequest
    upcoming = BookingRequest.objects.filter(
        Q(preferred_date__gte=today, preferred_date__lt=today + datetime.timedelta(days=30)),
        status__in=("confirmed", "contacted", "pending")).count()
    return "\n\n".join([f"Hoje: {today:%d/%m/%Y}.", month_numbers(this_month), month_numbers(last),
                        month_numbers(before),
                        f"Serviços marcados para os próximos 30 dias (todos os status abertos): {upcoming}"])

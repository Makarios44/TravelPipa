"""
Claude API calls with a hard monthly cost limit.

Only urllib (like the other integrations of the site): no extra dependency. Every call is
recorded in Usage. Before calling, the worst case (prompt + the maximum answer) is added to
what the month already spent; if that could pass AGENTS_MONTHLY_LIMIT_USD, nothing is sent.
"""
import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from .models import Usage

logger = logging.getLogger(__name__)
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
MAX_PROMPT_CHARS = 120_000  # ~30-40k tokens: keeps Haiku in its cheapest price band (< 100k tokens)

# US$ per million tokens (input, output). Haiku 5.5: prompts up to 100k tokens.
PRICES = {
    "haiku": (Decimal("0.10"), Decimal("0.50")),
    "sonnet": (Decimal("2"), Decimal("10")),
    "opus": (Decimal("4"), Decimal("20")),
}


class AgentError(Exception):
    """Something the team should read (shown in the panel)."""


class BudgetExceeded(AgentError):
    pass


def configured():
    return bool(settings.ANTHROPIC_API_KEY)


def prices(model):
    for family, pair in PRICES.items():
        if family in model:
            return pair
    return PRICES["opus"]  # unknown model: assume the most expensive, never under-count


def monthly_limit():
    try:
        return Decimal(str(settings.AGENTS_MONTHLY_LIMIT_USD))
    except Exception:
        return Decimal("5")


def spent_this_month():
    first = timezone.localdate().replace(day=1)
    return Usage.objects.filter(created_at__date__gte=first).aggregate(s=Sum("cost_usd"))["s"] or Decimal("0")


def cost(model, input_tokens, output_tokens):
    pin, pout = prices(model)
    return (Decimal(input_tokens) * pin + Decimal(output_tokens) * pout) / Decimal(1_000_000)


def _post(payload):
    request = urllib.request.Request(API_URL, data=json.dumps(payload).encode(), method="POST", headers={
        "x-api-key": settings.ANTHROPIC_API_KEY,
        "anthropic-version": API_VERSION,
        "content-type": "application/json",
    })
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read().decode("utf-8"))


def call(agent, system, prompt, tool, max_tokens=4000):
    """
    Ask Claude and get back the arguments of ``tool`` (a dict that follows its schema).
    ``tool`` = {"name", "description", "input_schema"}. Raises AgentError / BudgetExceeded.
    """
    if not configured():
        raise AgentError("Falta a chave da API do Claude (ANTHROPIC_API_KEY) nas variáveis do Railway.")
    if len(prompt) > MAX_PROMPT_CHARS:
        prompt = prompt[:MAX_PROMPT_CHARS] + "\n[dados cortados para caber no limite]"
    model = settings.AGENTS_MODEL
    worst_case = cost(model, (len(system) + len(prompt)) // 3 + 500, max_tokens)
    limit = monthly_limit()
    spent = spent_this_month()
    if spent + worst_case > limit:
        raise BudgetExceeded(
            f"Teto do mês atingido: US$ {spent:.2f} gastos de US$ {limit:.2f}. "
            "Aumente AGENTS_MONTHLY_LIMIT_USD ou espere o mês virar.")
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
        "tools": [tool],
        "tool_choice": {"type": "tool", "name": tool["name"]},
    }
    try:
        data = _post(payload)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:300].decode("utf-8", "replace")
        Usage.objects.create(agent=agent, model=model, ok=False, error=f"HTTP {exc.code}: {detail}"[:300])
        logger.error("Claude API error %s: %s", exc.code, detail)
        raise AgentError(f"A API do Claude recusou o pedido (HTTP {exc.code}). {detail[:150]}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        Usage.objects.create(agent=agent, model=model, ok=False, error=str(exc)[:300])
        raise AgentError(f"Não consegui falar com a API do Claude: {exc}")
    usage = data.get("usage") or {}
    tin, tout = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    Usage.objects.create(agent=agent, model=data.get("model") or model, input_tokens=tin, output_tokens=tout,
                         cost_usd=cost(model, tin, tout))
    for block in data.get("content") or []:
        if block.get("type") == "tool_use" and block.get("name") == tool["name"]:
            return block.get("input") or {}
    if data.get("stop_reason") == "max_tokens":
        raise AgentError("A resposta ficou longa demais e foi cortada. Peça algo mais curto.")
    raise AgentError("A IA respondeu fora do formato esperado. Tente de novo.")

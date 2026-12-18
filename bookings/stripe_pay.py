"""
Stripe Checkout: the customer pays the booking deposit (or a payment link) by card on Stripe's own
page and comes back to the site. No card data ever reaches us. Brazilian and foreign cards, no CPF.

Security rule (same as Mercado Pago): a payment is only trusted after the site asks Stripe itself
(GET /v1/checkout/sessions/<id> with our secret key) and checks that it belongs to this booking or link,
is paid, in BRL and covers the amount. Webhooks and return URLs only tell us *which* session to check.

Keys live only in the server environment (Railway): STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET.
"""
import hashlib
import hmac
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

API = "https://api.stripe.com"
SESSION_ID = re.compile(r"^cs_(test|live)_[A-Za-z0-9]{10,240}$")
SIGNATURE_TOLERANCE = 300  # seconds
LOCALES = {"pt-br": "pt-BR", "en": "en", "es": "es"}
# Pinned so a change of the account's default API version never breaks checkout without notice.
API_VERSION = "2026-11-18.endive"


class StripeError(Exception):
    pass


def configured():
    key = settings.STRIPE_SECRET_KEY
    return key.startswith(("sk_", "rk_"))


def test_mode():
    return "_test_" in settings.STRIPE_SECRET_KEY


def valid_session_id(value):
    return bool(SESSION_ID.match(str(value or "")))


def _cents(amount):
    return int((Decimal(amount) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _flatten(data, prefix=""):
    """Stripe's form encoding: {"a": {"b": 1}, "c": [x]} -> a[b]=1, c[0]=x."""
    items = []
    for key, value in data.items() if isinstance(data, dict) else enumerate(data):
        name = f"{prefix}[{key}]" if prefix else str(key)
        if isinstance(value, (dict, list)):
            items += _flatten(value, name)
        elif value is not None and value != "":
            items.append((name, str(value)))
    return items


def _call(method, path, body=None, idempotency_key=None):
    headers = {
        "Authorization": f"Bearer {settings.STRIPE_SECRET_KEY}",
        "Stripe-Version": API_VERSION,
        "User-Agent": "TravelPipa/1.0",
    }
    data = None
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urllib.parse.urlencode(_flatten(body)).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    request = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:400]
        logger.error("Stripe %s %s -> %s: %s", method, path, exc.code, detail)
        raise StripeError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        logger.exception("Could not reach Stripe")
        raise StripeError(str(exc)) from exc


def _with_session_param(url):
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}stripe_session={{CHECKOUT_SESSION_ID}}"


def _session(reference, amount, name, description, email, return_url, lang, metadata, idempotency_key):
    body = {
        "mode": "payment",
        # Since API version 2026-09-30 "payment_method_types" is refused; this is the card-only switch now.
        "allowed_payment_method_types": ["card"],
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": "brl",
                "unit_amount": _cents(amount),
                "product_data": {"name": name[:250], "description": description[:500]},
            },
        }],
        "client_reference_id": reference,
        "customer_email": email or None,
        "locale": LOCALES.get(lang, "auto"),
        "success_url": _with_session_param(return_url),
        "cancel_url": return_url,
        "metadata": metadata,
        "payment_intent_data": {"description": description[:500], "metadata": metadata},
    }
    data = _call("POST", "/v1/checkout/sessions", body, idempotency_key=idempotency_key)
    url, session_id = data.get("url") or "", str(data.get("id") or "")
    if not url or not valid_session_id(session_id):
        raise StripeError("Stripe did not return a checkout page")
    return session_id, url


def create_deposit_session(booking, return_url, lang):
    """Opens a Stripe Checkout page for the booking deposit and stores its session on the booking."""
    title = booking.experience.title_pt if booking.experience else booking.experience_title
    session_id, url = _session(
        reference=str(booking.uuid), amount=booking.deposit_amount,
        name=f"Sinal — {title}", description=f"Reserva {booking.reference} — TravelPipa",
        email=booking.email, return_url=return_url, lang=lang,
        metadata={"booking": booking.reference, "kind": "deposit"},
        # A new key per minute: retrying a click reuses the page, a later visit gets a fresh one.
        idempotency_key=f"dep-{booking.uuid}-{booking.deposit_amount}-{int(time.time() // 60)}",
    )
    booking.stripe_session_id = session_id
    fields = ["stripe_session_id", "updated_at"]
    if booking.payment_status in ("", "rejected", "cancelled"):
        booking.payment_status = "waiting"
        fields.append("payment_status")
    booking.save(update_fields=fields)
    return url


def create_link_session(link, return_url, lang):
    """Opens a Stripe Checkout page for a payment link."""
    booking = link.booking
    title = booking.experience.title_pt if booking.experience else booking.experience_title
    session_id, url = _session(
        reference=link.external_reference, amount=link.amount,
        name=(link.description or f"Pagamento — {title}"), description=f"Reserva {booking.reference} — TravelPipa",
        email=booking.email, return_url=return_url, lang=lang,
        metadata={"booking": booking.reference, "kind": "payment_link", "payment_link": str(link.token)},
        idempotency_key=f"pay-{link.token}-{link.amount}-{int(time.time() // 60)}",
    )
    link.stripe_session_id = session_id
    link.save(update_fields=["stripe_session_id"])
    return url


def _paid_amount(data):
    """(paid, amount in reais) of a session, read from Stripe's own data."""
    paid = data.get("status") == "complete" and data.get("payment_status") == "paid"
    amount = (Decimal(int(data.get("amount_total") or 0)) / 100).quantize(Decimal("0.01"))
    return paid and str(data.get("currency") or "").lower() == "brl", amount


def _sync_link(session_id, data, token, expected_link=None):
    from .models import PaymentLink

    with transaction.atomic():
        try:
            link = PaymentLink.objects.select_for_update().select_related("booking").filter(token=token).first()
        except (ValueError, ValidationError):
            link = None
        if link is None or (expected_link is not None and link.pk != expected_link.pk):
            logger.warning("Stripe session %s has no matching payment link", session_id)
            return None, False
        paid, amount = _paid_amount(data)
        if not paid or link.status in ("paid", "cancelled"):
            return link, False
        if amount < link.amount:
            logger.error("Stripe session %s for link %s does not cover the amount (%s); not marked as paid",
                         session_id, link.pk, amount)
            return link, False
        link.status = "paid"
        link.paid_with = "card"
        link.stripe_session_id = session_id
        link.paid_amount = amount
        link.paid_at = link.paid_at or timezone.now()
        link.save(update_fields=["status", "paid_with", "stripe_session_id", "paid_amount", "paid_at"])
    return link, True


def sync_session(session_id, expected_booking=None, expected_link=None):
    """
    Asks Stripe about this checkout session and marks the deposit (or payment link) it belongs to as paid.
    Returns (booking or payment link, newly_paid). Raises StripeError if Stripe can't be reached.
    """
    from .models import BookingRequest

    if not valid_session_id(session_id):
        return None, False
    data = _call("GET", f"/v1/checkout/sessions/{session_id}")
    reference = str(data.get("client_reference_id") or "")
    if reference.startswith("pay:"):
        if expected_booking is not None:
            return None, False
        return _sync_link(session_id, data, reference[4:], expected_link)
    if expected_link is not None:
        return None, False
    with transaction.atomic():
        try:
            booking = BookingRequest.objects.select_for_update().filter(uuid=reference).first() if reference else None
        except (ValueError, ValidationError):
            booking = None
        if booking is None or (expected_booking is not None and booking.pk != expected_booking.pk):
            logger.warning("Stripe session %s has no matching booking (%r)", session_id, reference)
            return None, False
        paid, amount = _paid_amount(data)
        if not paid or booking.payment_status in ("paid", "refunded"):
            return booking, False
        if booking.deposit_amount and amount < booking.deposit_amount:
            logger.error("Stripe session %s for %s does not cover the deposit (%s); not marked as paid",
                         session_id, booking.reference, amount)
            return booking, False
        booking.payment_status = "paid"
        booking.paid_with = "card"
        booking.stripe_session_id = session_id
        booking.paid_amount = amount
        booking.paid_at = booking.paid_at or timezone.now()
        fields = ["payment_status", "paid_with", "stripe_session_id", "paid_amount", "paid_at", "updated_at"]
        if booking.status in (BookingRequest.Status.PENDING, BookingRequest.Status.CONTACTED):
            booking.status = BookingRequest.Status.CONFIRMED  # deposit paid = the date is secured
            fields.append("status")
        booking.save(update_fields=fields)
    return booking, True


def valid_signature(payload, header, now=None):
    """Checks the Stripe-Signature header (HMAC-SHA256 of "<t>.<raw body>" with the webhook secret)."""
    secret = settings.STRIPE_WEBHOOK_SECRET
    if not secret:
        return False  # without the secret we cannot tell Stripe from anyone else
    parts = [p.strip().split("=", 1) for p in (header or "").split(",") if "=" in p]
    timestamps = [v for k, v in parts if k == "t"]
    signatures = [v for k, v in parts if k == "v1"]
    if not timestamps or not signatures or not timestamps[0].isdigit():
        return False
    if abs((now or time.time()) - int(timestamps[0])) > SIGNATURE_TOLERANCE:
        return False
    signed = timestamps[0].encode() + b"." + payload
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)

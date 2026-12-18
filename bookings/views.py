import json

from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import translation
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache

from core.antispam import rate_limited
from core.context_processors import whatsapp_link
from core.forms import ReviewForm
from core.google_reviews import write_review_url
from core.i18n import current_suffix
from core.middleware import AdSourceMiddleware
from core.models import SiteSettings, Testimonial
from core.templatetags.travelpipa import money
from core.things_to_do import combine_with
from tours.models import Experience

from . import mercadopago, stripe_pay, voucher as vouchers
from .forms import BookingRequestForm
from .models import BookingRequest, PaymentLink
from .voucher import _brl
from .notifications import (absolute, notify_deposit_paid, notify_link_paid, notify_new_booking,
                            notify_new_review)

SESSION_KEY = "last_booking_reference"


@never_cache
def booking_request(request):
    preselected = None
    slug = request.GET.get("experience", "").strip()
    if slug:
        preselected = Experience.objects.published().filter(slug=slug).first()

    if request.method == "POST":
        form = BookingRequestForm(request.POST)
        if rate_limited(request, "booking"):
            form.add_error(None, _("Too many requests from this connection. Please try again later or contact us on WhatsApp."))
        elif form.is_valid():
            booking = form.save()
            ad_source = AdSourceMiddleware.source_for(request)
            if ad_source:
                booking.source = ad_source
                booking.save(update_fields=["source"])
            notify_new_booking(request, booking)
            request.session[SESSION_KEY] = booking.reference
            return redirect("bookings:thanks")
        preselected = form.cleaned_data.get("experience") if hasattr(form, "cleaned_data") else preselected
    else:
        initial = {"experience": preselected.pk} if preselected else {}
        form = BookingRequestForm(initial=initial)

    return render(request, "bookings/booking_form.html", {"form": form, "preselected": preselected,
                                                          "deposits_online": online_payments()})


@never_cache
def booking_thanks(request):
    reference = request.session.get(SESSION_KEY)
    if not reference:
        return redirect("bookings:request")
    booking = BookingRequest.objects.filter(reference=reference).select_related("experience__category").first()
    if not booking:
        return redirect("bookings:request")
    site = SiteSettings.load()
    title = booking.experience.title if booking.experience else booking.experience_title
    message = _("Hello! I just made booking %(ref)s for \"%(title)s\".") % {"ref": reference, "title": title}
    # Only non-personal information is shown on this page.
    return render(request, "bookings/booking_thanks.html", {
        "reference": reference,
        "experience_title": title,
        "round_trip": booking.round_trip,
        "is_transfer": bool(booking.experience and booking.experience.is_transfer),
        "quoted_total": money(booking.quoted_total, booking.experience.currency if booking.experience else "BRL")
        if booking.quoted_total is not None else "",
        "whatsapp_url": whatsapp_link(site, message),
        "combine": combine_with(booking.experience),
        **_deposit_context(booking),
    })


@never_cache
def booking_link(request, token):
    """A booking agreed on WhatsApp: the customer fills in their details and pays the deposit."""
    from . import booking_link as links
    from .models import BookingLink
    link = get_object_or_404(BookingLink.objects.select_related("experience__category", "booking"), token=token)
    t = links.texts(link)
    form = links.LinkDetailsForm(request.POST or None, link=link,
                                 initial={"full_name": link.full_name, "phone": link.phone,
                                          "preferred_date": link.preferred_date, "pickup_time": link.pickup_time,
                                          "people": link.people or 2, "round_trip": "round" if link.round_trip else "one",
                                          "return_date": link.return_date, "return_time": link.return_time})
    if request.method == "POST" and not link.is_used and not link.is_expired:
        if rate_limited(request, "booking"):
            form.add_error(None, _("Too many requests from this connection. Please try again later or contact us on WhatsApp."))
        elif form.is_valid():
            booking = links.create_booking(link, form)
            notify_new_booking(request, booking)
            if booking.deposit_amount:
                return redirect("bookings:deposit", token=booking.uuid)
            request.session[SESSION_KEY] = booking.reference
            return redirect("bookings:thanks")
    lang = link.service_language
    people = form["people"].value() if request.method == "POST" else (link.people or 2)
    try:
        people = max(1, min(int(people), 60))
    except (TypeError, ValueError):
        people = link.people or 2
    deposit = link.deposit_for(people) if links.payments_on() else None
    site = SiteSettings.load()
    response = render(request, "bookings/booking_link.html", {
        "link": link, "t": t, "form": form, "title": links.title_for(link),
        "total": _brl(link.total_price, lang), "deposit": _brl(deposit, lang) if deposit else "",
        "due": _brl(max(link.total_price - (deposit or 0), 0), lang),
        "deposit_table": links.deposit_table(link),
        "deposit_page": reverse("bookings:deposit", args=[link.booking.uuid]) if link.is_used else "",
        "whatsapp_url": whatsapp_link(site, f"{t['title']}: {links.title_for(link)}"),
    })
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def online_payments():
    """True when the deposit can be paid on the site (Pix by Mercado Pago and/or card by Stripe)."""
    return mercadopago.configured() or stripe_pay.configured()


def _deposit_context(booking):
    if not (online_payments() and booking.deposit_amount):
        return {}
    currency = booking.experience.currency if booking.experience else "BRL"
    return {"deposit_url": reverse("bookings:deposit", args=[booking.uuid]),
            "deposit": money(booking.deposit_amount, currency)}


def suggested_display_name(full_name):
    parts = [p for p in (full_name or "").split() if p]
    if not parts:
        return ""
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


@never_cache
def review(request, token):
    """Personal review page of a booking: one review per booking, then the Google button."""
    booking = get_object_or_404(BookingRequest.objects.select_related("experience__category"), uuid=token)
    site = SiteSettings.load()
    existing = Testimonial.objects.filter(booking=booking).first()
    form = None
    if existing is None:
        if request.method == "POST":
            form = ReviewForm(request.POST)
            if rate_limited(request, "review"):
                form.add_error(None, _("Too many requests from this connection. Please try again later."))
            elif form.is_valid():
                data = form.cleaned_data
                lang = get_language() or "en"
                existing = Testimonial.objects.create(
                    author_name=data["author_name"].strip(), author_country=data["author_country"].strip(),
                    experience=booking.experience, rating=data["rating"],
                    **{f"text_{current_suffix(lang)}": data["text"].strip()},
                    source="TravelPipa", review_date=timezone.localdate(), language=lang,
                    booking=booking, from_customer=True, confirmed_real=True, active=False,
                )
                notify_new_review(request, existing)
                return redirect(request.path + "?ok=1")
        else:
            form = ReviewForm(initial={"author_name": suggested_display_name(booking.full_name), "rating": None})
    response = render(request, "bookings/review.html", {
        "form": form,
        "booking": booking,
        "experience_title": booking.experience.title if booking.experience else booking.experience_title,
        "review": existing,
        "just_sent": existing is not None and request.GET.get("ok") == "1",
        "google_review_url": write_review_url(site.google_place_id),
    })
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _deposit_urls(request, booking):
    lang = get_language() or "en"
    with translation.override(lang):
        page = reverse("bookings:deposit", args=[booking.uuid])
    return absolute(request, page), absolute(request, reverse("mercadopago_webhook"))


def _see_other(url):
    """303 redirect to the payment provider's page (the browser then GETs it)."""
    response = HttpResponseRedirect(url)
    response.status_code = 303
    return response


def _can_pay_deposit(booking):
    closed = booking.status in (BookingRequest.Status.REJECTED, BookingRequest.Status.CANCELLED)
    return (booking.deposit_amount and not closed
            and booking.payment_status not in (BookingRequest.PaymentStatus.PAID, BookingRequest.PaymentStatus.REFUNDED))


def _deposit_page_url(request, booking):
    lang = get_language() or "en"
    with translation.override(lang):
        return absolute(request, reverse("bookings:deposit", args=[booking.uuid]))


@never_cache
def deposit(request, token):
    """Customer page of the booking deposit: pay by Pix (Mercado Pago) or card (Stripe), or see that it is paid."""
    booking = get_object_or_404(BookingRequest.objects.select_related("experience__category"), uuid=token)
    newly_paid = False
    payment_id = request.GET.get("payment_id") or request.GET.get("collection_id")
    if payment_id and mercadopago.configured() and booking.payment_status != BookingRequest.PaymentStatus.PAID:
        try:
            newly_paid = mercadopago.sync_payment(payment_id, expected_booking=booking)[1]
        except mercadopago.MercadoPagoError:
            newly_paid = False
    session_id = request.GET.get("stripe_session")
    if session_id and stripe_pay.configured() and booking.payment_status != BookingRequest.PaymentStatus.PAID:
        try:
            newly_paid = stripe_pay.sync_session(session_id, expected_booking=booking)[1] or newly_paid
        except stripe_pay.StripeError:
            pass
    booking.refresh_from_db()
    if newly_paid:
        notify_deposit_paid(request, booking)

    closed = booking.status in (BookingRequest.Status.REJECTED, BookingRequest.Status.CANCELLED)
    paid = booking.payment_status == BookingRequest.PaymentStatus.PAID
    can_pay = _can_pay_deposit(booking)
    pay_url, error = "", request.GET.get("card") == "error"
    if can_pay and mercadopago.configured():
        pay_url = booking.mp_init_point
        if not pay_url:
            return_url, webhook_url = _deposit_urls(request, booking)
            try:
                pay_url = mercadopago.create_preference(booking, return_url, webhook_url)
            except mercadopago.MercadoPagoError:
                error = True
    card = bool(can_pay and stripe_pay.configured())
    site = SiteSettings.load()
    title = booking.experience.title if booking.experience else booking.experience_title
    message = _("Hello! I have a question about the deposit of booking %(ref)s.") % {"ref": booking.reference}
    currency = booking.experience.currency if booking.experience else "BRL"
    response = render(request, "bookings/deposit.html", {
        "booking": booking,
        "experience_title": title,
        "deposit": money(booking.deposit_amount, currency) if booking.deposit_amount else "",
        "total": money(booking.quoted_total, currency) if booking.quoted_total else "",
        "paid": paid,
        "closed": closed,
        "pay_url": pay_url,
        "card": card,
        "card_url": reverse("bookings:deposit_card", args=[booking.uuid]) if card else "",
        "error": error,
        "status": request.GET.get("status") or booking.payment_status,
        "whatsapp_url": whatsapp_link(site, message),
    })
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@csrf_exempt
@require_http_methods(["POST"])
def deposit_card(request, token):
    """Opens Stripe's card page for the deposit (POST only, so links and crawlers never create sessions).

    No CSRF check on purpose: the secret is the booking's UUID in the URL, and a forged POST could only
    open a Stripe page that nobody pays. The check blocked real customers (stale tokens after a login on
    another tab, "Origin: null" from privacy settings) and showed them a bare 403."""
    booking = get_object_or_404(BookingRequest.objects.select_related("experience"), uuid=token)
    page = _deposit_page_url(request, booking)
    if not (stripe_pay.configured() and _can_pay_deposit(booking)):
        return redirect(page)
    if rate_limited(request, "card"):
        return redirect(page + "?card=error")
    try:
        url = stripe_pay.create_deposit_session(booking, page, get_language() or "en")
    except stripe_pay.StripeError:
        return redirect(page + "?card=error")
    return _see_other(url)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def mercadopago_webhook(request):
    """Mercado Pago tells us that a payment changed; we ask Mercado Pago what happened."""
    if not mercadopago.configured():
        return HttpResponse(status=200)
    try:
        payload = json.loads(request.body or b"{}") if request.method == "POST" else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    kind = payload.get("type") or payload.get("topic") or request.GET.get("type") or request.GET.get("topic")
    data_id = ((payload.get("data") or {}).get("id") if isinstance(payload.get("data"), dict) else None) \
        or request.GET.get("data.id") or request.GET.get("id")
    if kind != "payment" or not data_id:
        return HttpResponse(status=200)  # other topics (merchant orders, tests) are not needed
    if not mercadopago.valid_signature(request, request.GET.get("data.id") or data_id):
        return HttpResponse(status=401)
    try:
        paid_for, newly_paid = mercadopago.sync_payment(data_id)
    except mercadopago.MercadoPagoError:
        return HttpResponse(status=502)  # Mercado Pago tries again later
    if newly_paid:
        if isinstance(paid_for, PaymentLink):
            notify_link_paid(request, paid_for)
        else:
            notify_deposit_paid(request, paid_for)
    return HttpResponse(status=200)


@never_cache
def payment(request, token):
    """A payment link sent by the team: the customer pays the amount by Pix on Mercado Pago."""
    from . import payment_link as payments
    link = get_object_or_404(PaymentLink.objects.select_related("booking__experience__category"), token=token)
    newly_paid = False
    payment_id = request.GET.get("payment_id") or request.GET.get("collection_id")
    if payment_id and mercadopago.configured() and not link.is_paid:
        try:
            newly_paid = mercadopago.sync_payment(payment_id, expected_link=link)[1]
        except mercadopago.MercadoPagoError:
            newly_paid = False
    session_id = request.GET.get("stripe_session")
    if session_id and stripe_pay.configured() and not link.is_paid:
        try:
            newly_paid = stripe_pay.sync_session(session_id, expected_link=link)[1] or newly_paid
        except stripe_pay.StripeError:
            pass
    link.refresh_from_db()
    if newly_paid:
        notify_link_paid(request, link)

    pay_url, error = "", False
    if link.is_open and mercadopago.configured():
        pay_url = link.mp_init_point
        if not pay_url:
            try:
                pay_url = mercadopago.create_link_preference(
                    link, absolute(request, reverse("payment", args=[link.token])),
                    absolute(request, reverse("mercadopago_webhook")))
            except mercadopago.MercadoPagoError:
                error = True
    ctx = payments.context(link)
    t = ctx["t"]
    returned = request.GET.get("status") or request.GET.get("collection_status") or ""
    ctx.update({
        "pay_url": pay_url, "error": error or request.GET.get("card") == "error", "online": online_payments(),
        "card_url": reverse("payment_card", args=[link.token]) if link.is_open and stripe_pay.configured() else "",
        "processing": link.status == PaymentLink.Status.IN_PROCESS or returned in ("pending", "in_process"),
        "failed": returned in ("rejected", "failure", "null") and link.is_open,
        "help_url": whatsapp_link(SiteSettings.load(), t["help_msg"].format(ref=link.booking.reference)),
    })
    response = render(request, "bookings/payment.html", ctx)
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@csrf_exempt
@require_http_methods(["POST"])
def payment_card(request, token):
    """Opens Stripe's card page for a payment link (POST only; no CSRF check, see deposit_card)."""
    link = get_object_or_404(PaymentLink.objects.select_related("booking__experience"), token=token)
    page = absolute(request, reverse("payment", args=[link.token]))
    if not (stripe_pay.configured() and link.is_open):
        return redirect(page)
    if rate_limited(request, "card"):
        return redirect(page + "?card=error")
    from . import payment_link as payments
    try:
        url = stripe_pay.create_link_session(link, page, payments.lang_of(link))
    except stripe_pay.StripeError:
        return redirect(page + "?card=error")
    return _see_other(url)


@csrf_exempt
@require_http_methods(["POST"])
def stripe_webhook(request):
    """Stripe tells us that a checkout finished; we check the signature, then ask Stripe what happened."""
    if not stripe_pay.configured():
        return HttpResponse(status=200)
    if not stripe_pay.valid_signature(request.body, request.headers.get("Stripe-Signature", "")):
        return HttpResponse(status=400)
    try:
        event = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    if event.get("type") not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        return HttpResponse(status=200)
    session_id = ((event.get("data") or {}).get("object") or {}).get("id")
    try:
        paid_for, newly_paid = stripe_pay.sync_session(session_id)
    except stripe_pay.StripeError:
        return HttpResponse(status=502)  # Stripe tries again later
    if newly_paid:
        if isinstance(paid_for, PaymentLink):
            notify_link_paid(request, paid_for)
        else:
            notify_deposit_paid(request, paid_for)
    return HttpResponse(status=200)


def _voucher_response(request, booking, context):
    response = render(request, "bookings/voucher.html", context)
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
def voucher(request, token):
    """Customer voucher, in the customer's language."""
    booking = get_object_or_404(BookingRequest.objects.select_related("experience__category"), uuid=token)
    if not vouchers.is_available(booking):
        raise Http404
    site = SiteSettings.load()
    kind = "volta" if request.GET.get("trecho") == "volta" and booking.round_trip and booking.return_date else "ida"
    ctx = vouchers.client_context(booking, kind)
    from . import receipt as receipts
    ctx.update({"labels": ctx["t"], "heading": ctx["t"]["title_return" if kind == "volta" else "title"],
                "is_driver": False, "site": site, "help_url": whatsapp_link(site, f"{booking.reference}"),
                "receipt_url": reverse("receipt", args=[booking.uuid]) if receipts.is_available(booking) else "",
                "receipt_label": receipts.TEXTS.get(booking.service_language, receipts.TEXTS["en"])["title"]})
    return _voucher_response(request, booking, ctx)


@never_cache
def receipt(request, token):
    """Deposit receipt, in the customer's language (printable as PDF)."""
    from . import receipt as receipts
    booking = get_object_or_404(BookingRequest.objects.select_related("experience__category"), uuid=token)
    if not receipts.is_available(booking):
        raise Http404
    response = render(request, "bookings/receipt.html", receipts.context(booking))
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
def driver_voucher(request, token):
    """Driver voucher (Portuguese): customer contact and the amount to collect."""
    qs = BookingRequest.objects.select_related("experience__category")
    booking, kind = qs.filter(driver_token=token).first(), "ida"
    if not booking:
        booking, kind = qs.filter(return_driver_token=token).first(), "volta"
    if not booking or not vouchers.is_available(booking):
        raise Http404
    ctx = vouchers.driver_context(booking, kind)
    labels = dict(vouchers.CLIENT["pt-br"], due_how="Receber por Pix ou dinheiro.", name="Cliente")
    ctx.update({"labels": labels, "heading": "Voucher da volta" if kind == "volta" else "Voucher da viagem",
                "is_driver": True, "lang": "pt-br"})
    return _voucher_response(request, booking, ctx)

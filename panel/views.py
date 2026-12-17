"""
TravelPipa management panel ("Gestão"): a simple, mobile-friendly area for the
team to manage tours, photos, bookings and site information, without the
technical Django admin.

Access: logged-in staff users only (is_staff). Every change is a POST with CSRF.
"""
import datetime
import re
import hashlib
import json
from functools import wraps
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from bookings import driver_message, mercadopago, voucher as vouchers

from . import trips
from bookings.models import BookingRequest
from core.antispam import client_ip_hash
from core.models import ContactMessage, SiteSettings, Testimonial
from tours.models import Category, Experience, ExperienceImage

from .forms import (BookingUpdateForm, DriverForm, ExtraServiceFormSet, ManualBookingForm, ReturnLegForm, VoucherForm, CategoryForm, PriceSeasonForm, ExperienceForm, PanelLoginForm, PanelPasswordChangeForm,
                    PhotoAltForm, PhotoUploadForm, SiteSettingsForm, TestimonialForm)

ACTIVE_STATUSES = [BookingRequest.Status.PENDING, BookingRequest.Status.CONTACTED, BookingRequest.Status.CONFIRMED]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def staff_required(view):
    @wraps(view)
    @never_cache
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('panel:login')}?next={quote(request.get_full_path())}")
        if not request.user.is_staff:
            logout(request)
            messages.error(request, "Este usuário não tem acesso ao painel.")
            return redirect("panel:login")
        response = view(request, *args, **kwargs)
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response
    return wrapper


def panel_render(request, template, context=None, status=200):
    context = context or {}
    context.setdefault("site", SiteSettings.load())
    context["nav_counts"] = {
        "bookings": BookingRequest.objects.filter(status=BookingRequest.Status.PENDING).count(),
        "reminders": len(trips.reminders()),
        "messages": ContactMessage.objects.filter(handled=False).count(),
        "reviews": Testimonial.objects.awaiting_approval().count(),
    }
    context["section"] = context.get("section", "")
    return render(request, template, context, status=status)


def wants_json(request):
    return request.headers.get("X-Requested-With") == "fetch"


def back(request, default):
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect(default)


# --------------------------------------------------------------------------
# Login / logout / password
# --------------------------------------------------------------------------
def _lock_key(request, username):
    return f"panel-login:{client_ip_hash(request)}:{(username or '').strip().lower()}"


def _user_lock_key(username):
    """Attempts on one username from any IP (stops attacks spread over many addresses)."""
    digest = hashlib.sha256((username or "").strip().lower().encode()).hexdigest()[:32]
    return f"panel-login-user:{digest}"


def _user_limit():
    return settings.PANEL_LOGIN_MAX_ATTEMPTS * 4


@never_cache
def login_view(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("panel:dashboard")
    form = PanelLoginForm(request, data=request.POST or None)
    locked = False
    if request.method == "POST":
        username = request.POST.get("username")
        key = _lock_key(request, username)
        user_key = _user_lock_key(username)
        attempts = cache.get(key, 0)
        if attempts >= settings.PANEL_LOGIN_MAX_ATTEMPTS or cache.get(user_key, 0) >= _user_limit():
            locked = True
            form = PanelLoginForm(request)  # do not even check the password
        elif form.is_valid():
            cache.delete(key)
            cache.delete(user_key)
            login(request, form.get_user())
            nxt = request.POST.get("next") or request.GET.get("next")
            if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
                return redirect(nxt)
            return redirect("panel:dashboard")
        else:
            cache.set(key, attempts + 1, settings.PANEL_LOGIN_LOCK_MINUTES * 60)
            cache.set(user_key, cache.get(user_key, 0) + 1, settings.PANEL_LOGIN_LOCK_MINUTES * 60)
            if attempts + 1 >= settings.PANEL_LOGIN_MAX_ATTEMPTS:
                locked = True
    response = render(request, "panel/login.html", {
        "form": form, "locked": locked, "lock_minutes": settings.PANEL_LOGIN_LOCK_MINUTES,
        "next": request.GET.get("next", ""), "site": SiteSettings.load()})
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "Você saiu do painel.")
    return redirect("panel:login")


@staff_required
def password_change(request):
    form = PanelPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Senha alterada.")
        return redirect("panel:dashboard")
    return panel_render(request, "panel/password.html", {"form": form, "section": "account"})


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
@staff_required
def dashboard(request):
    today = timezone.localdate()
    upcoming = (BookingRequest.objects.filter(preferred_date__gte=today, status__in=ACTIVE_STATUSES)
                .select_related("experience__category").order_by("preferred_date", "created_at")[:6])
    latest = BookingRequest.objects.select_related("experience__category").order_by("-created_at")[:5]
    # The agenda: every trip leg of today and the next two days (a round trip shows on both dates).
    horizon = today + datetime.timedelta(days=2)
    agenda_bookings = (BookingRequest.objects.select_related("experience__category")
                       .filter(status__in=trips.OPEN_STATUSES + (BookingRequest.Status.DONE,))
                       .filter(Q(preferred_date__range=(today, horizon)) | Q(return_date__range=(today, horizon))))
    by_day = {today + datetime.timedelta(days=i): [] for i in range(3)}
    for leg in trips.legs(agenda_bookings):
        if leg.date in by_day:
            by_day[leg.date].append(leg)
    names = ["Hoje", "Amanhã", "Depois de amanhã"]
    weekdays = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
    agenda = [{"name": names[i], "date": d, "weekday": weekdays[d.weekday()], "legs": by_day[d]}
              for i, d in enumerate(sorted(by_day))]
    return panel_render(request, "panel/dashboard.html", {
        "section": "dashboard",
        "agenda": agenda,
        "agenda_count": sum(len(d["legs"]) for d in agenda),
        "stats": {
            "pending": BookingRequest.objects.filter(status=BookingRequest.Status.PENDING).count(),
            "upcoming": BookingRequest.objects.filter(preferred_date__gte=today, status__in=ACTIVE_STATUSES).count(),
            "active_tours": Experience.objects.filter(active=True).count(),
            "inactive_tours": Experience.objects.filter(active=False).count(),
            "messages": ContactMessage.objects.filter(handled=False).count(),
            "reviews": Testimonial.objects.awaiting_approval().count(),
        },
        "upcoming": upcoming,
        "latest": latest,
        "demo_count": Experience.objects.filter(is_demo=True, active=True).count(),
    })


# --------------------------------------------------------------------------
# Experiences
# --------------------------------------------------------------------------
@staff_required
def experience_list(request):
    qs = Experience.objects.select_related("category").prefetch_related("images").annotate(
        photo_count=Count("images"))
    q = request.GET.get("q", "").strip()
    show = request.GET.get("show", "all")
    category = request.GET.get("category", "")
    if q:
        qs = qs.filter(Q(title_pt__icontains=q) | Q(title_en__icontains=q) | Q(title_es__icontains=q))
    if show == "active":
        qs = qs.filter(active=True)
    elif show == "inactive":
        qs = qs.filter(active=False)
    if category:
        qs = qs.filter(category__slug=category)
    qs = qs.order_by("category__order", "order", "title_pt")
    return panel_render(request, "panel/experience_list.html", {
        "section": "experiences", "experiences": qs, "q": q, "show": show, "category": category,
        "categories": Category.objects.order_by("order"),
    })


TOGGLE_FIELDS = {"active", "featured"}


@staff_required
@require_POST
def experience_toggle(request, pk, field):
    if field not in TOGGLE_FIELDS:
        return HttpResponseBadRequest("Campo inválido")
    exp = get_object_or_404(Experience, pk=pk)
    value = request.POST.get("value")
    new_value = (value == "1") if value in ("0", "1") else not getattr(exp, field)
    setattr(exp, field, new_value)
    exp.save(update_fields=[field, "updated_at"])
    label = {"active": ("ativado", "desativado"), "featured": ("em destaque", "sem destaque")}[field]
    text = f"“{exp}” {label[0] if new_value else label[1]}."
    if wants_json(request):
        return JsonResponse({"ok": True, "value": new_value, "message": text})
    messages.success(request, text)
    return back(request, "panel:experiences")


@staff_required
def experience_edit(request, pk=None):
    exp = get_object_or_404(Experience, pk=pk) if pk else None
    form = ExperienceForm(request.POST or None, request.FILES or None, instance=exp)
    if request.method == "POST":
        if form.is_valid():
            exp = form.save()
            messages.success(request, "Passeio salvo." if pk else "Passeio criado. Agora adicione as fotos.")
            return redirect("panel:experience_edit", pk=exp.pk)
        messages.error(request, "Confira os campos destacados em vermelho.")
    photos = list(exp.images.all()) if exp else []
    return panel_render(request, "panel/experience_form.html", {
        "section": "experiences", "form": form, "experience": exp, "photos": photos,
        "photo_forms": [(p, PhotoAltForm(instance=p, prefix=f"p{p.pk}")) for p in photos],
        "upload_form": PhotoUploadForm(),
    })


@staff_required
def experience_delete(request, pk):
    exp = get_object_or_404(Experience, pk=pk)
    if request.method == "POST":
        name = str(exp)
        with transaction.atomic():
            for image in exp.images.all():
                image.image.delete(save=False)
            if exp.video:
                exp.video.delete(save=False)
            if exp.video_poster:
                exp.video_poster.delete(save=False)
            exp.delete()
        messages.success(request, f"“{name}” foi excluído. As reservas antigas continuam no histórico.")
        return redirect("panel:experiences")
    return panel_render(request, "panel/confirm_delete.html", {
        "section": "experiences", "object": exp, "kind": "passeio",
        "cancel_url": reverse("panel:experience_edit", args=[exp.pk]),
        "warning": "As fotos e o vídeo deste passeio também serão apagados. "
                   "Se quiser apenas tirar do site, use o botão “Ativo”.",
    })


# ---------- Photos ----------
@staff_required
@require_POST
def photo_upload(request, pk):
    exp = get_object_or_404(Experience, pk=pk)
    form = PhotoUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        for error in form.errors.get("photos", []):
            messages.error(request, error)
        return redirect(reverse("panel:experience_edit", args=[pk]) + "#fotos")
    next_order = (exp.images.aggregate(m=Max("order"))["m"] or 0) + 1 if exp.images.exists() else 0
    has_cover = exp.images.filter(is_cover=True).exists()
    with transaction.atomic():
        for i, upload in enumerate(form.cleaned_data["photos"]):
            ExperienceImage.objects.create(experience=exp, image=upload, order=next_order + i,
                                           is_cover=(not has_cover and i == 0))
    count = len(form.cleaned_data["photos"])
    messages.success(request, f"{count} foto(s) adicionada(s)." + ("" if has_cover else " A primeira virou a capa."))
    return redirect(reverse("panel:experience_edit", args=[pk]) + "#fotos")


@staff_required
@require_POST
def photo_action(request, pk, photo_pk, action):
    photo = get_object_or_404(ExperienceImage, pk=photo_pk, experience_id=pk)
    url = reverse("panel:experience_edit", args=[pk]) + "#fotos"
    if action == "cover":
        photo.is_cover = True
        photo.album = ExperienceImage.Album.MAIN  # the cover belongs to the main gallery
        photo.save()  # model clears the previous cover
        messages.success(request, "Capa alterada.")
    elif action == "delete":
        was_cover = photo.is_cover
        photo.image.delete(save=False)
        photo.delete()
        if was_cover:
            first = ExperienceImage.objects.filter(experience_id=pk, album="").order_by("order", "id").first()
            if first:
                first.is_cover = True
                first.save()
        messages.success(request, "Foto excluída.")
    elif action in ("up", "down"):
        photos = list(ExperienceImage.objects.filter(experience_id=pk).order_by("order", "id"))
        index = photos.index(photo)
        swap = index - 1 if action == "up" else index + 1
        if 0 <= swap < len(photos):
            photos[index], photos[swap] = photos[swap], photos[index]
            for order, item in enumerate(photos):
                if item.order != order:
                    ExperienceImage.objects.filter(pk=item.pk).update(order=order)
    elif action == "alt":
        form = PhotoAltForm(request.POST, instance=photo, prefix=f"p{photo.pk}")
        if form.is_valid():
            form.save()
            if photo.album and not ExperienceImage.objects.filter(experience_id=pk, is_cover=True).exists():
                first = ExperienceImage.objects.filter(experience_id=pk, album="").order_by("order", "id").first()
                if first:
                    first.is_cover = True
                    first.save()
            messages.success(request, "Foto salva.")
        else:
            messages.error(request, "Não foi possível salvar a descrição.")
    else:
        return HttpResponseBadRequest("Ação inválida")
    return redirect(url)


@staff_required
@require_POST
def photo_reorder(request, pk):
    """Drag-and-drop order: JSON body {"order": [photo ids...]}."""
    exp = get_object_or_404(Experience, pk=pk)
    try:
        ids = [int(i) for i in json.loads(request.body or b"{}").get("order", [])]
    except (ValueError, TypeError, AttributeError):
        return HttpResponseBadRequest("Ordem inválida")
    valid = set(exp.images.values_list("pk", flat=True))
    if set(ids) != valid:
        return HttpResponseBadRequest("Ordem inválida")
    for order, photo_id in enumerate(ids):
        ExperienceImage.objects.filter(pk=photo_id).update(order=order)
    return JsonResponse({"ok": True, "message": "Ordem das fotos salva."})


# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------
@staff_required
def category_list(request):
    categories = Category.objects.annotate(total=Count("experiences")).order_by("order", "name_pt")
    return panel_render(request, "panel/category_list.html", {"section": "categories", "categories": categories})


@staff_required
def category_edit(request, pk=None):
    cat = get_object_or_404(Category, pk=pk) if pk else None
    form = CategoryForm(request.POST or None, request.FILES or None, instance=cat)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Categoria salva.")
            return redirect("panel:categories")
        messages.error(request, "Confira os campos destacados em vermelho.")
    return panel_render(request, "panel/simple_form.html", {
        "section": "categories", "form": form, "title": "Editar categoria" if cat else "Nova categoria",
        "back_url": reverse("panel:categories"), "multipart": True})


@staff_required
@require_POST
def category_toggle(request, pk):
    cat = get_object_or_404(Category, pk=pk)
    cat.active = not cat.active
    cat.save(update_fields=["active", "updated_at"])
    text = f"Categoria “{cat}” {'ativada' if cat.active else 'desativada'}."
    if wants_json(request):
        return JsonResponse({"ok": True, "value": cat.active, "message": text})
    messages.success(request, text)
    return redirect("panel:categories")


# --------------------------------------------------------------------------
# Bookings
# --------------------------------------------------------------------------
@staff_required
def booking_list(request):
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    when = request.GET.get("when", "")
    kind = request.GET.get("tipo", "")
    qs = BookingRequest.objects.select_related("experience__category")
    S = BookingRequest.Status
    transfer_q = (Q(experience__category__is_transfer=True)
                  | Q(experience__isnull=True) & (Q(round_trip=True) | ~Q(flight_number="")
                                                  | Q(experience_title__icontains="transfer")
                                                  | Q(experience_title__icontains="traslado")))
    if kind == "transfer":
        qs = qs.filter(transfer_q)
    elif kind == "passeio":
        qs = qs.exclude(transfer_q)
    else:
        kind = ""
    if status in S.values:
        qs = qs.filter(status=status)
    elif status != "all":  # default: only bookings still in progress
        status = ""
        qs = qs.filter(status__in=trips.OPEN_STATUSES)
    if q:
        qs = qs.filter(Q(reference__icontains=q) | Q(full_name__icontains=q) | Q(email__icontains=q)
                       | Q(phone__icontains=q) | Q(experience_title__icontains=q))
    if when == "upcoming":
        qs = qs.filter(preferred_date__gte=timezone.localdate()).order_by("preferred_date")
    else:
        qs = qs.order_by("-created_at")
    counts = dict(BookingRequest.objects.values_list("status").annotate(n=Count("id")))
    label = {value: text.split(" (")[0] for value, text in S.choices}
    label[S.PENDING] = "Novas"
    label[S.CANCELLED] = "Canceladas"
    tabs = ([("", "Em andamento", sum(counts.get(s, 0) for s in trips.OPEN_STATUSES))]
            + [(s, label[s], counts.get(s, 0)) for s in (S.PENDING, S.CONTACTED, S.CONFIRMED, S.DONE,
                                                          S.CANCELLED, S.REJECTED)]
            + [("all", "Todas", sum(counts.values()))])
    return panel_render(request, "panel/booking_list.html", {
        "section": "bookings", "bookings": qs[:200], "status": status, "q": q, "when": when, "tabs": tabs,
        "kind": kind, "kinds": [("", "Tudo"), ("transfer", "Transfers"), ("passeio", "Passeios")]})


def whatsapp_for(booking):
    if not booking.phone_digits:
        return ""
    greeting = {"pt-br": "Olá", "es": "Hola"}.get(booking.service_language, "Hello")
    first_name = booking.full_name.split()[0] if booking.full_name else ""
    title = booking.experience.title_pt if booking.experience else booking.experience_title
    body = {
        "pt-br": f"{greeting}, {first_name}! Aqui é da TravelPipa, sobre a sua reserva {booking.reference} ({title}).",
        "es": f"{greeting}, {first_name}! Te escribimos de TravelPipa sobre tu reserva {booking.reference} ({title}).",
    }.get(booking.service_language,
          f"{greeting}, {first_name}! This is TravelPipa about your booking {booking.reference} ({title}).")
    return f"https://wa.me/{booking.phone_digits}?text={quote(body)}"


def review_link(request, booking):
    """Personal review link of a booking, in the customer's language."""
    lang = booking.service_language if booking.service_language in dict(settings.LANGUAGES) else settings.LANGUAGE_CODE
    with translation.override(lang):
        path = reverse("bookings:review", args=[booking.uuid])
    return (settings.SITE_URL + path) if settings.SITE_URL else request.build_absolute_uri(path)


def deposit_link(request, booking):
    """Customer page to pay the deposit, in the customer's language."""
    if not (mercadopago.configured() and booking.deposit_amount):
        return ""
    lang = booking.service_language if booking.service_language in dict(settings.LANGUAGES) else settings.LANGUAGE_CODE
    with translation.override(lang):
        path = reverse("bookings:deposit", args=[booking.uuid])
    return (settings.SITE_URL + path) if settings.SITE_URL else request.build_absolute_uri(path)


DEPOSIT_MESSAGES = {
    "pt-br": "Olá, {name}! Para garantir a sua reserva {ref}, o sinal é de R$ {amount}. "
             "Você pode pagar com Pix por este link seguro do Mercado Pago: {url}",
    "es": "¡Hola, {name}! Para asegurar tu reserva {ref}, la seña es de R$ {amount}. "
          "Puedes pagar con Pix en este enlace seguro de Mercado Pago: {url}",
    "en": "Hi {name}! To secure your booking {ref}, the deposit is R$ {amount}. "
          "You can pay with Pix on this secure Mercado Pago link: {url}",
}


def deposit_whatsapp_for(booking, url):
    if not (url and booking.phone_digits) or booking.payment_status == BookingRequest.PaymentStatus.PAID:
        return ""
    first_name = booking.full_name.split()[0] if booking.full_name else ""
    amount = f"{booking.deposit_amount:.2f}".replace(".", ",")
    template = DEPOSIT_MESSAGES.get(booking.service_language, DEPOSIT_MESSAGES["en"])
    text = template.format(name=first_name, ref=booking.reference, amount=amount, url=url)
    return f"https://wa.me/{booking.phone_digits}?text={quote(text)}"


REVIEW_MESSAGES = {
    "pt-br": "Olá, {name}! Obrigado por passear com a TravelPipa. Pode nos contar como foi? "
             "Leva menos de 1 minuto: {url}",
    "es": "¡Hola, {name}! Gracias por viajar con TravelPipa. ¿Nos cuentas cómo fue? "
          "Te lleva menos de un minuto: {url}",
    "en": "Hi {name}! Thank you for travelling with TravelPipa. Could you tell us how it went? "
          "It takes less than a minute: {url}",
}


def review_whatsapp_for(booking, url):
    if not booking.phone_digits:
        return ""
    first_name = booking.full_name.split()[0] if booking.full_name else ""
    template = REVIEW_MESSAGES.get(booking.service_language, REVIEW_MESSAGES["en"])
    return f"https://wa.me/{booking.phone_digits}?text={quote(template.format(name=first_name, url=url))}"


@staff_required
def booking_detail(request, pk):
    booking = get_object_or_404(BookingRequest.objects.select_related("experience__category"), pk=pk)
    posted = request.POST.get("form", "") if request.method == "POST" else None
    is_driver_post = posted == "driver"
    is_voucher_post = posted == "voucher"
    form = BookingUpdateForm(request.POST if posted == "" else None, instance=booking)
    voucher_form = VoucherForm(request.POST if is_voucher_post else None, instance=booking)
    return_form = ReturnLegForm(request.POST if posted == "return" else None, instance=booking)
    if posted == "return" and return_form.is_valid():
        booking = return_form.save()
        if request.POST.get("action") == "email":
            error = vouchers.send_client_email(booking, request, "volta")
            if error:
                messages.error(request, error)
            else:
                messages.success(request, f"Voucher da volta enviado para {booking.email}.")
        else:
            messages.success(request, "Dados da volta salvos.")
        return redirect(reverse("panel:booking_detail", args=[pk]) + "#volta")
    if is_voucher_post and voucher_form.is_valid():
        booking = voucher_form.save()
        if request.POST.get("action") == "email":
            error = vouchers.send_client_email(booking, request)
            if error:
                messages.error(request, error)
            else:
                messages.success(request, f"Voucher enviado para {booking.email}.")
        else:
            messages.success(request, "Dados do voucher salvos.")
        return redirect(reverse("panel:booking_detail", args=[pk]) + "#voucher")
    driver_form = DriverForm(request.POST if is_driver_post else None,
                             request.FILES if is_driver_post else None, instance=booking)
    if is_driver_post and driver_form.is_valid():
        booking = driver_form.save()
        if request.POST.get("action") == "email":
            error = driver_message.send_email(booking)
            if error:
                messages.error(request, error)
            else:
                messages.success(request, f"Dados do motorista enviados para {booking.email}.")
        else:
            messages.success(request, "Motorista e carro salvos.")
        return redirect(reverse("panel:booking_detail", args=[pk]) + "#motorista")
    if posted == "" and form.is_valid():
        form.save()
        messages.success(request, f"Solicitação {booking.reference} atualizada.")
        return redirect("panel:booking_detail", pk=pk)
    url = review_link(request, booking)
    pay_url = deposit_link(request, booking)
    return panel_render(request, "panel/booking_detail.html", {
        "section": "bookings", "booking": booking, "form": form, "whatsapp_url": whatsapp_for(booking),
        "review": Testimonial.objects.filter(booking=booking).first(),
        "review_url": url, "review_whatsapp_url": review_whatsapp_for(booking, url),
        "mercadopago_ready": mercadopago.configured(),
        "deposit_url": pay_url, "deposit_whatsapp_url": deposit_whatsapp_for(booking, pay_url),
        "driver_form": driver_form, "driver_whatsapp_url": driver_message.whatsapp_url(booking),
        "driver_preview": driver_message.message_body(booking, "email") if booking.has_driver else "",
        "email_ready": driver_message.email_configured(),
        "voucher_form": voucher_form, "voucher_missing": vouchers.missing_for_voucher(booking),
        "legs": trips.legs_for(booking),
        **_group_context(booking, request),
        **(_voucher_links(request, booking) if not vouchers.missing_for_voucher(booking) else {}),
        **(_return_context(request, booking, return_form) if booking.round_trip and booking.return_date else {})})


def _group_context(booking, request=None):
    """The client's other services (a tour added to a transfer, etc.) and what is left to receive overall."""
    from bookings import receipt as receipts
    group = list(booking.client_group())
    from bookings import payment_link as payments
    for s in group:  # deposit receipt links and payment links, per service
        available = receipts.is_available(s)
        s.receipt_url = receipts.url(s, request) if available else ""
        s.receipt_whatsapp = receipts.whatsapp_url(s, request) if available else ""
        s.pay_links = [{"obj": p, "url": payments.url(p, request), "whatsapp": payments.whatsapp_url(p, request)}
                       for p in s.payment_links.all() if p.status != "cancelled"]
    active = [s for s in group if s.status not in (BookingRequest.Status.CANCELLED, BookingRequest.Status.REJECTED)]
    total = sum((s.total_price or 0) for s in active)
    deposit = sum((s.deposit_paid or 0) for s in active)
    due = sum((s.amount_due or 0) for s in active)
    partner_ok = all(s.driver_amount is not None and s.total_price is not None for s in active)
    partner = sum((s.driver_amount or 0) for s in active)
    no_price = [s.reference for s in active if s.total_price is None]
    missing = f"Falta o valor de venda de {', '.join(no_price)}." if no_price else ""
    return {"group": group, "group_active": active, "receipt_configured": receipts.configured(), "group_total": total, "group_deposit": deposit,
            "group_due": due, "group_partner": partner, "group_partner_ok": partner_ok,
            "group_commission": total - partner, "group_missing": missing}


def _return_context(request, booking, form):
    missing = vouchers.missing_for_voucher(booking, "volta")
    ctx = {"return_form": form, "return_missing": missing, "return_leg": vouchers.leg_for(booking, "volta")}
    if not missing:
        ctx.update({
            "return_client_url": vouchers.client_url(booking, request, "volta"),
            "return_driver_url": vouchers.driver_url(booking, request, "volta"),
            "return_client_whatsapp": vouchers.client_whatsapp_url(booking, request, "volta"),
            "return_driver_whatsapp": vouchers.driver_whatsapp_url(booking, request, "volta"),
        })
    return ctx


def _voucher_links(request, booking):
    return {
        "voucher_client_url": vouchers.client_url(booking, request),
        "voucher_driver_url": vouchers.driver_url(booking, request),
        "voucher_client_whatsapp": vouchers.client_whatsapp_url(booking, request),
        "voucher_driver_whatsapp": vouchers.driver_whatsapp_url(booking, request),
    }


@staff_required
def trip_list(request):
    """Confirmed trips, one row per leg: a round trip shows the return alone once the outbound is done."""
    past = request.GET.get("when") == "past"
    today = timezone.localdate()
    S = BookingRequest.Status
    if past:
        qs = BookingRequest.objects.select_related("experience__category").filter(status__in=trips.SOLD_STATUSES)
        legs = sorted(trips.legs(qs, done=True), key=lambda leg: (leg.date, leg.time or datetime.time()),
                      reverse=True)[:300]
    else:
        qs = BookingRequest.objects.select_related("experience__category").filter(status=S.CONFIRMED)
        legs = trips.legs(qs, done=False)[:300]
    return panel_render(request, "panel/trip_list.html", {
        "section": "trips", "days": trips.group_by_day(legs), "past": past, "today": today,
        "tomorrow": today + datetime.timedelta(days=1), "reminders": trips.reminders(today),
        "remind_days": trips.REMIND_DAYS})


@staff_required
@require_POST
def trip_leg(request, pk, kind):
    """Mark a leg as done (or undo)."""
    booking = get_object_or_404(BookingRequest, pk=pk)
    if kind not in ("ida", "volta", "unica"):
        raise Http404
    done = request.POST.get("undo") != "1"
    trips.mark_leg(booking, kind, done=done)
    name = {"ida": "Ida", "volta": "Volta"}.get(kind, "Viagem")
    if done:
        messages.success(request, f"{name} de {booking.full_name} ({booking.reference}) concluída."
                         + (" Reserva concluída." if booking.status == BookingRequest.Status.DONE else ""))
    else:
        messages.success(request, f"{name} de {booking.reference} voltou para as próximas viagens.")
    return redirect(request.POST.get("next") or reverse("panel:trips"))


@staff_required
def booking_create(request):
    """A booking that came in by WhatsApp, Instagram or referral: registered by the team."""
    main = None
    if request.GET.get("para", "").isdigit():
        main = BookingRequest.objects.filter(pk=request.GET["para"]).first()
        main = main and (main.parent or main)  # always attach to the client's first booking
    initial = None
    if main:
        initial = {"full_name": main.full_name, "phone": main.phone, "email": main.email,
                   "service_language": main.service_language, "source": main.source,
                   "people": max(main.people - len(main.children_list), 1), "children_ages": main.children_ages,
                   "status": BookingRequest.Status.CONFIRMED, "preferred_date": main.preferred_date}
    form = ManualBookingForm(request.POST or None, initial=initial)
    extras = ExtraServiceFormSet(request.POST if "extra-TOTAL_FORMS" in request.POST else None, prefix="extra")
    extras_ok = not extras.is_bound or extras.is_valid()
    if request.method == "POST" and form.is_valid() and extras_ok:
        with transaction.atomic():
            booking = form.save(commit=False)
            if main:
                booking.parent = main
            booking.save()
            added = []
            for extra in (extras if extras.is_bound else []):
                if extra.cleaned_data and not extra.cleaned_data.get("DELETE"):
                    service = extra.build(booking)
                    service.save()
                    added.append(service)
        n = len(added) + 1
        if main:
            messages.success(request, f"{n} serviço{'s' if n > 1 else ''} adicionado{'s' if n > 1 else ''} "
                                      f"para {booking.full_name}.")
        elif added:
            messages.success(request, f"Reserva de {booking.full_name} cadastrada com {n} serviços "
                                      f"({booking.reference} e mais {len(added)}).")
        else:
            messages.success(request, f"Reserva {booking.reference} de {booking.full_name} cadastrada.")
        return redirect("panel:booking_detail", pk=booking.pk)
    return panel_render(request, "panel/booking_manual.html",
                        {"section": "bookings", "form": form, "extras": extras, "booking": None, "main": main})


@staff_required
def booking_edit(request, pk):
    """Correct a booking's data (date, people, trip, amounts) after it was made."""
    booking = get_object_or_404(BookingRequest, pk=pk)
    form = ManualBookingForm(request.POST or None, instance=booking)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Dados da reserva {booking.reference} atualizados.")
        return redirect("panel:booking_detail", pk=pk)
    return panel_render(request, "panel/booking_manual.html", {"section": "bookings", "form": form, "booking": booking})


@staff_required
@require_POST
def client_amounts(request, pk):
    """Sale price, deposit and commission (or driver/guide amount) of one of the client's services."""
    booking = get_object_or_404(BookingRequest, pk=pk)
    services = booking.client_group()
    if request.POST.get("only", "").isdigit():
        services = services.filter(pk=request.POST["only"])
    back = reverse("panel:booking_detail", args=[pk]) + "#servicos"
    changed = []
    for s in services:
        back = reverse("panel:booking_detail", args=[pk]) + f"#svc-{s.pk}"
        posted = lambda name: f"{name}_{s.pk}" in request.POST  # noqa: E731
        try:
            total = _money_input(request.POST.get(f"total_{s.pk}")) if posted("total") else s.total_price
            deposit = _money_input(request.POST.get(f"deposit_{s.pk}")) if posted("deposit") else None
            commission = _money_input(request.POST.get(f"commission_{s.pk}")) if posted("commission") else None
            partner = _money_input(request.POST.get(f"partner_{s.pk}")) if posted("partner") else None
        except ValueError:
            messages.error(request, f"Valor inválido em {s.reference}. Use, por exemplo, 180 ou 180,50.")
            return redirect(back)
        old_commission, old_partner = s.commission, s.partner_amount
        driver = s.driver_amount
        if posted("commission") and commission != old_commission:
            # The commission was typed: the partner keeps the rest.
            driver = None if commission is None or total is None else total - commission
        elif posted("partner") and partner != old_partner:
            driver = partner
        elif total != s.total_price and s.driver_amount is not None and old_commission is not None \
                and total is not None:
            driver = total - old_commission  # new price, same commission
        if total is not None and driver is not None and not (0 <= driver <= total):
            messages.error(request, f"{s.reference}: a comissão e o valor do {s.staff_word} têm que caber na venda.")
            return redirect(back)
        if posted("deposit") and deposit is not None and total is not None and deposit > total:
            messages.error(request, f"{s.reference}: o sinal não pode ser maior que a venda.")
            return redirect(back)
        fields = []
        for name, value in (("total_price", total), ("driver_amount", driver)):
            if getattr(s, name) != value:
                setattr(s, name, value)
                fields.append(name)
        if posted("deposit") and deposit != s.deposit_received:
            s.deposit_received = deposit
            fields.append("deposit_received")
        if fields:
            s.save(update_fields=[*fields, "updated_at"])
            changed.append(s.reference)
    if changed:
        messages.success(request, "Valores salvos: " + ", ".join(changed) + ".")
    return redirect(back)


@staff_required
@require_POST
def booking_status(request, pk):
    """Quick cancel / reactivate from the booking page."""
    booking = get_object_or_404(BookingRequest, pk=pk)
    S = BookingRequest.Status
    action = request.POST.get("action")
    if action == "cancel":
        booking.status = S.CANCELLED
        messages.success(request, f"Reserva {booking.reference} cancelada. Ela está na aba Canceladas.")
    elif action == "reactivate":
        booking.status = S.CONFIRMED if booking.payment_status == booking.PaymentStatus.PAID else S.CONTACTED
        messages.success(request, f"Reserva {booking.reference} reativada.")
    else:
        raise Http404
    booking.save(update_fields=["status", "updated_at"])
    return redirect("panel:booking_detail", pk=pk)


def _money_input(value, allow_negative=False):
    from decimal import Decimal, InvalidOperation
    value = (value or "").strip().replace("R$", "").replace(" ", "")
    if not value:
        return None
    if "," in value:  # Brazilian format: 1.234,56
        value = value.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", value):  # 1.500 = mil e quinhentos, not 1,50
        value = value.replace(".", "")
    try:
        amount = Decimal(value).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError
    if amount < 0 and not allow_negative:
        raise ValueError
    return amount


@staff_required
@require_POST
def movement_add(request, pk):
    """Records one payment of a service: customer → agency/driver, or a hand-over between agency and driver."""
    from bookings.models import BookingMovement
    booking = get_object_or_404(BookingRequest, pk=pk)
    back_pk = request.POST.get("back", "")
    back = reverse("panel:booking_detail", args=[int(back_pk) if back_pk.isdigit() else pk]) + f"#svc-{pk}"
    kind = request.POST.get("kind", "")
    if kind not in BookingMovement.Kind.values:
        messages.error(request, "Escolha o tipo de movimentação.")
        return redirect(back)
    try:
        amount = _money_input(request.POST.get("amount"))
    except ValueError:
        amount = None
    if not amount:
        messages.error(request, "Valor inválido. Use, por exemplo, 215 ou 215,50.")
        return redirect(back)
    day = parse_date(request.POST.get("date") or "") or timezone.localdate()
    move = BookingMovement.objects.create(booking=booking, kind=kind, amount=amount, date=day,
                                          note=(request.POST.get("note") or "").strip()[:120])
    brl = lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")  # noqa: E731
    messages.success(request, f"{booking.reference}: {move.get_kind_display().lower()} {brl(amount)}.")
    return redirect(back)


@staff_required
@require_POST
def movement_delete(request, pk):
    from bookings.models import BookingMovement
    move = get_object_or_404(BookingMovement, pk=pk)
    booking = move.booking
    back_pk = request.POST.get("back", "")
    move.delete()
    messages.success(request, f"Movimentação de {booking.reference} apagada.")
    return redirect(reverse("panel:booking_detail", args=[int(back_pk) if back_pk.isdigit() else booking.pk])
                    + f"#svc-{booking.pk}")


@staff_required
@require_POST
def booking_finance(request, pk):
    """Driver amount and the confirmation that the rest of the commission came in."""
    booking = get_object_or_404(BookingRequest, pk=pk)
    action = request.POST.get("action", "save")
    back = request.POST.get("next", "")
    if not back.startswith("/gestao/"):  # only back into the panel
        back = reverse("panel:booking_detail", args=[pk]) + "#servicos"
    try:
        if "driver_amount" in request.POST:
            booking.driver_amount = _money_input(request.POST.get("driver_amount"))
        if action == "confirm" and "earned" in request.POST:
            # Closing: the team types the whole commission it got; the driver/guide kept the rest of the sale.
            earned = _money_input(request.POST.get("earned"))
            if booking.total_price is None:
                messages.error(request, f"{booking.reference}: preencha primeiro o valor de venda.")
                return redirect(back)
            if earned is None:
                messages.error(request, f"{booking.reference}: digite quanto você recebeu de comissão.")
                return redirect(back)
            if earned > booking.total_price:
                messages.error(request, f"{booking.reference}: a comissão não pode ser maior que a venda.")
                return redirect(back)
            booking.commission_expected = booking.commission  # what was agreed before closing
            booking.driver_amount = booking.total_price - earned
            booking.commission_received = earned - booking.deposit_paid
            booking.commission_received_at = timezone.now()
        elif action == "confirm":
            received = _money_input(request.POST.get("received"), allow_negative=True)
            if received is None and booking.commission is not None:
                received = booking.commission - booking.deposit_paid  # payment links are the driver's money
            if received is None:
                messages.error(request, "Preencha o valor total e o valor do motorista para calcular a comissão.")
                return redirect(back)
            booking.commission_received = received
            booking.commission_received_at = timezone.now()
    except ValueError:
        messages.error(request, "Valor inválido. Use, por exemplo, 180 ou 180,50.")
        return redirect(back)
    if action == "undo":
        booking.commission_received = None
        booking.commission_received_at = None
        booking.commission_expected = None
    if booking.driver_amount is not None and booking.total_price is not None \
            and booking.driver_amount > booking.total_price:
        messages.error(request, "O valor do motorista não pode ser maior que o valor total.")
        return redirect(back)
    booking.save(update_fields=["driver_amount", "commission_received", "commission_received_at",
                                "commission_expected", "updated_at"])
    if action == "confirm":
        brl = lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")  # noqa: E731
        short = booking.commission_shortfall
        if short:
            messages.warning(request, f"{booking.reference} fechado com {brl(short)} a menos que o combinado: "
                                      f"recebeu {brl(booking.commission)}, o combinado era "
                                      f"{brl(booking.commission_expected)}.")
        elif booking.commission is not None and booking.partner_amount is not None:
            messages.success(request, f"{booking.reference} fechado: sua comissão {brl(booking.commission)}, "
                                      f"{booking.staff_word} ficou com {brl(booking.partner_amount)}.")
        else:
            messages.success(request, f"{booking.reference} fechado: {brl(booking.commission_received)} entrou no caixa.")
    elif action == "undo":
        messages.success(request, f"Confirmação da comissão de {booking.reference} desfeita.")
    else:
        messages.success(request, "Valor do motorista salvo.")
    return redirect(back)


def _month(value):
    try:
        year, month = (int(x) for x in value.split("-"))
        return datetime.date(year, month, 1)
    except (ValueError, AttributeError):
        today = timezone.localdate()
        return today.replace(day=1)


MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
             "outubro", "novembro", "dezembro"]


@staff_required
def sales(request):
    """Month overview: what was sold, what came in, what is still to come, every trip of the month."""
    from decimal import Decimal

    first = _month(request.GET.get("mes", ""))
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    prev = (first - datetime.timedelta(days=1)).replace(day=1)
    S = BookingRequest.Status
    base = BookingRequest.objects.select_related("experience__category").filter(
        Q(preferred_date__gte=first, preferred_date__lt=nxt) | Q(return_date__gte=first, return_date__lt=nxt))
    sold = list(base.filter(status__in=trips.SOLD_STATUSES, preferred_date__gte=first, preferred_date__lt=nxt))
    zero = Decimal("0")
    total = sum((b.total_price or zero for b in sold), zero)
    deposits = sum((b.deposit_paid for b in sold), zero)
    received = sum((b.commission_received or zero for b in sold), zero)
    closed = [b for b in sold if b.commission_received_at]
    pending = [b for b in sold if not b.commission_received_at]
    commission = sum((b.commission or zero for b in closed), zero)  # what really came in, closed services only
    to_complete = sum((b.commission_to_complete or zero for b in pending if b.commission is not None), zero)
    open_requests = list(base.filter(status__in=(S.PENDING, S.CONTACTED), preferred_date__gte=first,
                                     preferred_date__lt=nxt))
    from bookings.models import Expense
    expenses = list(Expense.objects.filter(date__gte=first, date__lt=nxt))
    E = Expense.Category
    from django.db.models import Count, Sum
    from django.db.models.functions import TruncMonth
    other_months = [
        {"param": row["m"].strftime("%Y-%m"), "label": f"{MONTHS_PT[row['m'].month - 1]} de {row['m'].year}",
         "n": row["n"], "total": row["t"]}
        for row in Expense.objects.exclude(date__gte=first, date__lt=nxt).annotate(m=TruncMonth("date"))
        .values("m").annotate(n=Count("pk"), t=Sum("amount")).order_by("-m")[:6]]
    spent = {c: sum((e.amount for e in expenses if e.category == c), zero) for c in E.values}
    expenses_total = sum(spent.values(), zero)
    cash_in_total = deposits + received
    ads = [b for b in sold if b.source == BookingRequest.Source.GOOGLE_ADS]
    ads_cash = sum((b.cash_in for b in ads), zero)
    ads_spent = spent[E.GOOGLE_ADS]
    ads_info = {"spent": ads_spent, "bookings": len(ads), "cash": ads_cash,
                "per_client": (ads_spent / len(ads)).quantize(Decimal("0.01")) if ads else None,
                "result": ads_cash - ads_spent}
    by_source = {}
    for b in sold:
        row = by_source.setdefault(b.source, {"name": b.get_source_display(), "n": 0, "total": zero,
                                              "commission": zero})
        row["n"] += 1
        row["total"] += b.total_price or zero
        row["commission"] += b.commission or zero
    by_experience = {}
    for b in sold:
        row = by_experience.setdefault(b.trip_title_pt, {"title": b.trip_title_pt, "n": 0, "people": 0,
                                                         "total": zero, "commission": zero})
        row["n"] += 1
        row["people"] += b.people
        row["total"] += b.total_price or zero
        row["commission"] += b.commission or zero
    month_legs = [leg for leg in trips.legs(base.exclude(status__in=(S.CANCELLED, S.REJECTED)))
                  if first <= leg.date < nxt]
    return panel_render(request, "panel/sales.html", {
        "section": "sales", "month_name": f"{MONTHS_PT[first.month - 1]} de {first.year}",
        "other_expense_months": other_months,
        "expense_type": request.GET.get("tipo") if request.GET.get("tipo") in E.values else E.GOOGLE_ADS,
        "prev": prev.strftime("%Y-%m"), "next": nxt.strftime("%Y-%m"),
        "is_current": first == timezone.localdate().replace(day=1),
        "sold_count": len(sold), "total": total, "cash_in": cash_in_total, "deposits": deposits,
        "expenses": expenses, "expenses_total": expenses_total, "net": cash_in_total - expenses_total, "net_abs": abs(cash_in_total - expenses_total),
        "spent": [(label, spent[value]) for value, label in E.choices if spent[value]], "ads": ads_info,
        "expense_categories": E.choices, "month_param": first.strftime("%Y-%m"),
        "default_expense_date": min(timezone.localdate(), nxt - datetime.timedelta(days=1)).isoformat(),
        "short": [b for b in sold if b.commission_shortfall],
        "received": received, "commission": commission, "to_complete": to_complete,
        "missing_total": [b for b in sold if b.total_price is None],
        "pending": pending, "closed_count": len(closed),
        "sold": sorted(sold, key=lambda b: (b.preferred_date, b.pickup_time or datetime.time())),
        "this_url": request.get_full_path(),
        "by_source": sorted(by_source.values(), key=lambda r: -r["n"]),
        "open_requests": open_requests, "by_experience": sorted(by_experience.values(), key=lambda r: -r["total"]),
        "legs": month_legs, "cancelled": base.filter(status=S.CANCELLED, preferred_date__gte=first,
                                                    preferred_date__lt=nxt).count()})


# --------------------------------------------------------------------------
# Contact messages
# --------------------------------------------------------------------------
@staff_required
def message_list(request):
    show = request.GET.get("show", "open")
    qs = ContactMessage.objects.order_by("-created_at")
    if show == "open":
        qs = qs.filter(handled=False)
    return panel_render(request, "panel/message_list.html", {
        "section": "messages", "items": qs[:200], "show": show})


@staff_required
@require_POST
def message_toggle(request, pk):
    item = get_object_or_404(ContactMessage, pk=pk)
    item.handled = not item.handled
    item.save(update_fields=["handled", "updated_at"])
    messages.success(request, "Mensagem marcada como respondida." if item.handled else "Mensagem reaberta.")
    return back(request, "panel:messages")


# --------------------------------------------------------------------------
# Testimonials
# --------------------------------------------------------------------------
@staff_required
def testimonial_list(request):
    items = Testimonial.objects.select_related("experience", "booking").order_by(
        "active", "-from_customer", "-created_at")
    return panel_render(request, "panel/testimonial_list.html", {
        "section": "testimonials", "items": items,
        "pending": Testimonial.objects.awaiting_approval().count(),
        "google_place_id": SiteSettings.load().google_place_id})


@staff_required
@require_POST
def testimonial_toggle(request, pk):
    item = get_object_or_404(Testimonial, pk=pk)
    item.active = not item.active
    if item.active and not item.confirmed_real:
        item.active = False
        text = "Marque “confirmo que é uma avaliação real” antes de publicar."
    else:
        item.save(update_fields=["active", "updated_at"])
        text = f"Avaliação de {item.author_name} {'publicada' if item.active else 'retirada do site'}."
    if wants_json(request):
        return JsonResponse({"ok": True, "value": item.active, "message": text})
    messages.success(request, text)
    return back(request, "panel:testimonials")


@staff_required
def testimonial_edit(request, pk=None):
    item = get_object_or_404(Testimonial, pk=pk) if pk else None
    form = TestimonialForm(request.POST or None, instance=item)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Depoimento salvo.")
            return redirect("panel:testimonials")
        messages.error(request, "Confira os campos destacados em vermelho.")
    return panel_render(request, "panel/simple_form.html", {
        "section": "testimonials", "form": form, "title": "Editar depoimento" if item else "Novo depoimento",
        "back_url": reverse("panel:testimonials"),
        "intro": "Cadastre apenas avaliações reais. O depoimento só aparece no site se estiver marcado como "
                 "real e publicado, e somente no idioma em que foi escrito."})


@staff_required
def testimonial_delete(request, pk):
    item = get_object_or_404(Testimonial, pk=pk)
    if request.method == "POST":
        item.delete()
        messages.success(request, "Depoimento excluído.")
        return redirect("panel:testimonials")
    return panel_render(request, "panel/confirm_delete.html", {
        "section": "testimonials", "object": item, "kind": "depoimento",
        "cancel_url": reverse("panel:testimonials")})


# --------------------------------------------------------------------------
# Site settings
# --------------------------------------------------------------------------
@staff_required
def site_settings(request):
    site = SiteSettings.load()
    site = SiteSettings.objects.get(pk=site.pk)  # fresh copy, not the cached one
    form = SiteSettingsForm(request.POST or None, request.FILES or None, instance=site)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Configurações salvas. O site já foi atualizado.")
            return redirect("panel:settings")
        messages.error(request, "Confira os campos destacados em vermelho.")
    return panel_render(request, "panel/settings.html", {"section": "settings", "form": form})


@staff_required
@require_POST
def expense_add(request):
    """A month's cost (Google Ads, Mercado Pago fees, others) for the net profit in Sales."""
    from bookings.models import Expense
    category = request.POST.get("category", "")
    tipo = f"&tipo={category}" if category in Expense.Category.values else ""
    back = reverse("panel:sales") + f"?mes={request.POST.get('mes', '')}{tipo}#despesas"
    try:
        amount = _money_input(request.POST.get("amount"))
        date = datetime.date.fromisoformat(request.POST.get("date", ""))
    except ValueError:
        messages.error(request, "Despesa não salva: confira a data e o valor (ex.: 210, 1.500 ou 210,50).")
        return redirect(back)
    if not amount or category not in Expense.Category.values:
        messages.error(request, "Despesa não salva: escolha o tipo e digite um valor maior que zero.")
        return redirect(back)
    expense = Expense.objects.create(date=date, category=category, amount=amount,
                                     description=request.POST.get("description", "").strip()[:120])
    brl = f"R$ {amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    messages.success(request, f"Despesa lançada: {expense.get_category_display()} {brl} em {date:%d/%m/%Y}.")
    # Show the month of the expense (an expense dated last month lives in last month's page).
    return redirect(reverse("panel:sales") + f"?mes={date:%Y-%m}{tipo}#despesas")


@staff_required
@require_POST
def expense_delete(request, pk):
    from bookings.models import Expense
    expense = get_object_or_404(Expense, pk=pk)
    month = expense.date.strftime("%Y-%m")
    expense.delete()
    messages.success(request, "Despesa apagada.")
    return redirect(reverse("panel:sales") + f"?mes={month}#despesas")


@staff_required
@require_POST
def receipt_email(request, pk):
    """E-mail the deposit receipt link to the customer."""
    from bookings import receipt as receipts
    booking = get_object_or_404(BookingRequest, pk=pk)
    error = receipts.send_email(booking, request)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, f"Recibo de {booking.reference} enviado para {booking.email}.")
    return redirect(reverse("panel:booking_detail", args=[request.POST.get("back") or pk]) + f"#svc-{pk}")


@staff_required
def booking_email(request, pk):
    """Write an e-mail to the customer (blank or from a ready-made text) and send it from the site."""
    from bookings import emails
    from bookings.notifications import email_configured
    booking = get_object_or_404(BookingRequest.objects.select_related("experience__category")
                                .prefetch_related("payment_links"), pk=pk)
    templates = emails.templates_for(booking, request)
    chosen = next((t for t in templates if t["key"] == request.GET.get("modelo")), templates[0])
    data = {"to": booking.email, "subject": chosen["subject"], "body": chosen["body"]}
    if request.method == "POST":
        data = {k: request.POST.get(k, "") for k in ("to", "subject", "body")}
        sent, error = emails.send(booking, data["to"], data["subject"], data["body"], request.user)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, f"E-mail enviado para {sent.to}.")
            return redirect(reverse("panel:booking_email", args=[pk]) + "#historico")
    return panel_render(request, "panel/booking_email.html", {
        "section": "bookings", "booking": booking, "templates": templates, "chosen": chosen["key"], "data": data,
        "history": booking.emails.all()[:30], "email_ready": email_configured()})


@staff_required
@require_POST
def payment_link_add(request, pk):
    """A payment link of any amount for this booking (the balance, an extra...), sent to the customer."""
    from bookings import mercadopago
    from bookings.models import PaymentLink
    booking = get_object_or_404(BookingRequest, pk=pk)
    back = reverse("panel:booking_detail", args=[request.POST.get("back") or pk]) + f"#svc-{pk}"
    if not mercadopago.configured():
        messages.error(request, "O pagamento online não está configurado (MERCADOPAGO_ACCESS_TOKEN no Railway).")
        return redirect(back)
    try:
        amount = _money_input(request.POST.get("amount"))
    except ValueError:
        amount = None
    if amount is None or amount < 1:
        messages.error(request, "Digite o valor do link de pagamento (a partir de R$ 1). Ex.: 150 ou 150,50.")
        return redirect(back)
    description = " ".join((request.POST.get("description") or "").split())[:120]
    PaymentLink.objects.create(booking=booking, amount=amount, description=description)
    brl = f"R$ {amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    messages.success(request, f"Link de pagamento de {brl} criado para {booking.reference}. "
                              "Envie pelo WhatsApp ou copie o link.")
    return redirect(back)


@staff_required
@require_POST
def payment_link_cancel(request, pk):
    """Cancels an unpaid payment link (the customer sees that it was cancelled)."""
    from bookings.models import PaymentLink
    link = get_object_or_404(PaymentLink.objects.select_related("booking"), pk=pk)
    back = reverse("panel:booking_detail", args=[request.POST.get("back") or link.booking_id]) \
        + f"#svc-{link.booking_id}"
    if link.is_paid:
        messages.error(request, "Este link já foi pago e não pode ser cancelado. Se precisar, devolva pelo Mercado Pago.")
    else:
        link.status = PaymentLink.Status.CANCELLED
        link.save(update_fields=["status"])
        messages.success(request, f"Link de pagamento de {link.booking.reference} cancelado.")
    return redirect(back)


@staff_required
def booking_links(request):
    """Links for bookings agreed on WhatsApp: the customer fills in their details and pays the deposit."""
    from bookings import booking_link as links
    from bookings.models import BookingLink
    from .forms import BookingLinkForm
    form = BookingLinkForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        link = form.save()
        messages.success(request, "Link criado. Envie pelo WhatsApp ou copie.")
        return redirect(reverse("panel:booking_links") + f"?novo={link.pk}#link-{link.pk}")
    recent = list(BookingLink.objects.select_related("experience__category", "booking")[:30])
    for link in recent:
        link.url = links.url(link, request)
        link.whatsapp = links.whatsapp_url(link, request)
        link.message_text = links.message(link, request)
    new_pk = request.GET.get("novo", "")
    return panel_render(request, "panel/booking_links.html", {
        "section": "bookings", "form": form, "links": recent,
        "new": next((l for l in recent if str(l.pk) == new_pk), None)})


@staff_required
@require_POST
def booking_link_delete(request, pk):
    from bookings.models import BookingLink
    link = get_object_or_404(BookingLink, pk=pk)
    if link.is_used:
        messages.error(request, "Este link já virou reserva: cancele a reserva, se for o caso.")
    else:
        link.delete()
        messages.success(request, "Link apagado: ele não abre mais.")
    return redirect("panel:booking_links")



@staff_required
def statement(request):
    """Statement of everything that came in and went out in a period, on screen and as a PDF."""
    from . import statement as st
    today = timezone.localdate()
    first = today.replace(day=1)
    last_month_end = first - datetime.timedelta(days=1)
    shortcuts = [("Este mês", first, today), ("Mês passado", last_month_end.replace(day=1), last_month_end),
                 ("Este ano", today.replace(month=1, day=1), today), ("Tudo", datetime.date(2024, 1, 1), today)]

    def parse(name, default):
        try:
            return datetime.date.fromisoformat(request.GET.get(name, ""))
        except ValueError:
            return default
    start, end = parse("de", first), parse("ate", today)
    if end < start:
        start, end = end, start
    items = st.entries(start, end)
    if request.GET.get("formato") == "pdf":
        response = HttpResponse(st.pdf(items, start, end), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="extrato-travelpipa-{start:%Y-%m-%d}-a-{end:%Y-%m-%d}.pdf"'
        response["Cache-Control"] = "private, no-store"
        return response
    return panel_render(request, "panel/statement.html", {
        "section": "statement", "items": items, "totals": st.totals(items), "start": start, "end": end,
        "shortcuts": [{"label": label, "de": a.isoformat(), "ate": b.isoformat(),
                       "active": (a, b) == (start, end)} for label, a, b in shortcuts]})


@staff_required
def season_list(request):
    """Price seasons: a different price table (transfers) or price (tours) for a period."""
    from tours.models import PriceSeason
    today = timezone.localdate()
    seasons = list(PriceSeason.objects.select_related("experience__category").order_by("-end_date", "start_date"))
    for s in seasons:
        s.state = "encerrada" if s.end_date < today else ("valendo agora" if s.start_date <= today else "programada")
        s.rows, s.group = [], None
        if s.experience.is_transfer and s.has_grid:
            # The full table on the season's dates (season lines + normal ones it keeps), next to the normal price.
            s.experience.__dict__.pop("_seasons_cache", None)
            s.rows = s.experience.price_rows_on(s.start_date) if s.active else []
            s.group = s.experience.group_from_on(s.start_date) if s.active else None
            normal = s.experience.price_rows
            for row in s.rows:
                row["base"] = next((n for n in normal if n["cars"] == row["cars"] and n["from"] <= row["to"]
                                    and row["to"] <= n["to"]), None)
    return panel_render(request, "panel/season_list.html", {"section": "seasons", "seasons": seasons})


@staff_required
def season_edit(request, pk=None):
    from tours.models import PriceSeason
    season = get_object_or_404(PriceSeason, pk=pk) if pk else None
    initial = {}
    if season is None and request.GET.get("passeio", "").isdigit():
        initial["experience"] = int(request.GET["passeio"])
    form = PriceSeasonForm(request.POST or None, instance=season, initial=initial)
    if request.method == "POST":
        if form.is_valid():
            saved = form.save()
            messages.success(request, f"Preço de temporada “{saved.name}” salvo.")
            return redirect("panel:seasons")
        messages.error(request, "Confira os campos destacados em vermelho.")
    from tours.models import Experience
    from tours.transfer_pricing import quote
    # Normal prices of each transfer, shown faded in every empty box of the grid.
    normal = {}
    for exp in Experience.objects.filter(category__is_transfer=True).select_related("category"):
        row = {}
        for n in range(1, form.grid_size() + 1):
            one, rt = quote(exp, n, False), quote(exp, n, True)
            if one is not None and not one.is_group:
                row[n] = {"ow": f"{one.per_leg:.0f}", "rt": f"{rt.per_leg:.0f}", "cars": len(one.cars)}
        normal[str(exp.pk)] = row
    return panel_render(request, "panel/season_form.html", {
        "section": "seasons", "form": form, "title": "Editar preço de temporada" if season else "Novo preço de temporada",
        "back_url": reverse("panel:seasons"), "normal": normal,
        "transfer_ids": [pk for pk in normal]})


@staff_required
@require_POST
def season_delete(request, pk):
    from tours.models import PriceSeason
    season = get_object_or_404(PriceSeason, pk=pk)
    name = season.name
    season.delete()
    messages.success(request, f"Preço de temporada “{name}” apagado. Vale o preço normal nessas datas.")
    return redirect("panel:seasons")

from urllib.parse import quote

from django.conf import settings
from django.utils.translation import get_language, gettext as _

from .i18n import current_suffix
from .models import SiteSettings
from .seo import absolute_url, language_alternates

LANGUAGE_SHORT = {"en": "EN", "pt-br": "PT", "es": "ES"}


def whatsapp_link(site, message=""):
    if not site.whatsapp_digits:
        return ""
    url = f"https://wa.me/{site.whatsapp_digits}"
    if message:
        url += "?text=" + quote(message)
    return url


def site_context(request):
    # The admin does not need any of this.
    if request.path.startswith("/" + settings.ADMIN_URL):
        return {}
    site = SiteSettings.load()
    lang = get_language() or settings.LANGUAGE_CODE
    alternates = language_alternates(request)
    languages = [
        {
            "code": code,
            "name": name,
            "short": LANGUAGE_SHORT.get(code, code.upper()),
            "path": path,
            "url": absolute_url(request, path),
            "current": code == lang,
        }
        for (code, name), (_code, path) in zip(settings.LANGUAGES, alternates)
    ]
    default_path = next(p for c, p in alternates if c == settings.LANGUAGE_CODE)
    # Never on the team panel: staff clicking WhatsApp there must not count as leads.
    on_panel = request.path.startswith("/" + settings.PANEL_URL)
    google_ads_id = settings.GOOGLE_ADS_ID if settings.GOOGLE_ADS_ENABLED and not on_panel else ""
    google_ads_whatsapp = (
        f"{google_ads_id}/{settings.GOOGLE_ADS_WHATSAPP_LABEL}"
        if google_ads_id and settings.GOOGLE_ADS_WHATSAPP_LABEL else ""
    )
    return {
        "google_ads_id": google_ads_id,
        "google_ads_whatsapp_send_to": google_ads_whatsapp,
        "google_ads_deposit_send_to": (f"{google_ads_id}/{settings.GOOGLE_ADS_DEPOSIT_LABEL}"
                                       if google_ads_id and settings.GOOGLE_ADS_DEPOSIT_LABEL else ""),
        "site": site,
        "lang_suffix": current_suffix(lang),
        "site_languages": languages,
        "canonical_url": absolute_url(request, request.path),
        "x_default_url": absolute_url(request, default_path),
        "whatsapp_general_url": whatsapp_link(site, _("Hello! I'd like some information about TravelPipa experiences.")),
        "is_staging": settings.STAGING,
        "card_payments": bool(settings.STRIPE_SECRET_KEY.startswith(("sk_", "rk_"))),
        "og_locale": {"en": "en_US", "pt-br": "pt_BR", "es": "es_ES"}.get(lang, "en_US"),
    }

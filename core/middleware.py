from django.conf import settings
from django.http import HttpResponsePermanentRedirect
from django.utils import translation


class AdminLanguageMiddleware:
    """Always show the admin and the management panel in Portuguese for the local team."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.prefixes = ("/" + settings.ADMIN_URL, "/" + settings.PANEL_URL)

    def __call__(self, request):
        if request.path.startswith(self.prefixes):
            translation.activate(settings.ADMIN_LANGUAGE)
            request.LANGUAGE_CODE = settings.ADMIN_LANGUAGE
        return self.get_response(request)


class CanonicalHostMiddleware:
    """
    301-redirect every request on another host (www., *.up.railway.app) to the
    canonical domain from SITE_URL, so Google indexes a single address.
    The health check stays reachable on any host.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.host = getattr(settings, "CANONICAL_HOST", "")

    def __call__(self, request):
        if self.host and not settings.DEBUG and request.path != "/healthz/":
            if request.get_host().lower() != self.host:
                return HttpResponsePermanentRedirect(f"https://{self.host}{request.get_full_path()}")
        return self.get_response(request)


# Everything (CSS, JS, fonts, images, video) is served by the site itself, so the
# browser can be told to refuse anything injected from elsewhere.
_CSP_DIRECTIVES = [
    ("default-src", ["'self'"]),
    ("script-src", ["'self'"]),
    ("style-src", ["'self'", "'unsafe-inline'"]),
    ("img-src", ["'self'", "data:", "blob:", "https://lh3.googleusercontent.com"]),  # Google reviewers' photos
    ("media-src", ["'self'", "blob:"]),
    ("font-src", ["'self'"]),
    ("connect-src", ["'self'"]),
    ("frame-src", ["'self'"]),
    ("object-src", ["'none'"]),
    ("base-uri", ["'self'"]),
    # The card button posts to the site, which redirects to Stripe's hosted checkout; browsers apply
    # form-action to that redirect too, so Stripe's checkout host must be allowed here.
    ("form-action", ["'self'", "https://checkout.stripe.com"]),
    ("frame-ancestors", ["'none'"]),
]

# The only outside code the public site may run: the Google tag used by Google Ads
# (settings.GOOGLE_ADS_ENABLED). These are the hosts Google documents for it.
GOOGLE_ADS_CSP = {
    "script-src": ["https://www.googletagmanager.com", "https://www.googleadservices.com",
                   "https://googleads.g.doubleclick.net"],
    "img-src": ["https://www.googletagmanager.com", "https://googleads.g.doubleclick.net",
                "https://www.google.com", "https://www.google.com.br"],
    "connect-src": ["https://www.googletagmanager.com", "https://www.google.com",
                    "https://googleads.g.doubleclick.net", "https://www.googleadservices.com"],
    "frame-src": ["https://td.doubleclick.net", "https://www.googletagmanager.com"],
}


def build_csp(extra=None):
    extra = extra or {}
    return "; ".join(f"{name} {' '.join(values + extra.get(name, []))}" for name, values in _CSP_DIRECTIVES)


CONTENT_SECURITY_POLICY = build_csp()
CONTENT_SECURITY_POLICY_WITH_GOOGLE_ADS = build_csp(GOOGLE_ADS_CSP)
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"


class SecurityHeadersMiddleware:
    """Content-Security-Policy and Permissions-Policy on every HTML response."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.admin_prefix = "/" + settings.ADMIN_URL
        self.panel_prefix = "/" + settings.PANEL_URL

    def policy_for(self, request):
        # The Google tag only runs on the public site, never on the team panel.
        if settings.GOOGLE_ADS_ENABLED and not request.path.startswith(self.panel_prefix):
            return CONTENT_SECURITY_POLICY_WITH_GOOGLE_ADS
        return CONTENT_SECURITY_POLICY

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        if settings.STAGING:
            response["X-Robots-Tag"] = "noindex, nofollow"
        content_type = response.get("Content-Type", "")
        # Django's technical admin ships a few inline scripts, so it keeps the default policy.
        if content_type.startswith("text/html") and not request.path.startswith(self.admin_prefix):
            response.setdefault("Content-Security-Policy", self.policy_for(request))
        return response


class AdSourceMiddleware:
    """Remember (for 30 days) that a visitor arrived from a Google Ads click, so their booking says so.

    Only visits carrying the ad's click id (gclid) or a cpc UTM touch the session; everyone else gets no cookie.
    """
    SESSION_KEY = "ad_source"
    MAX_DAYS = 30

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        params = request.GET
        from_ads = "gclid" in params or "gbraid" in params or "wbraid" in params or (
            params.get("utm_medium", "").lower() in ("cpc", "ppc", "paid")
            and "google" in params.get("utm_source", "").lower())
        if from_ads and request.method == "GET":
            from django.utils import timezone
            request.session[self.SESSION_KEY] = {"source": "google_ads", "at": timezone.now().date().isoformat()}
        return self.get_response(request)

    @classmethod
    def source_for(cls, request):
        import datetime
        from django.utils import timezone
        data = request.session.get(cls.SESSION_KEY) if hasattr(request, "session") else None
        if not isinstance(data, dict):
            return None
        try:
            seen = datetime.date.fromisoformat(data.get("at", ""))
        except ValueError:
            return None
        if (timezone.now().date() - seen).days > cls.MAX_DAYS:
            return None
        return data.get("source")

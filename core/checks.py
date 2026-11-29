"""
Production safety checks. They run on every `manage.py migrate`/`runserver` (and so on each Railway
deploy) and print warnings in the deploy log; they never stop the site.
"""
from django.conf import settings
from django.core.checks import Warning, register

WEAK_KEYS = ("change-me", "dev-only-insecure-key", "django-insecure", "secret", "password")


@register()
def production_settings(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    issues = []
    key = settings.SECRET_KEY or ""
    if len(key) < 50 or len(set(key)) < 5 or any(key.lower().startswith(w) for w in WEAK_KEYS):
        issues.append(Warning(
            "SECRET_KEY parece fraca (curta ou valor de exemplo).",
            hint="Gere uma nova com: python -c \"import secrets; print(secrets.token_urlsafe(64))\" "
                 "e coloque na variável SECRET_KEY do Railway. Todos os logins do painel serão encerrados.",
            id="travelpipa.W001"))
    if settings.MERCADOPAGO_ACCESS_TOKEN and not settings.MERCADOPAGO_WEBHOOK_SECRET:
        issues.append(Warning(
            "Mercado Pago ativo sem MERCADOPAGO_WEBHOOK_SECRET: avisos de pagamento não são assinados.",
            hint="Copie a assinatura secreta em Suas integrações → Webhooks no Mercado Pago e coloque em "
                 "MERCADOPAGO_WEBHOOK_SECRET no Railway. Os pagamentos continuam sendo reconferidos no Mercado Pago.",
            id="travelpipa.W002"))
    return issues

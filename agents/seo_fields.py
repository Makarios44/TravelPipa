"""Experience fields the SEO agent may change (and their limits). Titles, slugs and prices stay manual."""

LIMITS = {}
LABELS = {}
for _lang, _name in (("pt", "PT"), ("en", "EN"), ("es", "ES")):
    LIMITS[f"meta_title_{_lang}"] = 70
    LIMITS[f"meta_description_{_lang}"] = 170
    LIMITS[f"summary_{_lang}"] = 220
    LABELS[f"meta_title_{_lang}"] = f"Meta title ({_name})"
    LABELS[f"meta_description_{_lang}"] = f"Meta description ({_name})"
    LABELS[f"summary_{_lang}"] = f"Resumo curto ({_name})"

ALLOWED = tuple(LIMITS)


def clean_fields(fields):
    """Keep only allowed, non-empty fields within their limits. Returns (clean, problems)."""
    clean, problems = {}, []
    for name, value in (fields or {}).items():
        if name not in LIMITS:
            problems.append(f"campo não permitido: {name}")
            continue
        value = " ".join(str(value or "").split())
        if not value:
            continue
        if len(value) > LIMITS[name]:
            problems.append(f"{LABELS[name]} passou de {LIMITS[name]} caracteres")
            continue
        clean[name] = value
    return clean, problems

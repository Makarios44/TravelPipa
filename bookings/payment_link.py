"""Payment links: the team types an amount on a booking and sends the link; the customer pays it by Pix
on Mercado Pago or by card on Stripe (the site confirms with the provider itself before marking it as paid)."""
from urllib.parse import quote

from django.urls import reverse

from .voucher import _absolute, _brl, _title

TEXTS = {
    "pt-br": {
        "title": "Pagamento", "booking": "Reserva", "service": "Serviço", "date": "Data", "for": "Referente a",
        "amount": "Valor a pagar", "pay": "Pagar {amount} com Pix",
        "secure": "Você paga por Pix na página segura do Mercado Pago. Assim que o pagamento for aprovado, esta página mostra que está pago.",
        "paid_title": "Pagamento recebido. Obrigado!", "paid_body": "Recebemos {amount} referente à reserva {ref}.",
        "processing": "O Mercado Pago está analisando o pagamento. Assim que for aprovado, esta página mostra que está pago.",
        "retry": "O pagamento não foi aprovado. Você pode tentar de novo com Pix.",
        "cancelled": "Este link de pagamento foi cancelado. Fale com a gente se tiver alguma dúvida.",
        "error": "Não conseguimos abrir a página de pagamento agora. Tente de novo em alguns minutos ou fale com a gente no WhatsApp.",
        "offline": "O pagamento online está indisponível no momento. Fale com a gente no WhatsApp.",
        "help": "Dúvidas? Fale com a gente no WhatsApp",
        "hello": "Olá{name}!", "msg": "Segue o link para pagar {amount}{what} da sua reserva {ref} ({title}):",
        "pay_card": "Pagar {amount} com cartão", "secure_card": "Você paga com cartão (brasileiro ou estrangeiro) na página segura do Stripe. A gente nunca vê os dados do cartão.", "secure_both": "Pix na página segura do Mercado Pago ou cartão (brasileiro ou estrangeiro) na página segura do Stripe. A gente nunca vê os dados do cartão.", "msg_both": "Você pode pagar por Pix ou cartão, em página segura.", 
        "msg_pix": "O pagamento é por Pix, na página segura do Mercado Pago.", "bye": "Obrigado! Equipe TravelPipa",
        "help_msg": "Olá! Tenho uma dúvida sobre o pagamento da reserva {ref}.",
    },
    "en": {
        "title": "Payment", "booking": "Booking", "service": "Service", "date": "Date", "for": "For",
        "amount": "Amount to pay", "pay": "Pay {amount} with Pix",
        "secure": "You pay by Pix on Mercado Pago's secure page. As soon as the payment is approved, this page shows it as paid.",
        "paid_title": "Payment received. Thank you!", "paid_body": "We received {amount} for booking {ref}.",
        "processing": "Mercado Pago is processing your payment. As soon as it is approved, this page shows it as paid.",
        "retry": "The payment was not approved. You can try again with Pix.",
        "cancelled": "This payment link was cancelled. Please contact us if you have any questions.",
        "error": "We could not open the payment page right now. Please try again in a few minutes or talk to us on WhatsApp.",
        "offline": "Online payment is unavailable right now. Please talk to us on WhatsApp.",
        "help": "Questions? Talk to us on WhatsApp",
        "hello": "Hi{name}!", "msg": "Here is the link to pay {amount}{what} for your booking {ref} ({title}):",
        "pay_card": "Pay {amount} by card", "secure_card": "You pay by card (Brazilian or foreign) on Stripe's secure page. We never see your card details.", "secure_both": "Pix on Mercado Pago's secure page, or card (Brazilian or foreign) on Stripe's secure page. We never see your card details.", "msg_both": "You can pay by Pix or card, on a secure page.", 
        "msg_pix": "Payment is by Pix, on Mercado Pago's secure page.", "bye": "Thank you! TravelPipa team",
        "help_msg": "Hello! I have a question about the payment of booking {ref}.",
    },
    "es": {
        "title": "Pago", "booking": "Reserva", "service": "Servicio", "date": "Fecha", "for": "Concepto",
        "amount": "Importe a pagar", "pay": "Pagar {amount} con Pix",
        "secure": "Pagas por Pix en la página segura de Mercado Pago. Cuando el pago sea aprobado, esta página lo mostrará como pagado.",
        "paid_title": "Pago recibido. ¡Gracias!", "paid_body": "Recibimos {amount} de la reserva {ref}.",
        "processing": "Mercado Pago está procesando tu pago. Cuando sea aprobado, esta página lo mostrará como pagado.",
        "retry": "El pago no fue aprobado. Puedes intentarlo de nuevo con Pix.",
        "cancelled": "Este enlace de pago fue cancelado. Escríbenos si tienes alguna duda.",
        "error": "No pudimos abrir la página de pago ahora. Inténtalo de nuevo en unos minutos o escríbenos por WhatsApp.",
        "offline": "El pago en línea no está disponible ahora. Escríbenos por WhatsApp.",
        "help": "¿Dudas? Escríbenos por WhatsApp",
        "hello": "¡Hola{name}!", "msg": "Aquí está el enlace para pagar {amount}{what} de tu reserva {ref} ({title}):",
        "pay_card": "Pagar {amount} con tarjeta", "secure_card": "Pagas con tarjeta (brasileña o extranjera) en la página segura de Stripe. Nunca vemos los datos de tu tarjeta.", "secure_both": "Pix en la página segura de Mercado Pago, o tarjeta (brasileña o extranjera) en la página segura de Stripe. Nunca vemos los datos de tu tarjeta.", "msg_both": "Puedes pagar por Pix o con tarjeta, en una página segura.", 
        "msg_pix": "El pago es por Pix, en la página segura de Mercado Pago.", "bye": "¡Gracias! Equipo TravelPipa",
        "help_msg": "¡Hola! Tengo una duda sobre el pago de la reserva {ref}.",
    },
}


def _card_on():
    from . import stripe_pay
    return stripe_pay.configured()


def lang_of(link):
    lang = link.booking.service_language
    return lang if lang in TEXTS else "en"


def texts(link):
    return TEXTS[lang_of(link)]


def url(link, request=None):
    return _absolute(reverse("payment", args=[link.token]), request)


def message(link, request=None):
    t, lang, booking = texts(link), lang_of(link), link.booking
    first = booking.full_name.split()[0] if booking.full_name.strip() else ""
    what = f" ({link.description})" if link.description else ""
    return "\n".join([
        t["hello"].format(name=f" {first}" if first else ""), "",
        t["msg"].format(amount=_brl(link.amount, lang), what=what, ref=booking.reference,
                        title=_title(booking, lang)),
        url(link, request), "", t["msg_both"] if _card_on() else t["msg_pix"], "", t["bye"],
    ])


def whatsapp_url(link, request=None):
    text = quote(message(link, request))
    digits = link.booking.phone_digits
    return f"https://wa.me/{digits}?text={text}" if digits else f"https://wa.me/?text={text}"


def context(link):
    t, lang, booking = texts(link), lang_of(link), link.booking
    fmt = "%d/%m/%Y" if lang != "en" else "%b %d, %Y"
    amount = _brl(link.amount, lang)
    return {
        "t": t, "lang": lang, "link": link, "booking": booking, "title": _title(booking, lang),
        "date": booking.preferred_date.strftime(fmt) if booking.preferred_date else "",
        "amount": amount, "pay_label": t["pay"].format(amount=amount), "card_label": t["pay_card"].format(amount=amount),
        "paid_body": t["paid_body"].format(amount=_brl(link.paid_amount or link.amount, lang), ref=booking.reference),
    }

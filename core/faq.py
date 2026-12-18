"""
Frequently asked questions: the worries customers (and the AI assistants they use)
raise before booking. One source for the page and its FAQPage schema.
"""
from django.utils.translation import gettext_lazy as _

Q_PAY_ON_BOOKING = _("Do I pay anything when I book?")
Q_HOW_TO_PAY = _("How do I pay the deposit, and is it safe?")

FAQ_GROUPS = [
    (_("Trust and safety"), [
        (_("Is TravelPipa a real local agency?"),
         _("Yes. We are a small agency based in Praia da Pipa, Rio Grande do Norte. A real person from our team "
           "answers you by WhatsApp or e-mail, in English, Portuguese or Spanish, before you book and during "
           "your trip. You can read what other travellers say on our reviews page.")),
        (_("Does TravelPipa run the transfers and tours itself?"),
         _("We are a local agency that organizes and books your trip. The transport and the tours are carried "
           "out by our partner drivers and guides: drivers registered with DER/RN for tourist transport, and "
           "guides registered in Cadastur. We choose partners who have worked in the region for years, send you "
           "their details before the trip, and stay responsible for your booking and your deposit, including "
           "the refund rules below.")),
        (_("Who will drive me, and is the car registered?"),
         _("We work with a network of accredited partner drivers registered with DER/RN, the transport "
           "authority of Rio Grande do Norte, for tourist transport. Up to 12 hours before your trip we send "
           "you the driver's name, the car's model and plate, and a photo of the driver and of the car, so you "
           "know exactly who is picking you up.")),
        (_("Are the tour guides licensed?"),
         _("Yes. Our guides are registered in Cadastur, the official register of Brazil's Ministry of "
           "Tourism.")),
        (_("Can I talk to the driver before the trip?"),
         _("Yes. When we send you the driver's details we can also share the driver's WhatsApp, and our team "
           "stays available to help you during the whole trip.")),
    ]),
    (_("Booking and payment"), [
        (Q_PAY_ON_BOOKING,
         _("You pay only the deposit, by Pix, when you complete the booking; the rest is paid on the day. "
           "When the site shows the price for the date you choose, that is the price you pay.")),
        (Q_HOW_TO_PAY,
         _("The deposit is paid by Pix on a secure Mercado Pago page, which opens as soon as you complete the booking. When "
           "the payment goes through, your booking is marked as paid automatically. Visiting from abroad, or don't have "
           "Pix? Write to us and we agree another way to pay the deposit.")),
        (_("How do I pay the rest?"),
         _("The rest is paid on the day, directly to the driver or guide, by Pix or in cash.")),
        (_("How do I know my booking is confirmed?"),
         _("You get a booking code as soon as you book. Our team then contacts you by WhatsApp or e-mail to "
           "confirm the details, and for transfers you receive the driver and car details up to 12 hours "
           "before the trip.")),
    ]),
    (_("Cancellations and changes"), [
        (_("What if I need to cancel?"),
         _("If you cancel at least 48 hours before the trip, we refund your deposit in full. Cancellations made "
           "less than 48 hours before are not refunded, because by then the driver or guide is already booked "
           "for you. If you just need another date, talk to us: we do our best to move your booking.")),
        (_("What if it rains heavily?"),
         _("In Pipa the sea is calm all year, so trips only change in case of heavy rain. If heavy rain makes us "
           "cancel or reschedule, you choose another date or receive your deposit back in full.")),
    ]),
    (_("Airport transfers"), [
        (_("What if my flight is delayed?"),
         _("We follow your flight, and the driver adjusts the pick-up time to your real arrival. A delayed "
           "flight costs you nothing extra.")),
        (_("Where do I meet the driver at Natal airport?"),
         _("Together with the driver's details we agree the meeting point at arrivals with you, so you know "
           "where to go as soon as you land.")),
        (_("We are 6 or more people. What do you recommend?"),
         _("From 6 to 10 people we recommend two cars, which costs less than renting a van; the price is on the "
           "transfer table. From 11 people, send us your group size and we prepare a quote.")),
    ]),
]


# With card payments on (Stripe keys set), these answers replace the Pix-only ones.
CARD_ANSWERS = [
    (Q_PAY_ON_BOOKING,
        _("You pay only the deposit, by Pix or card, when you complete the booking; the rest is paid on the day. "
          "When the site shows the price for the date you choose, that is the price you pay.")),
    (Q_HOW_TO_PAY,
        _("As soon as you complete the booking, you choose: Pix on a secure Mercado Pago page, or card (Brazilian "
          "or foreign) on a secure Stripe page. We never see your card details. When the payment goes through, "
          "your booking is marked as paid automatically.")),
]


def faq_groups():
    from django.conf import settings
    if not settings.STRIPE_SECRET_KEY.startswith(("sk_", "rk_")):
        return FAQ_GROUPS
    def answer(question, default):
        return next((card for q, card in CARD_ANSWERS if q is question), default)
    return [(group, [(q, answer(q, a)) for q, a in items]) for group, items in FAQ_GROUPS]


def faq_items():
    return [item for _group, items in faq_groups() for item in items]


def faq_schema():
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": str(q), "acceptedAnswer": {"@type": "Answer", "text": str(a)}}
            for q, a in faq_items()
        ],
    }

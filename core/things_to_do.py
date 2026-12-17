"""Content of the "Things to do in Pipa" page and the "Combine with" suggestions.

Tours are referenced by slug: if one is unpublished or missing, it is simply left out.
No prices here: the cards show each tour's price for today.
"""
from django.utils.translation import gettext_lazy as _

SPEEDBOAT = "pipa-dolphin-bay-speedboat-tour"
JEEP = "southern-coast-4x4-jeep-tour"
LAGOON = "guarairas-lagoon-gastronomic-boat-tour"
QUAD_1 = "quad-bike-tour-route-1"
QUAD_2 = "quad-bike-tour-route-2"
QUAD_NORTH = "quad-bike-tour-north-coast"
TRANSFER = "natal-airport-pipa-transfer"

BEACHES = [
    (_("Praia do Centro"), _("The heart of the village, with boats, kiosks and calm water at low tide. The speedboat tour leaves from here.")),
    (_("Baía dos Golfinhos"), _("A bay under tall cliffs where dolphins often swim close to the shore. On foot, the walk along the sand from Praia do Centro is only possible at low tide; by boat, at any time.")),
    (_("Praia do Madeiro"), _("A wide beach with gentle waves, popular for surf lessons. You reach it by a long stairway from the road.")),
    (_("Praia do Amor"), _("The heart-shaped bay seen from the Chapadão viewpoint. Good waves for surfing and a great view at the end of the day.")),
    (_("Chapadão"), _("A cliff-top viewpoint over Praia do Amor and one of the classic photo spots in Pipa.")),
    (_("Lagoa de Guaraíras"), _("The lagoon in Tibau do Sul, known for its sunset. The gastronomic boat tour ends there after the sun goes down.")),
]

MORE_PLACES = [
    (_("Santuário Ecológico de Pipa"), _("A private Atlantic Forest reserve on top of the cliffs, with 16 self-guided trails, viewpoints over the Baía dos Golfinhos and a stairway down to Praia do Madeiro. Entry is paid at the gate; go in the morning, when it is cooler.")),
    (_("Praia das Minas"), _("A quiet beach south of Praia do Amor, below the tall cliffs of the Chapadão. It is a sea turtle nesting area, monitored by the Projeto Tamar.")),
    (_("Tibau do Sul"), _("The town next to Pipa, on the edge of the Guaraíras lagoon. Calmer than the village and the classic place to watch the sunset.")),
    (_("Nightlife in the village"), _("In the evening the main street of Pipa fills with restaurants, bars and live music. On weekends and holidays it gets busy until late.")),
]

# (icon, title, text)
GETTING_THERE = [
    ("airplane", _("From Natal airport"), _("About 100 km, around 1h45 by car. The last 25 km, from Goianinha to Pipa, are on a slower road.")),
    ("buildings", _("From Natal city and Ponta Negra"), _("About 80 km, a little over 1h30 by car.")),
    ("car-front", _("Private transfer"), _("The simplest way: the car waits for you at the airport or hotel and goes straight to your pousada.")),
    ("bus-front", _("Bus or rental car"), _("Intercity buses leave from the Natal bus station for the centre of Pipa. With a rental car, the village streets are narrow and parking is scarce in high season.")),
]

# (months, title, text)
SEASONS = [
    (_("September to February"), _("Dry season"), _("Sunny days and little rain. October to December are the driest months, and December to February is the high season.")),
    (_("April to July"), _("Rainy season"), _("The rainiest months, especially April to June. Showers usually come and go, prices are lower and the village is quieter.")),
    (_("Holidays and weekends"), _("Busier"), _("School holidays in January and July, long weekends and Carnival fill up Pipa. Book transfers and tours in advance.")),
    (_("From December"), _("Turtle season"), _("The Projeto Tamar opens the sea turtle nesting season in December. At night, keep lights off the sand and do not touch nests or hatchlings.")),
]

# (icon, text)
TIPS = [
    ("water", _("Check the tide before going to the Baía dos Golfinhos on foot or to the natural pools: they depend on low tide.")),
    ("exclamation-triangle", _("Do not sit or stay right below the cliffs: pieces of them can fall.")),
    ("heart", _("Watch the dolphins from a distance: do not touch, chase or feed them.")),
    ("cash-coin", _("Pix and cards are accepted almost everywhere, but carry some cash for kiosks and small purchases.")),
    ("receipt", _("Some tours have a municipal environmental fee of R$ 10 per person, paid on the spot (speedboat, jeep and quad bike).")),
    ("sun", _("The sun is strong all year: sunscreen, a hat and water. For the trails, wear closed shoes.")),
]

# (time of day, title, text, tour slug or None)
DAY_SEA = (_("Day 1: sea and cliffs"), [
    (_("Morning"), _("Speedboat to the Baía dos Golfinhos"), _("One hour by sea along the cliffs, with a stop to swim in the bay."), SPEEDBOAT),
    (_("Afternoon"), _("Praia do Amor"), _("A swim or a surf lesson on the beach below the Chapadão."), None),
    (_("Sunset"), _("Chapadão viewpoint"), _("Arrive a little early: in Pipa the sun sets early all year round."), None),
])
DAY_SOUTH = (_("Day 2: the southern coast"), [
    (_("All day"), _("Jeep 4x4 along the southern coast"), _("From 10am to 6pm: cliffs, natural pools, a river crossing, dunes and the sunset over the Guaraíras lagoon. Lunch is paid separately."), JEEP),
    (_("Evening"), _("Dinner in the village"), _("The centre of Pipa comes alive at night, with restaurants for every taste."), None),
])
DAY_LAGOON = (_("Day 3: quad bike and lagoon"), [
    (_("Morning"), _("Quad bike: cliffs, viewpoints and natural pools"), _("About 2 hours. The natural pools depend on the tide, so we set the time with the tide table."), QUAD_1),
    (_("Afternoon"), _("Gastronomic route on the Guaraíras lagoon"), _("From noon until after the sunset, by boat on the lagoon."), LAGOON),
])

ITINERARIES = [
    ("two", _("2 days in Pipa"), [DAY_SEA, DAY_SOUTH]),
    ("three", _("3 days in Pipa"), [DAY_SEA, DAY_SOUTH, DAY_LAGOON]),
]

# Tours that go well with each one (in order of preference).
_TOURS = [SPEEDBOAT, JEEP, LAGOON, QUAD_1]
COMBINE = {
    SPEEDBOAT: [JEEP, LAGOON, QUAD_1],
    JEEP: [SPEEDBOAT, LAGOON, QUAD_1],
    LAGOON: [SPEEDBOAT, JEEP, QUAD_1],
    QUAD_1: [SPEEDBOAT, JEEP, LAGOON],
    QUAD_2: [SPEEDBOAT, JEEP, LAGOON],
    QUAD_NORTH: [SPEEDBOAT, JEEP, LAGOON],
}


def combine_with(experience, limit=3):
    """Other tours to suggest next to this one (no discount: just good company for the trip)."""
    from tours.models import Experience

    if experience is None:
        return []
    slugs = COMBINE.get(experience.slug, _TOURS)
    found = {e.slug: e for e in Experience.objects.tours().filter(slug__in=slugs).exclude(pk=experience.pk)}
    items = [found[s] for s in slugs if s in found]
    if len(items) < limit:
        extra = (Experience.objects.tours().exclude(pk=experience.pk)
                 .exclude(slug__in=[e.slug for e in items]).order_by("-featured", "order"))
        items += list(extra[:limit - len(items)])
    return items[:limit]


def resolve_itineraries():
    """The itineraries with each tour slug replaced by the published experience (or None)."""
    from tours.models import Experience

    tours = {e.slug: e for e in Experience.objects.published()}
    result = []
    for key, title, days in ITINERARIES:
        result.append({
            "key": key,
            "title": title,
            "days": [{"title": d_title, "stops": [
                {"when": when, "title": s_title, "text": text, "tour": tours.get(slug) if slug else None}
                for when, s_title, text, slug in stops
            ]} for d_title, stops in days],
        })
    return result, tours

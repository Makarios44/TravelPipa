"""Transfer texts stop quoting prices, car sizes and the round-trip discount: those change with the
date (price seasons) and are shown by the price table and the booking form. Only sentences still exactly as
loaded by the site are replaced, so anything rewritten in the panel is kept."""
from django.db import migrations

PER_CAR = {
    "pt": "Valor por carro, conforme o número de pessoas (veja a tabela)",
    "en": "Price per car, by number of people (see the table)",
    "es": "Precio por coche, según el número de personas (mira la tabla)",
}
GROUPS = {
    "pt": "Grupos maiores: 2 carros ou orçamento pela equipe (veja a tabela)",
    "en": "Larger groups: 2 cars or a quote from our team (see the table)",
    "es": "Grupos más grandes: 2 coches o presupuesto de nuestro equipo (mira la tabla)",
}
REPLACEMENTS = [
    # summaries
    ("Valor por carro, mais barato na ida e volta.", "Valor por carro, conforme o número de pessoas."),
    ("Price per car, lower on round trips.", "Price per car, by number of people."),
    ("Precio por coche, más barato en ida y vuelta.", "Precio por coche, según el número de personas."),
    ("Valor por carro, para até 3 pessoas.", "Valor por carro, conforme o número de pessoas."),
    ("Price per car for up to 3 people.", "Price per car, by number of people."),
    ("Precio por coche, hasta 3 personas.", "Precio por coche, según el número de personas."),
    # descriptions
    ("Para 6 pessoas indicamos 2 carros, que sai mais barato que alugar uma van; para grupos a partir de 7 "
     "pessoas, a nossa equipe envia o orçamento.",
     "Grupos maiores vão em 2 carros, que sai mais barato que alugar uma van; acima disso, a nossa equipe envia "
     "o orçamento."),
    ("For 6 people we suggest 2 cars, which is cheaper than renting a van; for groups of 7 or more, our team "
     "sends you a quote.",
     "Larger groups travel in 2 cars, which is cheaper than renting a van; beyond that, our team sends you a quote."),
    ("Para 6 personas sugerimos 2 coches, que sale más barato que alquilar una van; para grupos de 7 o más, "
     "nuestro equipo te envía el presupuesto.",
     "Los grupos más grandes van en 2 coches, que sale más barato que alquilar una van; por encima de eso, "
     "nuestro equipo te envía el presupuesto."),
    ("Fechando ida e volta, cada trecho sai mais barato. Reserve", "Reserve só a ida ou ida e volta,"),
    ("Book the round trip and each leg costs less. Include", "Book one way or round trip and include"),
    ("Reservando ida y vuelta, cada trayecto sale más barato. Indica", "Reserva solo ida o ida y vuelta e indica"),
    ("Reserve só a ida ou ida e volta, informando", "Reserve só a ida ou ida e volta informando"),
    ("O valor é por carro, para até 3 pessoas. Para famílias e grupos maiores, temos carros de 7 lugares: "
     "informe quantas pessoas viajam e indicamos a melhor opção.",
     "O valor é por carro e depende do número de pessoas (veja a tabela de preços). Informe quantas pessoas "
     "viajam e indicamos a melhor opção."),
    ("The price is per car, for up to 3 people. For families and larger groups we have 7-seat cars: tell us how "
     "many people are travelling and we suggest the best option.",
     "The price is per car and depends on the number of people (see the price table). Tell us how many people "
     "are travelling and we suggest the best option."),
    ("El precio es por coche, para hasta 3 personas. Para familias y grupos más grandes tenemos coches de 7 "
     "plazas: cuéntanos cuántas personas viajan y te indicamos la mejor opción.",
     "El precio es por coche y depende del número de personas (mira la tabla de precios). Cuéntanos cuántas "
     "personas viajan y te indicamos la mejor opción."),
    # important info lines
    ("Valor por carro, para até 3 pessoas\n", PER_CAR["pt"] + "\n"),
    ("Price per car, for up to 3 people\n", PER_CAR["en"] + "\n"),
    ("Precio por coche, para hasta 3 personas\n", PER_CAR["es"] + "\n"),
    ("6 pessoas: 2 carros, mais barato que uma van · 7 ou mais: valor sob consulta", GROUPS["pt"]),
    ("6 people: 2 cars, cheaper than a van · 7 or more: price on request", GROUPS["en"]),
    ("6 personas: 2 coches, más barato que una van · 7 o más: precio a consultar", GROUPS["es"]),
    ("Carros de 7 lugares e grupos grandes: valor sob consulta", GROUPS["pt"]),
    ("7-seat cars and large groups: price on request", GROUPS["en"]),
    ("Coches de 7 plazas y grupos grandes: precio a consultar", GROUPS["es"]),
    ("Ida e volta: cada trecho sai mais barato\n", ""),
    ("Round trip: each leg costs less\n", ""),
    ("Ida y vuelta: cada trayecto sale más barato\n", ""),
    # meta descriptions (Google)
    ("Transfer com motorista entre o Aeroporto de Natal e Pipa a partir de R$ 240 por carro (até 3 pessoas). "
     "Carros de 7 lugares e desconto na ida e volta.",
     "Transfer com motorista entre o Aeroporto de Natal e Pipa, com preço por carro conforme o número de pessoas. "
     "Reserve com sinal por Pix."),
    ("Natal airport transfer to Pipa with driver from R$ 240 per car (up to 3 people). 7-seat cars for groups and "
     "a round-trip discount.",
     "Natal airport transfer to Pipa with driver, priced per car by number of people. Book with a deposit by Pix."),
    ("Traslado del aeropuerto de Natal a Pipa con conductor desde R$ 240 por coche (hasta 3 personas). Coches de "
     "7 plazas para grupos y descuento en ida y vuelta.",
     "Traslado del aeropuerto de Natal a Pipa con conductor, con precio por coche según el número de personas. "
     "Reserva con una seña con Pix."),
    ("a partir de R$ 210 por carro (até 3 pessoas)", "com preço por carro conforme o número de pessoas"),
    ("from R$ 210 per car (up to 3 people)", "priced per car by number of people"),
    ("desde R$ 210 por coche (hasta 3 personas)", "con precio por coche según el número de personas"),
]
FIELDS = [f"{base}_{lang}" for base in ("summary", "description", "important_info", "meta_description")
          for lang in ("pt", "en", "es")]


def forwards(apps, schema_editor):
    Experience = apps.get_model("tours", "Experience")
    for exp in Experience.objects.filter(slug__in=["natal-airport-pipa-transfer", "pipa-ponta-negra-natal-transfer"]):
        changed = []
        for field in FIELDS:
            text = getattr(exp, field) or ""
            new = text
            for old, repl in REPLACEMENTS:
                new = new.replace(old, repl)
            if new != text:
                setattr(exp, field, new)
                changed.append(field)
        if changed:
            exp.save(update_fields=changed)


class Migration(migrations.Migration):
    dependencies = [("tours", "0029_remove_priceseason_transfer_rates")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

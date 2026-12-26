---
title: Elektriciteitsverbruik voorspellen voor de day-ahead‑inkoop
subtitle: "Cloud for AI – deel 2: een ML-oplossing bouwen"
author: Jeroen Brussich
date: 15 januari 2027
lang: nl
papersize: a4
fontsize: 11pt
mainfont: Helvetica Neue
margin:
    x: 2.5cm
    y: 2.5cm
header-includes: |
    ```{=typst}
    #show super: it => text(size: 0.7em, baseline: -0.45em, it.body)
    #show table.cell: set par(justify: false)
    ```
---

## 1. Een nieuwe voorspelmotor

Tot op heden voorspelde onze fictieve leverancier het elektriciteitsverbruik van morgen door het verbruik van een week eerder over te nemen.
Die voorspelling week in de jaren 2019 tot en met 2025 gemiddeld 4,68 % af van het werkelijke verbruik.
De leverancier betaalde daardoor gemiddeld € 1,78 miljoen per jaar meer dan bij een perfecte voorspelling.
Op zijn vraag gingen we op zoek naar een model dat elke ochtend om 08:00 de 96 kwartieren van de volgende dag voorspelt en dat het beter doet dan het huidige model.
De nieuwe voorspelmotor werkt met XGBoost, heeft over dezelfde jaren een gemiddelde MAPE van 2,97 % en zou de leverancier gemiddeld € 0,7 miljoen per jaar bespaard hebben.
Het notebook `02_01_verkenning.ipynb` bevat de code, de grafieken en alle berekeningen.

## 2. Inzicht in de data

We gebruiken het gemeten Belgische verbruik per kwartier van 2015 tot en met november 2026.^1^
Twee bevindingen bepaalden het ontwerp:

- **Het verbruik volgt vaste ritmes.**
  In de winter ligt het 18 % hoger dan in de zomer, op zondag 13 % lager dan op een werkdag en op een feestdag 15 % lager.
  Het model krijgt daarom de weekdag, de maand, het kwartier en de feestdagen mee.
- **Het niveau verschuift van jaar tot jaar.**
  Het Belgische elektriciteitsverbruik is stabiel van 2015 tot en met 2019, maar wordt vervolgens best grillig.
  Externe factoren zoals corona en de energiecrisis spelen daarin mee: het verbruik zakte tot wel 9 % onder het niveau van 2015 tot en met 2019.
  We kunnen met andere woorden niet zomaar trainen op een vooraf gekozen periode en die uitkomsten extrapoleren naar de volgende jaren.
  Het model krijgt daarom ook recent verbruik mee.

## 3. Modellen en evaluatie

We vergeleken de huidige methode met drie modellen van toenemende complexiteit: lineaire regressie, een beslissingsboom en XGBoost.
We gebruikten dezelfde kenmerken voor elk model.
Het model dat het beste uit de vergelijking kwam, probeerden we in een volgende stap verder te verfijnen.

We gingen op zoek naar het model dat zo dicht mogelijk het werkelijke verbruik kon voorspellen (MAPE) en kozen voor een dekkingsgraad van 80 %.
Anders gezegd: met een marge bovenop de voorspelling mocht er in 8 van de 10 kwartieren geen energietekort zijn.
In een latere fase gingen we op zoek naar de ideale dekkingsgraad.

Elk model werd getest op zeven jaren, van 2019 tot en met 2025.
Voor elk testjaar trainden we de modellen opnieuw, met de data van de jaren ervóór.
XGBoost kwam als beste model uit de vergelijking.

Om data leakage te vermijden:

- bevatten de kenmerken enkel metingen van vóór 08:00 op de dag van de voorspelling.
- kozen we instellingen zoals de diepte en het aantal bomen op een jaar vóór het testjaar.
- diende de voorspelling van Elia enkel als referentie en niet als invoer.

De tabel toont het gemiddelde over de zeven testjaren, telkens zonder marge.
Het eindmodel is XGBoost met de verbeteringen (cf. infra).
De afwijking in MW geldt voor heel België, de onbalanskost voor onze leverancier met een aandeel van 5 %.^2,3^

| Model                       | MAPE (%) | RMSE (MW) | Afwijking (MW) | Kost per jaar (miljoen €) |
| :-------------------------- | -------: | --------: | -------------: | ------------------------: |
| Een week eerder (huidig)    |     4,68 |       618 |            436 |                      1,78 |
| Lineaire regressie          |     3,80 |       451 |            346 |                      1,38 |
| Beslissingsboom             |     3,52 |       441 |            326 |                      1,31 |
| XGBoost                     |     3,10 |       382 |            287 |                      1,07 |
| **XGBoost, eindmodel**      | **2,97** |   **367** |        **276** |                  **1,09** |
| Elia, om 18:00 (referentie) |     2,84 |       346 |            262 |                         - |

## 4. Verbeteringen

We probeerden XGBoost op zes manieren te verfijnen:

- **De ideale marge** zorgt ervoor dat verbruik en voorspelling zo dicht mogelijk bij elkaar liggen.
  Die ideale marge vinden we door de optimale dekkingsgraad te bepalen.
  Een dekkingsgraad van 50 % is optimaal, maar de bijbehorende marge brengt de aankoop amper dichter bij het verbruik:
  een MAPE van 3,05 % en 284 MW, tegenover 3,10 % en 287 MW zonder marge.
  We kiezen er daarom voor geen marge te gebruiken.
- Eerder hielden we het jaar vóór het te voorspellen jaar apart om de marge te bepalen.
  Omdat we niet langer een marge nodig hebben, kunnen we **ook op dat jaar trainen**.
  Zo daalde de MAPE van 3,10 % naar 3,04 % en de afwijking van 287 naar 282 MW.
- Wanneer we het model **elke week opnieuw trainen** in plaats van slechts één keer per jaar, daalt de MAPE van 3,04 % naar 2,97 % en de afwijking van 282 naar 276 MW.
  Dit verschil is overtuigend genoeg om mee te nemen naar het uiteindelijke model.
- **De diepte en de leersnelheid van XGBoost afstellen** verlaagde de MAPE nog maar van 2,97 % naar 2,95 % en de afwijking van 276 naar 274 MW.
  Dit vraagt veel rekenwerk voor een minimale winst.
  We kiezen er bijgevolg voor deze optimalisatie niet over te nemen.
- Voegen we **de schoolvakanties als extra kenmerk** toe, dan verandert de MAPE nauwelijks: van 2,97 % naar 2,96 %.
  Een kenmerk voor enkel de kerstvakantie verlaagt de afwijking in die weken wel, van 387 naar 349 MW.
  De onbalanskost daalt in geen van beide gevallen duidelijk, dus we nemen het niet op.
- Voegen we **de temperatuur als extra kenmerk** toe, dan daalt de MAPE van 2,97 % naar 2,70 % en de afwijking van 276 naar 250 MW.
  Omdat we geen temperatuurvoorspellingen vonden, hebben we hiervoor werkelijk gemeten temperaturen^4^ gebruikt.
  Dit maakt de uitkomst natuurlijk te gunstig en bijgevolg hebben we deze bijkomende stap niet opgenomen in het uiteindelijke model.
  In de praktijk zal het opnemen van temperatuurvoorspellingen vermoedelijk bijkomende winst opleveren, maar minder dan hier, en dat moet nog geverifieerd worden.

Het eindmodel is dus XGBoost met diepte 6 en leersnelheid 0,1, elke week opnieuw getraind.

## 5. Voldoen we aan het projectvoorstel?

**Het doel is gehaald.**
We wilden een onbalanskost die duidelijk en consistent lager ligt, ook in jaren met andere prijzen of een afwijkend energieverbruik.
De kost ligt in elk van de zeven testjaren lager dan bij de huidige methode, gemiddeld zo'n € 0,7 miljoen per jaar.

**De gekozen metrieken waren de juiste.**
MAPE liet ons toe om de modellen onderling met elkaar te vergelijken, en was bijgevolg de beslissende metriek.
RMSE bevestigde als secundaire metriek de rangorde.
De softwaremetriek, op minstens 99 % van de dagen een tijdige voorspelling, kunnen we pas meten wanneer het model draait.

**We berekenen niet langer een marge.**
In het projectvoorstel zou het model naast de voorspelling ook een marge geven, waarvan we de grootte nog moesten onderzoeken.
Het onderzoek toont aan dat een marge weinig tot geen meerwaarde oplevert.
Het nieuwe model zal dus geen marge aanleveren.

**De ethische keuze bleef overeind.**
De leverancier hoort met zijn inkoop het net in evenwicht te helpen houden.
Het gevaar bestaat dat speculeren op de onbalansprijs voordeliger is dan het nastreven van dat evenwicht.
Bewust uit evenwicht gaan leverde over zeven jaar gemiddeld € 0,3 miljoen per jaar extra op, bij 500 MW meer of minder kopen voor heel België.
Dat komt volledig door 2022, het jaar van de energiecrisis: in de andere zes jaren samen kostte het geld.
Speculeren is dus niet alleen onethisch, het biedt ook geen garantie op bijkomende winst.
Daarom mikken we op evenwicht.

**Ons model is de helft van het verhaal.**
Wat de leverancier moet inkopen, hangt ook af van wat hij zelf opwekt, en die opwekking kan hij afstemmen op het geschatte verbruik.
We voorspellen enkel het verbruik: voor een verwachting van zijn opwekking hebben we geen gegevens.
De onbalanskost in dit rapport toont met andere woorden wat onze voorspellingsfout de leverancier kost als hij zelf geen energie opwekt.

## 6. Op weg naar deployment

Het eindmodel is klein: het bestand is ongeveer 2 MB groot en een volledige dag voorspellen duurt minder dan een seconde.
Eén keer per dag voorspellen en één keer per week trainen volstaat.

Twee punten nemen we mee naar deel 3:

- Het model gebruikt metingen tot 08:00, terwijl de voorspelling om 08:00 moet klaarstaan.
  We verschuiven de deadline daarom naar 08:10 en gaan na of Elia de metingen dan al gepubliceerd heeft.
- Ontbreken er recente metingen, dan krijgt de inkoper een eenvoudigere voorspelling die duidelijk als terugval gemarkeerd is.

## Bronnen

1. Elia Open Data, _Measured and forecasted total load on the Belgian grid (Historical data)_, dataset ods001, <https://opendata.elia.be/explore/dataset/ods001/>.
2. Elia Open Data, _Imbalance prices per quarter-hour_, datasets ods047 en ods134, <https://opendata.elia.be/explore/dataset/ods047/> en <https://opendata.elia.be/explore/dataset/ods134/>.
3. Ember, _European Wholesale Electricity Price Data_, <https://ember-energy.org/data/european-wholesale-electricity-price-data>.
4. KMI, open data, uurmetingen van de temperatuur, <https://opendata.meteo.be>.

## Appendix: gebruik van AI-hulpmiddelen

### Claude (Anthropic)

Claude is een generatief taalmodel, gebruikt als chatassistent met toegang tot Python, het web en mijn projectbestanden.

- Code schrijven en testen.
    - Waarom: sneller verschillende modellen en grafieken kunnen proberen.
    - Hoe: Claude stelde cellen voor of voegde ze zelf toe aan mijn notebook, ik voerde ze uit en vroeg uitleg of aanpassingen.
- Tekstvoorstellen voor het notebook en een eerste versie van dit rapport.
    - Waarom: duidelijk uitleggen wat de cijfers betekenen.
    - Hoe: ik bepaalde de opbouw, stelde vragen bij onduidelijke zinnen en liet ze herschrijven.
- Nakijken.
    - Waarom: fouten en tegenstrijdigheden vinden.
    - Hoe: Claude las het notebook na en voerde het volledig opnieuw uit.

### Manier van prompten

Ik werkte sectie per sectie en vroeg telkens eerst een voorstel.
Bij beweringen vroeg ik waarom, en of we ze konden aantonen met een berekening.
Zo kwam ik zelf met de vraag of de marge niet overbodig was, en met het idee om de temperatuur te testen.

### Wat werkte niet

- Claude herschreef soms meer dan ik vroeg en gooide zo mijn structuur door elkaar.
- Claude liep vooruit op resultaten die in het verhaal nog niet aan bod waren gekomen.
- Claude beweerde dat elk onevenwicht nadelig is voor het net, en moest dat na mijn twijfel rechtzetten.

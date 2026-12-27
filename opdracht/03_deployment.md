---
title: Elektriciteitsverbruik voorspellen voor de day-ahead‑inkoop
subtitle: "Cloud for AI – deel 3: het ontwerp van de deployment"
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

## 1. Van model naar toepassing

In deel 2 kozen we voor XGBoost, dat elke week opnieuw getraind wordt op basis van alle historische datapunten.
Dat model zit nu in een toepassing die elke dag zelf de nieuwe metingen ophaalt, de 96 kwartieren van morgen voorspelt en achteraf toont hoe goed die voorspellingen waren.

- Code: <https://github.com/jeroenbrussich/cloud_for_ai>
- Toepassing: <https://cloud-for-ai.vercel.app>

De repository bevat een API in FastAPI, een Dockerfile en testen die GitHub Actions bij elke wijziging uitvoert.

## 2. Toegang voor de eindgebruiker

Onze eindgebruiker is de inkoper van de energieleverancier.
Hij wil elke ochtend weten hoeveel zijn klanten morgen zullen verbruiken, ruim voor de veiling om 12:00 sluit.
Hij hoeft daarvoor niets te installeren en geen kennis van het model te hebben.

| Stap                  | Wat de inkoper doet                                                 |
| :-------------------- | :------------------------------------------------------------------ |
| Voorspelling bekijken | Hij opent het dashboard en bekijkt de grafiek van morgen            |
| Overnemen             | Hij downloadt desgewenst de dag als CSV of JSON                     |
| Terugkijken           | Hij kiest een dag in de kalender en ziet de fout en de onbalanskost |
| Automatisch koppelen  | Een ander programma vraagt de voorspelling op via de API            |

De API beschrijft zichzelf op `/docs`, waar elk endpoint meteen te proberen is.

Ontbreken er recente metingen, dan krijgt de inkoper een eenvoudigere voorspelling.
Het dashboard en de API vermelden dan dat het om een terugval gaat.

**De voorspelling staat (pas) klaar om 09:00 uur.**
In het projectvoorstel moest de voorspelling om 08:00 klaarstaan.
Dat kan niet, omdat het model metingen tot 08:00 gebruikt en Elia die pas later publiceert.
Bij een test liepen de gepubliceerde metingen ongeveer drie kwartier achter.
We starten de dagelijkse taak daarom om 08:45, een kwartier voor de werkdag begint.
Zijn de metingen er dan nog niet, dan probeert de toepassing het elk kwartier opnieuw tot 12:00.

## 3. Latency en kost

De inkoper raadpleegt de voorspelling enkele keren per dag.
Een antwoord binnen de seconde is daarvoor ruim voldoende, een antwoord binnen enkele milliseconden levert hem niets extra op.
Latency is dus geen issue.
Voor een leverancier telt vooral dat de voorspelling er elke ochtend staat en accuraat is.

We houden de latency en de kost laag met drie keuzes:

- **Een klein model.**
  XGBoost draait op een gewone processor, het bestand is ongeveer 1,3 MB groot en trainen duurt enkele seconden.
  Een grafische kaart is niet nodig.
- **Vooraf berekenen.**
  De voorspellingen en de onbalanskost voor het dashboard worden een keer per dag berekend en bewaard.
- **Laden bij het opstarten.**
  Model en gegevens worden een keer ingelezen en blijven in het geheugen.
  Een aanvraag moet de database dus niet raadplegen.

### De nadelen aan gratis hosting

Voor dit vak zijn we op zoek gegaan naar gratis hosting.
We gebruiken daarom de gratis plannen van Vercel, Neon en GitHub Actions.
Het gratis plan van Vercel mag enkel voor niet-commercieel gebruik dienen.
Een leverancier kan deze opzet dus niet gebruiken.

Online draait de code enkel wanneer er een aanvraag is, en de database pauzeert na vijf minuten zonder gebruik.
De prijs daarvan is de koude start: na een periode zonder gebruik wacht de eerste gebruiker tot alle gegevens opnieuw ingelezen zijn.

| Meting                                 | Docker op de laptop | Online |
| :------------------------------------- | ------------------: | -----: |
| Eerste aanvraag na stilstand (s)       |                 1,8 |   11,5 |
| Gewone aanvraag `/health` (s)          |               0,002 |  0,223 |
| Voorspelling `/voorspelling/{dag}` (s) |               0,027 |  0,271 |
| Historiek `/historiek/{dag}` (s)       |               0,004 |  0,137 |

Online antwoordt de toepassing binnen de halve seconde, behalve bij de eerste aanvraag na stilstand.
Die duurt ongeveer 12 seconden, omdat de toepassing en de database eerst moeten opstarten.
In een productieomgeving is dat natuurlijk onaanvaardbaar, maar het is het gevolg van de beperkingen van dit vak.
In de echte wereld zou deze toepassing bij een Amerikaanse hyperscaler draaien, met instanties die altijd aanstaan, zodat er geen koude start is.

### In het echt: betalen voor zekerheid en performance

Een leverancier laat altijd drie instanties van de toepassing draaien in een Kubernetes-cluster.
Daardoor is er geen koude start en blijft de toepassing werken wanneer een container uitvalt.
Kiezen we bijvoorbeeld voor Azure, dan kijken we tegen een maandkost van om en bij de 400 dollar aan.

| Onderdeel                                 | Geschatte kost per maand |
| :---------------------------------------- | -----------------------: |
| Toepassing: drie kleine instanties        |                35 dollar |
| Database met een tweede server in reserve |               320 dollar |
| Opslag van de container, logs en geheimen |                20 dollar |
| **Totaal**                                |  **ongeveer 400 dollar** |

Op jaarbasis zou een redundante opstelling zonder koude start ongeveer 5 000 dollar kosten, minder dan 1 % van de besparing van ongeveer € 0,7 miljoen uit deel 2.

## 4. Deploymentlocatie

We kiezen voor de cloud.

| Optie       | Afweging                                                                                        |
| :---------- | :---------------------------------------------------------------------------------------------- |
| **Cloud**   | Geen eigen server, overal bereikbaar en betalen naar gebruik.                                   |
| On-premises | Alles blijft in huis. De leverancier moet zelf een server beheren die elke ochtend moet werken. |
| Edge        | Nuttig bij een vereiste van enkele milliseconden of zonder netwerk. Geen van beide speelt hier. |

Onze POC werkt met publieke gegevens, dus in dit geval weegt privacy niet door.
In het echt zal een leverancier zijn concurrenten geen commercieel voordeel willen geven door de zelfontwikkelde voorspellingen openbaar te maken, en zal hij de toepassing op zijn minst achter een login plaatsen.

### Voor dit vak: Vercel en Neon

De toepassing kan op twee manieren draaien: lokaal in een Docker-container, of online bij Vercel met de database bij Neon.
Online staan de toepassing en de database allebei in Frankfurt.

|                  | Docker op de laptop         | Online bij Vercel en Neon |
| :--------------- | :-------------------------- | :------------------------ |
| Database         | SQLite in een volume        | PostgreSQL bij Neon       |
| Model            | in de database              | in de database            |
| Dagelijkse taak  | de toepassing plant ze zelf | een cronjob van Vercel    |
| Opnieuw proberen | elk kwartier tot 12:00      | een keer, een uur later   |

Online bewaart de toepassing geen bestanden en blijft ze niet draaien.
Daarom staat ook het model in de database en start een cronjob de dagelijkse taak via een beveiligd adres.

De online versie is minder stipt dan de Docker-versie.
Op het gratis plan start Vercel de cronjob ergens binnen het gekozen uur, in Belgische tijd tussen 09:00 en 10:00 in de winter en tussen 10:00 en 11:00 in de zomer.
Dat is nog op tijd voor de veiling, maar in de zomer blijft er weinig marge als de eerste poging mislukt.

## 5. Schalen

### Voor dit vak: Vercel

Vercel start vanzelf extra instanties wanneer er meer aanvragen tegelijk zijn.
Ze delen dezelfde database en het dagelijkse werk gebeurt maar een keer, ongeacht het aantal gebruikers.
Elke instantie houdt wel haar eigen kopie in het geheugen en kan dus nog even de gegevens van gisteren tonen.
Een reserve voor de database hebben we hier niet.

### In het echt: horizontaal schalen en redundantie

Azure Container Apps voegt instanties toe wanneer er meer aanvragen zijn en haalt ze weer weg wanneer het rustig wordt, met een minimum van drie.
We kiezen een regio met drie zones; dat zijn aparte locaties met elk hun eigen stroom, koeling en netwerk.
De drie instanties worden over die zones verdeeld.
Valt er een zone uit, dan nemen de andere twee het over.

De database heeft een tweede server in een andere zone, die alles meteen mee opslaat.
Valt de eerste uit, dan neemt de tweede vanzelf over.

Valt heel de regio uit, dan helpt dit niet.
De inkoper valt dan terug op de huidige methode, een week eerder.

### Meer gegevens of meer modellen

Het trainen gebruikt die hele geschiedenis, het voorspellen enkel de recente weken.
Een eerste verbetering is daarom dat een instantie bij het opstarten alleen die weken inleest, en oudere dagen pas uit de database haalt wanneer iemand ze opvraagt.
De wekelijkse training blijft alle metingen uit de database lezen.

## 6. Batch of online

We combineren beide.

| Onderdeel                      | Keuze  | Waarom                                                                |
| :----------------------------- | :----- | :-------------------------------------------------------------------- |
| De dagelijkse voorspelling     | batch  | Het moment ligt vast: een keer per dag, voor de veiling               |
| Het dashboard                  | batch  | Het toont wat al berekend en bewaard is                               |
| Endpoint `/voorspelling/{dag}` | online | Een ander programma krijgt een antwoord op het moment van de aanvraag |
| Trainen                        | batch  | Een keer per week volstaat                                            |

De kern is batch, omdat de voorspelling na 08:00 niet meer verandert.
Batch is goedkoper en een fout komt aan het licht voor de inkoper de voorspelling nodig heeft.

## 7. Betrouwbaarheid en beperkingen

- Een nieuw model met een MAPE boven 4,5 % wordt niet bewaard, en het vorige blijft in gebruik.
- Gemiste dagen worden later alsnog voorspeld, telkens met enkel wat toen gekend was.
- `/health` toont tot wanneer het model leerde en wat de laatste meting is.
- Iedereen kan de voorspellingen opvragen, een echte leverancier moet de toegang beveiligen.
- Voor dit vak krijgt niemand een melding wanneer de dagelijkse taak mislukt, in Azure zou dat wel het geval zijn.

```{=typst}
#pagebreak(weak: true)
```

## Bronnen

- Vercel, [Hobby-plan](https://vercel.com/docs/plans/hobby) en [prijzen](https://vercel.com/pricing)
- Neon, [prijzen](https://neon.com/pricing)
- Microsoft, [prijzen van Container Apps](https://azure.microsoft.com/en-us/pricing/details/container-apps/) en [van PostgreSQL](https://azure.microsoft.com/en-us/pricing/details/postgresql/flexible-server/)
- Microsoft, [betrouwbaarheid van Container Apps](https://learn.microsoft.com/en-us/azure/reliability/reliability-container-apps)
- Microsoft, [Azure Database for PostgreSQL, regio's](https://learn.microsoft.com/en-us/azure/postgresql/overview)

## Appendix: gebruik van AI-hulpmiddelen

### Claude (Anthropic)

Claude is een generatief taalmodel, gebruikt als chatassistent met toegang tot Python, het web en mijn projectbestanden.

- Code schrijven en testen.
    - Waarom: het notebook omvormen tot een toepassing met testen, een API, een dashboard en een container.
    - Hoe: we werkten in versies: lokaal, database, gegevens ophalen, dagelijkse taak, Docker en online. Claude schreef en wijzigde de bestanden, ik voerde de testen en de toepassing uit, vroeg uitleg en deed de commits.
- Begeleiding bij het online zetten.
    - Waarom: GitHub, Vercel en Neon waren nieuw voor mij.
    - Hoe: stap voor stap, met schermafbeeldingen als iets niet klopte.
- Een eerste versie van de README en van dit rapport.

### Manier van prompten

Ik gaf telkens een afgebakende opdracht en controleerde het resultaat voor we verder gingen.
Ik vroeg waarom een keuze gemaakt werd, en plakte foutmeldingen rechtstreeks in het gesprek.
Teksten werden herschreven door mij en gecontroleerd door Claude.

### Wat werkte niet

- Claude verwees naar menu's van Vercel en Neon die intussen verplaatst waren.
- Claude formuleerde teksten soms te beknopt of in onnatuurlijk Nederlands.
- De code toonde in een van de meldingen het wachtwoord van de database.
  Dat moest achteraf hersteld worden.

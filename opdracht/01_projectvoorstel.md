---
title: Elektriciteitsverbruik voorspellen voor de day-ahead‑inkoop
subtitle: "Cloud for AI – deel 1: projectvoorstel"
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

## 1. Elektriciteitsverbruik voorspellen

Omdat het elektriciteitsnetwerk elk moment in evenwicht moet zijn, wordt van elke leverancier verwacht hieraan mee te helpen.
De stroom die hij zelf opwekt of inkoopt, moet elk kwartier overeenkomen met wat zijn klanten verbruiken.
Elia, de beheerder van het Belgische hoogspanningsnet, controleert achteraf per kwartier in welke mate de portefeuille van elke leverancier in evenwicht was.
Elk verschil wordt afgerekend aan een wisselend onbalanstarief, dat op voorhand niet gekend is.^1^

Een Belgische energieleverancier heeft er bijgevolg alle belang bij om de energieconsumptie van zijn klanten zo goed mogelijk te kunnen voorspellen.
Hoe groter het verschil tussen wat hij inkoopt of opwekt en wat zijn klanten verbruiken, hoe meer de leverancier zal worden aangerekend.

Vandaag gebruikt onze fictieve Belgische leverancier een naïef voorspelmodel dat exact een week terugkijkt:
wat morgen wordt verbruikt, is gelijk aan het verbruik van hetzelfde kwartier een week eerder.
Die regel werkt redelijk op gewone dagen, maar faalt wanneer het verbruik afwijkt van het normale patroon:
rond feestdagen, bij het begin en einde van schoolvakanties en bij plotse weersomslagen.

Om de omvang van het probleem te schatten, gaan we ervan uit dat 1/ onze leverancier ongeveer 5% van de Belgische elektriciteitsvraag levert, wat overeenkomt met zo'n 4,2 TWh per jaar en 2/ dat het verbruiksprofiel van zijn klanten het nationale profiel volgt. In werkelijkheid zal een klantenportefeuille een grilliger profiel kennen. We hebben echter geen toegang tot datasets van energieleveranciers.

Het naïeve voorspelmodel `een week eerder` heeft in 2019 een gemiddelde afwijking van 4,5% ten opzichte van het werkelijke verbruik.^2^
In dat jaar kostte elke afwijking ongeveer € 9,8 per MWh, waardoor onze leverancier € 1,9 miljoen moest betalen aan onbalanskosten.^3^
In 2021 en 2022 lagen de onbalansprijzen veel hoger: de kost liep toen op tot respectievelijk € 4,7 miljoen en € 4,9 miljoen.^3^

De energieleverancier vraagt een beter voorspelmodel om de onbalanskosten terug te dringen.

## 2. Machine Learning to the rescue

De leverancier heeft dus nood aan een betrouwbaar voorspelmodel dat voor elk kwartier berekent hoeveel energie zijn klanten zullen verbruiken.
Op de day-aheadmarkt koopt hij voor de volgende dag een tekort in of verkoopt hij een overschot.
De veiling sluit om 12:00^4^, en op dat moment zijn de day-aheadprijzen en de onbalansprijzen nog niet gepubliceerd.
Een leverancier kent de prijzen dus niet op voorhand en vertrekt vanuit zijn eigen evenwicht.

Het ML-model leert uit het verbruik in het verleden en berekent op basis van de relevante parameters het toekomstige verbruik.
Die voorspelling moet elke ochtend om 08:00 klaarstaan, zodat de inkoper vier uur de tijd heeft om zijn bod voor te bereiden voordat de veiling sluit.
Geen enkele voorspelling is exact, en een tekort kost niet hetzelfde als een overschot.
Daarom geeft het model naast de voorspelling ook een marge, waarmee de inkoper rekening houdt met het risico op een tekort.
Hoe groot die marge moet zijn, onderzoeken we bij het bouwen van het model.

## 3. Haalbaarheid

### Data en resources

Elia publiceert verschillende datasets die rechtstreeks bruikbaar zijn voor deze oefening:
1/ het totale elektriciteitsverbruik per kwartier op het Belgische net, inclusief de voorspellingen die Elia zelf de dag voordien maakt^2^
en 2/ de onbalansprijzen per kwartier over dezelfde periode.^3^
De day-aheadprijzen kunnen we downloaden van Ember.^5^ Die prijzen worden per uur vermeld.
Kalenderinformatie en Belgische feestdagen zijn vrij beschikbaar via Python-bibliotheken.^6^
Het weer nemen we niet op als parameter, omdat we geen weersvoorspellingen voor de hele periode vonden.
De dagelijkse werking spelen we na met historische data, zonder live-koppeling.

### Bestaand werk en benchmarks

Verbruik voorspellen voor de volgende dag is een gekend probleem.
Netbeheerders doen het dagelijks met in essentie dezelfde input: historisch verbruik en type dag.^7^
Ongetwijfeld hebben zij toegang tot heel wat andere datapunten dan ons model, maar het basisprincipe blijft hetzelfde.

Ook Elia publiceert, zoals gezegd, dagelijks zijn voorspelling.^8^
Dit bewijst de haalbaarheid van dit project.
Elia's voorspelling zal bovendien dienstdoen als externe referentie, maar niet als invoer voor ons model.
Dat Elia over meer informatie beschikt en haar voorspelling pas om 18:00 publiceert^2^, hoeft geen bezwaar te zijn.
We hebben immers niet de ambitie om Elia's voorspellingen te evenaren; we willen het naïeve voorspelmodel `een week eerder` verbeteren.

## 4. Metrieken

### Businessmetriek

De onbalanskost verschilt sterk van jaar tot jaar: in 2019 was ze ongeveer € 1,9 miljoen, in 2022 ongeveer € 4,9 miljoen.
De leverancier wil dat bedrag verlagen.
Het nieuwe systeem is geslaagd wanneer de kost duidelijk en consistent lager ligt, ook in jaren met een ander prijsklimaat.

### ML-metriek

Het model voorspelt een hoeveelheid: het verbruik per kwartier, in MW.
Daarom vallen metrieken voor classificatie, zoals accuraatheid of recall, af.

We beoordelen het model op de MAPE (_Mean Absolute Percentage Error_).
Die drukt uit hoeveel procent de voorspelling er gemiddeld naast zit, en laat zich daardoor vergelijken tussen jaren met een verschillend verbruik.
Hoe lager de MAPE, hoe dichter de aankoop bij het werkelijke verbruik ligt.

Daarnaast volgen we de RMSE (_Root Mean Square Error_) als controle, omdat die grote fouten zwaarder laat doorwegen.
Zoals het Jupyter notebook zal aantonen, is voor de keuze van het model de MAPE doorslaggevend.

### Softwaremetriek

Op minstens 99 % van de dagen staat om 08:00 een volledige voorspelling klaar.
Zo heeft de inkoper de hele ochtend om het advies te beoordelen, ruim voor de veiling die om 12:00 sluit.

In dit project is alle data vooraf beschikbaar.
In de praktijk haalt het systeem elke dag het recente verbruik op bij een externe bron.
Ontbreekt die data of is ze onvolledig, dan krijgt de inkoper een eenvoudigere voorspelling die duidelijk als terugval gemarkeerd is.
Het systeem rekent dus nooit stilzwijgend met oudere data.

In dit project spelen we die dagelijkse werking na met historische data.

## 5. Ethiek

Simulaties wijzen op een spanningsveld tussen een verbruik in evenwicht en de laagste kost voor het bedrijf.
In vier van de zeven onderzochte jaren lag de onbalansprijs gemiddeld onder de day-aheadprijs, vooral tijdens de prijspiek van '21 en '22.^3^^5^
Bewust te weinig inkopen was dan voordeliger.
Een model kan zulke prijsverschillen gemakkelijk uitbuiten: het volstaat de marge zo te kiezen dat de winst maximaal is.

Dat doen we niet.
Elke leverancier wordt geacht zijn best te doen om in evenwicht te zijn.^1^
Wie bewust te veel of te weinig inkoopt, rekent erop dat anderen dat verschil opvangen, en Elia moet daarvoor reserves inzetten.^1^
Daarom kiezen we de marge in functie van evenwicht, ook wanneer een andere keuze goedkoper zou zijn.
Een betere voorspelling verkleint zo niet alleen de kost van de leverancier, maar ook een klein beetje de last voor het net.

## Bronnen

1. Elia, _De rol van de BRP_, <https://www.elia.be/nl/elektriciteitsmarkt-en-systeem/de-rol-van-de-brp> (geraadpleegd op 27 november 2026).
2. Elia Open Data, _Measured and forecasted total load on the Belgian grid (Historical data)_, dataset ods001, <https://opendata.elia.be/explore/dataset/ods001/> (geraadpleegd op 29 november 2026). Afwijkingen: eigen berekening.
3. Elia Open Data, _Imbalance prices per quarter-hour_, datasets ods047 (tot 22 mei 2024, <https://opendata.elia.be/explore/dataset/ods047/>) en ods134 (vanaf 22 mei 2024, <https://opendata.elia.be/explore/dataset/ods134/>) (geraadpleegd op 29 november 2026). Kosten: eigen berekening.
4. EPEX SPOT, _Trading hours and order book closure_, <https://www.epexspot.com/fr/node/177> (geraadpleegd op 22 december 2026).
5. Ember, _European Wholesale Electricity Price Data_, <https://ember-energy.org/data/european-wholesale-electricity-price-data> (geraadpleegd op 22 december 2026).
6. Python-bibliotheek _holidays_, <https://pypi.org/project/holidays/> (geraadpleegd op 22 december 2026).
7. APG, _Total load forecast_, <https://markt.apg.at/en/transparency/load/total-load-forecast/> (geraadpleegd op 27 november 2026).
8. Elia, _Load and load forecast_, <https://elia.be/grid-data/load-and-load-forecasts> (geraadpleegd op 27 november 2026).

## Appendix: gebruik van AI-hulpmiddelen

### Claude (Anthropic)

Claude is een generatief taalmodel, gebruikt als chatassistent met toegang tot Python en het web.

- Nalezen van teksten op zinsbouw en grammatica.
    - Waarom: duidelijkheid is een beoordelingscriterium.
    - Hoe: eigen tekst voorgelegd, voorstellen kritisch overgenomen of verworpen.
- Bronnen zoeken en verwijzingen plaatsen.
    - Waarom: claims onderbouwen.
- Berekeningen.
    - Waarom: de aannames uit de eerste versie toetsen aan de data.
    - Hoe: Claude rekende onder meer de onbalanskost van de huidige methode na en vergeleek onbalansprijzen met day-aheadprijzen.

### Manier van prompten

Ik hield zelf de regie: ik schreef, vroeg om kritiek, stelde waarom-vragen en liet beweringen narekenen wanneer ik twijfelde. Ik eiste eenvoudige taal en vroeg om niet vooruit te lopen op latere fasen.

### Wat werkte niet

- Claude stelde beweringen soms stelliger dan de cijfers toelieten.
- Claude gaf advies dat het later moest terugnemen, bijvoorbeeld om RMSE te schrappen terwijl het notebook ze overal gebruikt.
- Claude viel geregeld terug op vakjargon.

# Elektriciteitsverbruik voorspellen voor de day-ahead-inkoop

Elke energieleverancier is mee verantwoordelijk om het net in evenwicht te houden.
Daarom moet zo'n leverancier een dag op voorhand aan Elia doorgeven wat zijn geschatte verbruik per kwartier zal zijn de volgende dag.
Het verschil tussen dat geschatte verbruik en het werkelijke verbruik wordt verrekend tegen een onbalanstarief.
Hoe groter het verschil, hoe groter de rekening.

Een energieleverancier heeft met andere woorden nood aan een goede voorspelmotor.
Deze toepassing voorspelt dat verbruik per kwartier met een XGBoost-model en toont achteraf hoe accuraat ze was.
Omdat we geen toegang hebben tot werkelijke data van een energieleverancier, veronderstellen we het volgende:

1. De klantenportefeuille van onze leverancier volgt het Belgische verbruikspatroon.
2. Onze leverancier heeft een marktaandeel van 5 %.
3. Wat onze leverancier zelf opwekt, wordt door een ander systeem voorspeld.

Deze voorspelmotor voorspelt dus enkel het verbruik van de volgende dag.

## Wat doet deze toepassing?

- Ze haalt elke dag om 08:45 het nieuw gemeten nationale verbruik op bij Elia, samen met de nieuwe prijzen.
- Ze voorspelt daarna de 96 kwartieren van morgen op basis van het verbruik tot vanochtend 08:00, omdat de voorspelling vroeg op de dag klaar moet zijn.
- Ze traint elke week een nieuw model om verschuivingen in patronen te blijven leren.
- Ze zorgt ervoor dat de dataset volledig is, ook wanneer er enkele dagen geen nieuwe gegevens werden ingelezen, bijvoorbeeld omdat de server uitstond.
- Ze toont op een dashboard de voorspelling, het werkelijke verbruik en de onbalanskost.
- Ze laat toe om de voorspellingen voor een dag te downloaden als CSV of JSON.
- Ze heeft een API, zodat de communicatie niet verplicht via het dashboard hoeft te verlopen.

## Docker-container bouwen en lokaal controleren

```bash
docker build -t verbruiksvoorspelling .

docker run --name verbruik -p 8000:8000 \
  -v verbruik-opslag:/app/opslag \
  verbruiksvoorspelling
```

Open daarna <http://localhost:8000>.
De eerste start duurt langer, omdat de database gevuld en een model getraind wordt.
Database en model blijven bewaard in het volume.

Stoppen doe je met `docker stop verbruik`, opnieuw starten met `docker start -a verbruik`.

Heb je de code aangepast, verwijder dan eerst de oude container met `docker rm verbruik` en bouw opnieuw.

## Starten zonder Docker

Je hebt Python 3.15 nodig.
Op een Mac heeft XGBoost ook `libomp` nodig (`brew install libomp`).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn src.api:app
```

Open daarna <http://localhost:8000>.
De toepassing staat online op <https://cloud-for-ai.vercel.app>.

## Online zetten

Lokaal en in Docker bewaart de toepassing alles in SQLite.
Online draait ze op Vercel en staat alles, ook het model, in een PostgreSQL-database bij Neon.

Vercel houdt geen programma draaiende en bewaart geen bestanden.
Daarom start een cronjob van Vercel de dagtaak via `/taken/dagtaak`.
Die staat twee keer in `vercel.json`, zodat er een tweede poging is als de eerste mislukt.
In de winter start ze tussen 09:00 en 10:00 en tussen 10:00 en 11:00 Belgische tijd, in de zomer telkens een uur later.

Vercel heeft twee omgevingsvariabelen nodig:

| Variabele      | Waarde                                                         |
| :------------- | :------------------------------------------------------------- |
| `DATABASE_URL` | De connection string van Neon                                  |
| `CRON_SECRET`  | Een zelfgekozen geheim, zodat enkel Vercel de taak kan starten |

Zelf opzetten doe je in deze volgorde:

1. Maak een database aan bij Neon.
2. Vul ze vanaf je eigen computer (deze regels werken in zsh, de standaard op een Mac):

    ```bash
    read -rs "DATABASE_URL?Connection string: " && export DATABASE_URL
    python -m src.dagtaak
    unset DATABASE_URL
    ```

3. Importeer de repository in Vercel, stel de twee variabelen in en klik op Deploy.

Daarna zet elke `git push` de nieuwe versie vanzelf online.

## Endpoints

| Endpoint                              | Wat je krijgt                                          |
| :------------------------------------ | :----------------------------------------------------- |
| `/`                                   | Het dashboard                                          |
| `/docs`                               | De uitleg van de API, waar je elk endpoint kunt testen |
| `/health`                             | Of de toepassing klaar is, en hoe recent ze is         |
| `/voorspelling/{dag}`                 | De voorspelling voor elk kwartier van een dag          |
| `/historiek/{dag}`                    | Voorspeld en werkelijk verbruik van een dag            |
| `/historiek/maand/{jaar}/{maand}`     | Het gemiddelde verbruik per dag in een maand           |
| `/historiek/{dag}/export?formaat=csv` | Een dag downloaden als CSV (of `json`)                 |

`/` en `/docs` open je in de browser.
De andere kun je ook vanuit de terminal opvragen.
Een dag schrijf je als `JJJJ-MM-DD`.

```bash
# is de toepassing klaar?
curl http://localhost:8000/health

# de voorspelling voor een dag, meestal die van morgen
curl http://localhost:8000/voorspelling/2026-12-27

# voorspeld en werkelijk verbruik van een voorbije dag
curl http://localhost:8000/historiek/2026-12-24

# het gemiddelde verbruik per dag in december 2026
curl http://localhost:8000/historiek/maand/2026/12

# een dag bewaren als bestand (de aanhalingstekens zijn nodig voor het vraagteken)
curl -OJ "http://localhost:8000/historiek/2026-12-24/export?formaat=csv"
```

Lukt een voorspelling niet, dan krijg je een foutcode:

| Foutcode | Betekenis                                                                                   |
| -------: | :------------------------------------------------------------------------------------------ |
|      409 | De dag ligt te ver in het verleden om eerlijk te voorspellen met dit model                  |
|      422 | Geen geldige datum                                                                          |
|      503 | Er zijn te weinig metingen: de dag ligt te ver vooruit, of de gegevens zijn niet bijgewerkt |

## Onderdelen apart uitvoeren

| Commando                           | Wat het doet                                               |
| :--------------------------------- | :--------------------------------------------------------- |
| `python -m src.vullen`             | De database vullen met de CSV-bestanden                    |
| `python -m src.ophalen`            | Nieuwe metingen en prijzen ophalen                         |
| `python -m src.train`              | Een model trainen op alle metingen (of `--dag JJJJ-MM-DD`) |
| `python -m src.predict JJJJ-MM-DD` | Een dag voorspellen                                        |
| `python -m src.dagtaak`            | Alles van een dag: ophalen, voorspellen, kost              |
| `python -m src.historiek`          | De voorspellingen sinds 2019 opnieuw naspelen              |
| `python -m src.onbalans`           | De onbalanskost opnieuw berekenen                          |

Instellingen zoals het uur van de dagtaak of het aandeel van de leverancier staan in `configs/default.yaml`.

## Testen

`ruff` controleert of de code netjes geschreven is.
`pytest` controleert of de onderdelen doen wat ze moeten doen, onder andere:

- of de kenmerken geen metingen gebruiken die op dat moment nog niet gekend waren (data leakage)
- of de terugval werkt wanneer er metingen ontbreken
- of de onbalanskost juist berekend wordt
- of de endpoints het juiste antwoord en de juiste foutcodes geven

```bash
ruff check .
pytest
```

GitHub Actions voert beide controles uit bij elke push.

## Mappenstructuur

| Map         | Inhoud                                            |
| :---------- | :------------------------------------------------ |
| `src/`      | De toepassing, met het dashboard in `src/static/` |
| `tests/`    | De testen                                         |
| `configs/`  | De instellingen                                   |
| `data/`     | De ruwe en verwerkte CSV-bestanden                |
| `opdracht/` | Projectvoorstel, notebook en rapporten            |

## Beperkingen

- De temperatuur zit niet in het model, omdat we geen temperatuurvoorspellingen hebben.
- De schoolvakanties zitten niet in het model, omdat ze de onbalanskost niet duidelijk doen dalen.
- We voorspellen enkel het verbruik, niet wat de leverancier zelf opwekt. Dat kan in een volgende versie, als die cijfers beschikbaar zijn.
- De onbalanskost veronderstelt dat de klanten van de leverancier zich gedragen als heel België.

## Onderbouwing

| Deel               | Bestand                                                            |
| :----------------- | :----------------------------------------------------------------- |
| 1. Projectvoorstel | [opdracht/01_projectvoorstel.md](opdracht/01_projectvoorstel.md)   |
| 2. Verkenning      | [opdracht/02_01_verkenning.ipynb](opdracht/02_01_verkenning.ipynb) |
| 2. Oplossing       | [opdracht/02_02_oplossing.md](opdracht/02_02_oplossing.md)         |
| 3. Deployment      | [opdracht/03_deployment.md](opdracht/03_deployment.md)             |

## Gegevens

- [Elia Open Data](https://opendata.elia.be/): verbruik en onbalansprijzen
- [Ember](https://ember-energy.org/data/european-wholesale-electricity-price-data): day-aheadprijzen
- [KMI Open Data](https://opendata.meteo.be): temperatuur, enkel gebruikt in het notebook

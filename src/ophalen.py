"""Nieuwe gegevens ophalen bij Elia en Ember.

Gebruik: python -m src.ophalen

We halen enkel op wat sinds de vorige keer is bijgekomen, met enkele dagen
overlap. Elia publiceert eerst voorlopige cijfers en verbetert die later. Door de
overlap vervangen de verbeterde cijfers de voorlopige.

De csv-bestanden blijven zoals ze zijn: alles komt in de database terecht.
"""

import io
import json
import logging
import zipfile
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd
from pandera.errors import SchemaError
from sqlalchemy import Engine, Table

from src import database
from src.config import laad_config, stel_logging_in
from src.data import lees_dagvooruitprijzen, maak_verbruiksreeks
from src.schema import VERBRUIK
from src.vullen import open_database

logger = logging.getLogger(__name__)

# De datasets van Elia. Het verbruik staat in twee datasets: de ene bevat de hele
# geschiedenis maar loopt enkele uren achter, de andere bevat enkel vandaag.
ELIA_VERBRUIK_HISTORIEK = "ods001"
ELIA_VERBRUIK_VANDAAG = "ods002"
ELIA_ONBALANSPRIJS = "ods134"

# Ember geeft één zip met een bestand per land. Dit is ook de bron van de day-ahead
# prijzen in data/raw, dus oude en nieuwe prijzen komen van dezelfde plaats.
EMBER_BESTAND = "Belgium.csv"


def haal_json(url: str, parameters: dict, wachttijd: int) -> list | dict:
    """Vraagt een adres op en geeft het JSON-antwoord terug."""
    # de wachttijd voorkomt dat het programma blijft hangen als een bron niet antwoordt
    with urlopen(f"{url}?{urlencode(parameters)}", timeout=wachttijd) as antwoord:
        return json.load(antwoord)


def haal_bestand(url: str, wachttijd: int) -> bytes:
    """Downloadt een bestand en houdt het in het geheugen."""
    with urlopen(url, timeout=wachttijd) as antwoord:
        return antwoord.read()


def haal_elia(
    dataset: str, veld: str, vanaf: pd.Timestamp, instellingen: dict
) -> pd.DataFrame:
    """Haalt één veld op uit een dataset van Elia, vanaf een bepaalde dag."""
    parameters = {
        "select": f"datetime,{veld}",
        "where": f"datetime >= '{vanaf:%Y-%m-%d}' and {veld} is not null",
        "order_by": "datetime",
    }
    url = f"{instellingen['elia']}/{dataset}/exports/json"
    rijen = haal_json(url, parameters, instellingen["wachttijd"])
    return pd.DataFrame(rijen, columns=["datetime", veld])


def haal_verbruik_uit(
    dataset: str, veld: str, vanaf: pd.Timestamp, instellingen: dict, tijdzone: str
) -> pd.Series:
    """Haalt het verbruik op uit één dataset, en controleert het."""
    data = haal_elia(dataset, veld, vanaf, instellingen)
    # net na middernacht heeft de dataset van vandaag nog geen enkele meting
    if data.empty:
        leeg = pd.DatetimeIndex([], tz=tijdzone)
        return pd.Series(index=leeg, dtype=float, name="verbruik")
    # dezelfde kolomnamen als in het csv-bestand, zodat ook dezelfde controle geldt
    ruwe_data = data.rename(columns={"datetime": "Datetime", veld: "Total Load"})
    ruwe_data["Total Load"] = ruwe_data["Total Load"].astype(float)
    return maak_verbruiksreeks(VERBRUIK.validate(ruwe_data), tijdzone)


def haal_verbruik(vanaf: pd.Timestamp, instellingen: dict, tijdzone: str) -> pd.Series:
    """Het gemeten verbruik vanaf een bepaalde dag, tot de recentste meting."""
    historiek = haal_verbruik_uit(
        ELIA_VERBRUIK_HISTORIEK, "totalload", vanaf, instellingen, tijdzone
    )
    vandaag = haal_verbruik_uit(
        ELIA_VERBRUIK_VANDAAG, "measured", vanaf, instellingen, tijdzone
    )
    # staat een kwartier in beide, dan houden we de waarde uit de historiek
    return historiek.combine_first(vandaag).rename("verbruik")


def haal_onbalansprijzen(vanaf: pd.Timestamp, instellingen: dict) -> pd.DataFrame:
    """De onbalansprijzen van Elia, in euro per MWh."""
    data = haal_elia(ELIA_ONBALANSPRIJS, "imbalanceprice", vanaf, instellingen)
    prijs = data["imbalanceprice"].to_numpy(dtype=float)
    # sinds mei 2024 is er één prijs voor overschot en tekort
    return pd.DataFrame(
        {"overschot": prijs, "tekort": prijs},
        index=pd.to_datetime(data["datetime"], utc=True),
    )


def haal_dagvooruitprijzen(vanaf: pd.Timestamp, instellingen: dict) -> pd.Series:
    """De Belgische day-ahead prijs van Ember (licentie CC BY 4.0), per kwartier."""
    inhoud = haal_bestand(instellingen["ember"], instellingen["wachttijd"])
    # de zip openen zonder iets op de schijf te zetten
    with (
        zipfile.ZipFile(io.BytesIO(inhoud)) as archief,
        archief.open(EMBER_BESTAND) as bestand,
    ):
        # dezelfde functie als voor het bestand waarmee we de database vulden
        prijs = lees_dagvooruitprijzen(bestand)
    return prijs[vanaf:]


def haal_prijzen(
    vanaf: pd.Timestamp, instellingen: dict, tijdzone: str
) -> pd.DataFrame:
    """Onbalansprijs en day-ahead prijs samen, voor kwartieren die beide hebben."""
    onbalans = haal_onbalansprijzen(vanaf, instellingen)
    dagvooruit = haal_dagvooruitprijzen(vanaf, instellingen)
    return onbalans.join(dagvooruit, how="inner").tz_convert(tijdzone)


def begin_van_ophalen(engine: Engine, tabel: Table, overlap_dagen: int) -> pd.Timestamp:
    """Vanaf wanneer we ophalen: enkele dagen vóór het laatste bewaarde kwartier."""
    laatste = database.laatste_kwartier(engine, tabel)
    return laatste - pd.Timedelta(days=overlap_dagen)


def werk_verbruik_bij(engine: Engine, config: dict) -> None:
    """Haalt het nieuwe verbruik op en bewaart het."""
    instellingen = config["ophalen"]
    vanaf = begin_van_ophalen(engine, database.VERBRUIK, instellingen["overlap_dagen"])
    verbruik = haal_verbruik(vanaf, instellingen, config["data"]["tijdzone"])
    database.bewaar_verbruik(engine, verbruik)
    logger.info("Verbruik bijgewerkt tot %s", verbruik.index.max())


def werk_prijzen_bij(engine: Engine, config: dict) -> None:
    """Haalt de nieuwe prijzen op en bewaart ze."""
    instellingen = config["ophalen"]
    tijdzone = config["data"]["tijdzone"]
    vanaf = begin_van_ophalen(engine, database.PRIJZEN, instellingen["overlap_dagen"])
    prijzen = haal_prijzen(vanaf, instellingen, tijdzone)
    database.bewaar_prijzen(engine, prijzen)
    logger.info("Prijzen bijgewerkt tot %s", prijzen.index.max())


def haal_nieuwe_gegevens(engine: Engine, config: dict) -> list[str]:
    """Werkt verbruik en prijzen bij, en geeft terug wat niet gelukt is.

    Is een bron onbereikbaar, dan gaat de rest toch door. Door de overlap halen
    we het ontbrekende de volgende keer alsnog op.
    """
    mislukt = []
    for naam, werk_bij in (
        ("verbruik", werk_verbruik_bij),
        ("prijzen", werk_prijzen_bij),
    ):
        try:
            werk_bij(engine, config)
        # OSError: geen verbinding of een foutcode. De andere: een antwoord dat
        # er niet uitziet zoals verwacht.
        except (OSError, ValueError, KeyError, SchemaError, zipfile.BadZipFile):
            logger.exception("Ophalen van %s is mislukt", naam)
            mislukt.append(naam)
    return mislukt


def main() -> None:
    """Haalt alle nieuwe gegevens op."""
    stel_logging_in()
    config = laad_config()
    mislukt = haal_nieuwe_gegevens(open_database(config), config)
    if mislukt:
        raise SystemExit(f"Niet gelukt: {', '.join(mislukt)}")


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

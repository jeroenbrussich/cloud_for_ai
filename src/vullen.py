"""De database de eerste keer vullen met de csv-bestanden.

Gebruik: python -m src.vullen

Dit gebeurt vanzelf wanneer een ander onderdeel de database opent en een tabel
nog leeg is. Daarna is de database de enige bron: nieuwe gegevens komen daarin
terecht en de csv-bestanden blijven zoals ze waren.
"""

import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine

from src import database
from src.config import laad_config, projectpad, stel_logging_in
from src.data import lees_prijzen_csv, lees_verbruik_csv

logger = logging.getLogger(__name__)


def lees_historiek_csv(pad: Path, tijdzone: str) -> pd.DataFrame:
    """Leest de eerder berekende voorspellingen."""
    if not pad.exists():
        raise FileNotFoundError(f"De historiek ontbreekt: {pad}")
    historiek = pd.read_csv(pad, index_col="kwartier")
    historiek.index = pd.to_datetime(historiek.index, utc=True).tz_convert(tijdzone)
    return historiek


def lees_onbalanskost_csv(pad: Path) -> pd.Series:
    """Leest de eerder berekende onbalanskost per dag."""
    if not pad.exists():
        raise FileNotFoundError(f"De onbalanskost ontbreekt: {pad}")
    return pd.read_csv(pad, index_col="dag")["euro"]


def vul_lege_tabellen(engine: Engine, config: dict) -> None:
    """Vult elke tabel die nog leeg is. Een gevulde tabel raken we niet aan."""
    bestanden = config["data"]
    tijdzone = bestanden["tijdzone"]

    if database.is_leeg(engine, database.VERBRUIK):
        logger.info("Verbruik inladen")
        pad = projectpad(bestanden["verbruik"])
        database.bewaar_verbruik(engine, lees_verbruik_csv(pad, tijdzone))
    if database.is_leeg(engine, database.PRIJZEN):
        logger.info("Prijzen inladen")
        database.bewaar_prijzen(engine, lees_prijzen_csv(bestanden, tijdzone))
    if database.is_leeg(engine, database.HISTORIEK):
        logger.info("Historiek inladen")
        pad = projectpad(bestanden["historiek"])
        database.bewaar_historiek(engine, lees_historiek_csv(pad, tijdzone))
    if database.is_leeg(engine, database.ONBALANSKOST):
        logger.info("Onbalanskost inladen")
        pad = projectpad(bestanden["onbalanskost"])
        database.bewaar_onbalanskost(engine, lees_onbalanskost_csv(pad))


def open_database(config: dict) -> Engine:
    """Opent de database, en vult ze als dat nog niet gebeurd is.

    Dit is de functie die de andere bestanden gebruiken.
    """
    engine = database.maak_engine(database.database_url(config))
    vul_lege_tabellen(engine, config)
    return engine


def main() -> None:
    """Maakt de database klaar."""
    stel_logging_in()
    config = laad_config()
    engine = open_database(config)
    # engine.url toont het wachtwoord als ***, zodat het niet in de logs komt
    logger.info("Database klaar: %s", engine.url)


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

"""De onbalanskost per dag berekenen, voor het dashboard.

Gebruik: python -m src.onbalans (na python -m src.historiek)

De onbalanskost is wat de leverancier meer of minder betaalde dan met een
perfecte voorspelling. Kocht hij te weinig, dan betaalt hij het tekort aan de
onbalansprijs in plaats van aan de day-ahead prijs. Kocht hij te veel, dan krijgt
hij voor het overschot de onbalansprijs terug. Dat kan ook voordelig uitvallen,
en hangt dus niet enkel af van hoe goed de voorspelling was.

We bewaren het resultaat per dag in de database.
"""

import logging

import pandas as pd
from sqlalchemy import Engine

from src import database
from src.config import laad_config, stel_logging_in
from src.vullen import open_database

logger = logging.getLogger(__name__)

KWARTIEREN_PER_UUR = 4


def bereken_onbalanskost(
    gekocht: pd.Series, verbruik: pd.Series, prijzen: pd.DataFrame, aandeel: float
) -> pd.Series:
    """De onbalanskost per kwartier in euro, voor het aandeel van de leverancier.

    Het resultaat is leeg voor kwartieren zonder meting of zonder prijs.
    """
    prijs = prijzen.reindex(gekocht.index)
    verschil = verbruik.reindex(gekocht.index) - gekocht
    # clip(lower=0) maakt van negatieve waarden nul: een kwartier heeft ofwel een
    # tekort, ofwel een overschot, nooit allebei
    tekort = verschil.clip(lower=0)
    overschot = (-verschil).clip(lower=0)
    kost_per_uur = tekort * (prijs["tekort"] - prijs["dagvooruit"]) + overschot * (
        prijs["dagvooruit"] - prijs["overschot"]
    )
    # een vermogen van 1 MW is op een kwartier 0,25 MWh
    return kost_per_uur / KWARTIEREN_PER_UUR * aandeel


def tel_op_per_dag(kost: pd.Series) -> pd.Series:
    """De som per dag. Een dag met ontbrekende kwartieren laten we weg."""
    dagen = kost.index.strftime("%Y-%m-%d")
    # skipna=False: één leeg kwartier maakt de hele dag leeg, dropna gooit ze weg
    per_dag = kost.groupby(dagen).agg(lambda dag: dag.sum(skipna=False))
    return per_dag.dropna().round(2).rename("euro")


def werk_onbalanskost_bij(engine: Engine, config: dict) -> None:
    """Berekent de onbalanskost voor alle dagen in de historiek en bewaart ze."""
    tijdzone = config["data"]["tijdzone"]
    historiek = database.laad_historiek(engine, tijdzone)
    verbruik = database.laad_verbruik(engine, tijdzone)
    prijzen = database.laad_prijzen(engine, tijdzone)
    kost = bereken_onbalanskost(
        historiek["voorspeld"], verbruik, prijzen, config["voorspelling"]["aandeel"]
    )

    kost_per_dag = tel_op_per_dag(kost)
    database.bewaar_onbalanskost(engine, kost_per_dag)
    logger.info("Onbalanskost bewaard: %d dagen", len(kost_per_dag))


def main() -> None:
    """Berekent de onbalanskost voor alle dagen in de historiek."""
    stel_logging_in()
    config = laad_config()
    werk_onbalanskost_bij(open_database(config), config)


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

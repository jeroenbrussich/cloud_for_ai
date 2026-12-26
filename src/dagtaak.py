"""De dagtaak: alles wat elke dag moet gebeuren.

Gebruik: python -m src.dagtaak

De stappen, in volgorde (zie voer_uit):
1. nieuwe metingen en prijzen ophalen
2. de ontbrekende dagen voorspellen, tot en met morgen
3. de onbalanskost bijwerken

Elke week hoort een nieuw model. Dat trainen gebeurt vanzelf bij stap 2, zodra we
een dag voorspellen van een week waarvoor nog geen model is.

Stond de toepassing een tijd uit, dan voorspellen we de gemiste dagen alsnog, elk
met enkel wat toen gekend was. Wanneer de dagtaak start, bepaalt planner.py.
"""

import logging

import pandas as pd
from sqlalchemy import Engine

from src import database
from src.config import laad_config, stel_logging_in
from src.historiek import verdeel_in_weken, voorspel_week
from src.model import GetraindModel, bewaar_model, laad_model
from src.onbalans import werk_onbalanskost_bij
from src.ophalen import haal_nieuwe_gegevens
from src.predict import Methode, OnvoldoendeDataError
from src.train import train_model
from src.vullen import open_database

logger = logging.getLogger(__name__)


def op_tijdstip(dag: pd.Timestamp, tijd: str) -> pd.Timestamp:
    """Een uur uit de config, zoals "08:45", op de dag van `dag`."""
    uur, minuut = map(int, tijd.split(":"))
    return dag.replace(hour=uur, minute=minuut, second=0, microsecond=0, nanosecond=0)


def doeldag(nu: pd.Timestamp, om: str) -> pd.Timestamp:
    """De laatste dag die op dit moment voorspeld moet zijn.

    Vanaf het uur van de dagtaak is dat morgen. Daarvoor zijn de metingen van
    vanochtend er nog niet, en is het vandaag.
    """
    vandaag = nu.normalize()
    return vandaag + pd.DateOffset(days=1) if nu >= op_tijdstip(nu, om) else vandaag


def begin_van_modelweek(dag: pd.Timestamp) -> pd.Timestamp:
    """De eerste dag van de week waarin `dag` valt.

    Dezelfde weken als in historiek.py: elk jaar begint opnieuw op 1 januari.
    """
    return dag - pd.DateOffset(days=(dag.day_of_year - 1) % 7)


def eerste_te_voorspellen_dag(historiek: pd.DataFrame) -> pd.Timestamp:
    """De dag na de laatste dag die het model voorspeld heeft.

    Dagen met een terugval daarna berekenen we opnieuw: misschien zijn de
    metingen die toen ontbraken er intussen wel.
    """
    met_model = historiek[historiek["methode"] == Methode.MODEL]
    return met_model.index.max().normalize() + pd.DateOffset(days=1)


def model_voor_week(
    engine: Engine, verbruik: pd.Series, week_begin: pd.Timestamp, config: dict
) -> GetraindModel:
    """Het model van een week. Is dat er nog niet, dan trainen en bewaren we het."""
    heeft_model = database.laad_modelbestand(engine) is not None
    vorig = laad_model(engine) if heeft_model else None
    # een model voor deze week leerde uit alles tot twee dagen vóór de week
    if vorig and vorig.getraind_tot == week_begin - pd.DateOffset(days=2):
        return vorig

    logger.info("Model trainen voor de week van %s", week_begin.date())
    try:
        model = train_model(verbruik, week_begin, config)
    except ValueError:
        # het nieuwe model is niet goed genoeg: liever het vorige dan geen
        if vorig is None:
            raise
        logger.exception("Geen nieuw model, we houden het vorige")
        return vorig
    bewaar_model(model, engine)
    return model


def vul_historiek_aan(
    engine: Engine, verbruik: pd.Series, tot: pd.Timestamp, config: dict
) -> None:
    """Voorspelt de ontbrekende dagen tot en met `tot`, week per week."""
    historiek = database.laad_historiek(engine, config["data"]["tijdzone"])
    for dagen in verdeel_in_weken(eerste_te_voorspellen_dag(historiek), tot):
        week_begin = begin_van_modelweek(dagen[0])
        model = model_voor_week(engine, verbruik, week_begin, config)
        try:
            nieuw = voorspel_week(model, verbruik, dagen, config)
        except OnvoldoendeDataError as fout:
            # te lang geen metingen: verder kan het niet, een volgende keer misschien
            logger.warning("Voorspellen gestopt: %s", fout)
            return
        database.bewaar_historiek(engine, nieuw)
        logger.info("Voorspeld tot en met %s", dagen[-1].date())


def is_voorspeld_met_model(engine: Engine, dag: pd.Timestamp, tijdzone: str) -> bool:
    """Zegt of een dag een voorspelling van het model heeft, en geen terugval."""
    historiek = database.laad_historiek(engine, tijdzone)
    van_die_dag = historiek[historiek.index.normalize() == dag]
    return not van_die_dag.empty and (van_die_dag["methode"] == Methode.MODEL).all()


def voer_uit(config: dict, nu: pd.Timestamp | None = None) -> bool:
    """Voert de dagtaak uit.

    Geeft terug of de laatste dag met het model voorspeld is. Is dat niet zo, dan
    loont het om wat later opnieuw te proberen.
    """
    tijdzone = config["data"]["tijdzone"]
    nu = nu or pd.Timestamp.now(tz=tijdzone)
    engine = open_database(config)

    # lukt het ophalen niet, dan werken we verder met wat we hebben
    haal_nieuwe_gegevens(engine, config)

    verbruik = database.laad_verbruik(engine, tijdzone)
    tot = doeldag(nu, config["dagtaak"]["om"])
    vul_historiek_aan(engine, verbruik, tot, config)
    werk_onbalanskost_bij(engine, config)
    return is_voorspeld_met_model(engine, tot, tijdzone)


def main() -> None:
    """Voert de dagtaak één keer uit."""
    stel_logging_in()
    if not voer_uit(laad_config()):
        raise SystemExit("De laatste dag is nog niet met het model voorspeld")


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

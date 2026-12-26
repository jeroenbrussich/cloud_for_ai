"""Een dag voorspellen.

Gebruik: python -m src.predict JJJJ-MM-DD

De stappen, in volgorde (zie voorspel_dag):
1. controleren of het model deze dag mag voorspellen
2. de metingen wegknippen die op dat moment nog niet gekend zijn
3. de kenmerken berekenen
4. voorspellen met het model, of terugvallen als er metingen ontbreken
"""

import argparse
import logging
from dataclasses import dataclass
from enum import StrEnum

import pandas as pd

from src import database
from src.config import laad_config, projectpad, stel_logging_in
from src.data import begin_van_dag, verbruik_gekend_voor
from src.kenmerken import (
    UREN_PER_WEEK,
    kwartieren_van_dag,
    maak_kenmerken,
    verbruik_eerder,
)
from src.model import GetraindModel, laad_model
from src.vullen import open_database

logger = logging.getLogger(__name__)


# Eigen soorten fouten, zodat de API ze kan herkennen en voor elk een andere
# foutcode kan teruggeven.
class DagAlGekendError(ValueError):
    """Het model heeft uit de gevraagde dag geleerd of kent te recente metingen."""


class OnvoldoendeDataError(ValueError):
    """Er zijn te weinig metingen, ook voor de eenvoudigere voorspelling."""


class Methode(StrEnum):
    """Hoe een voorspelling tot stand kwam.

    De inkoper ziet dit bij elke voorspelling, zodat een terugval nooit
    ongemerkt gebeurt.
    """

    MODEL = "model"
    TERUGVAL = "terugval"


@dataclass(frozen=True)
class Dagvoorspelling:
    """Het voorspelde verbruik per kwartier in MW, en de gebruikte methode."""

    verbruik: pd.Series
    methode: Methode


def controleer_dag(model: GetraindModel, dag: pd.Timestamp, dagen_geldig: int) -> None:
    """Weigert een dag die het model al kent en waarschuwt voor een verouderd model.

    Een dag voorspellen waaruit het model geleerd heeft, is data leakage: het
    resultaat lijkt dan beter dan het is. Een verouderd model weigeren we niet,
    want een iets minder goede voorspelling is beter dan geen.
    """
    # 21 november is de laatste geleerde dag, 22 november is de dag waarop we
    # voorspellen, dus 23 november is de eerste dag die we mogen voorspellen
    eerste_dag = model.getraind_tot + pd.DateOffset(days=2)
    if dag < eerste_dag:
        raise DagAlGekendError(
            f"Dit model kan pas voorspellen vanaf {eerste_dag.date()}, "
            f"want het leerde uit data tot en met {model.getraind_tot.date()}"
        )
    if dag >= eerste_dag + pd.DateOffset(days=dagen_geldig):
        logger.warning(
            "Het model is verouderd: het leerde uit data tot en met %s",
            model.getraind_tot.date(),
        )


def voorspel_terugval(gekend: pd.Series, kwartieren: pd.DatetimeIndex) -> pd.Series:
    """Neemt het verbruik van een week eerder over, of van twee weken eerder.

    Dit is de oude methode van de leverancier. Ze is minder nauwkeurig, maar heeft
    geen metingen van de laatste dagen nodig.
    """
    een_week = verbruik_eerder(gekend, kwartieren, UREN_PER_WEEK)
    twee_weken = verbruik_eerder(gekend, kwartieren, 2 * UREN_PER_WEEK)
    # enkel de kwartieren die leeg zijn, vullen we met de waarde van twee weken eerder
    voorspeld = een_week.fillna(twee_weken)
    if voorspeld.isna().any():
        raise OnvoldoendeDataError(
            f"Geen metingen van de voorbije twee weken voor {kwartieren[0].date()}"
        )
    return voorspeld


def voorspel_dag(
    model: GetraindModel, verbruik: pd.Series, dag: pd.Timestamp, config: dict
) -> Dagvoorspelling:
    """Voorspelt alle kwartieren van een dag, met enkel wat de dag ervoor gekend is.

    Ontbreekt een meting die het model nodig heeft, dan gebruiken we voor de
    hele dag de terugval. XGBoost zou anders stilzwijgend met gaten rekenen.
    """
    instellingen = config["voorspelling"]
    controleer_dag(model, dag, instellingen["dagen_geldig"])

    gekend = verbruik_gekend_voor(verbruik, dag, instellingen["uur"])
    kwartieren = kwartieren_van_dag(dag)
    kenmerken = maak_kenmerken(gekend, kwartieren, instellingen["uur"])

    # één leeg vakje in de hele tabel volstaat om terug te vallen
    if kenmerken.isna().any(axis=None):
        logger.warning("Metingen ontbreken voor %s, we vallen terug", dag.date())
        return Dagvoorspelling(voorspel_terugval(gekend, kwartieren), Methode.TERUGVAL)

    voorspeld = pd.Series(model.regressor.predict(kenmerken), index=kwartieren)
    return Dagvoorspelling(voorspeld, Methode.MODEL)


def lees_argumenten() -> argparse.Namespace:
    """Leest de opties van de opdrachtregel."""
    parser = argparse.ArgumentParser(description="Voorspelt het verbruik van een dag.")
    parser.add_argument("dag", help="de dag om te voorspellen, als JJJJ-MM-DD")
    return parser.parse_args()


def main() -> None:
    """Voorspelt een dag en schrijft het resultaat als csv naar de console."""
    stel_logging_in()
    argumenten = lees_argumenten()
    config = laad_config()
    tijdzone = config["data"]["tijdzone"]

    model = laad_model(projectpad(config["model"]["pad"]))
    verbruik = database.laad_verbruik(open_database(config), tijdzone)
    voorspelling = voorspel_dag(
        model, verbruik, begin_van_dag(argumenten.dag, tijdzone), config
    )
    logger.info("Gebruikte methode: %s", voorspelling.methode)
    print(
        voorspelling.verbruik.round(1).to_csv(
            header=["verbruik_mw"], index_label="kwartier"
        )
    )


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

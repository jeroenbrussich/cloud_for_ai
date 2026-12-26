"""De voorspellingen uit het verleden naspelen, voor het dashboard.

Gebruik: python -m src.historiek

Het huidige model kent het verleden al en kan het dus niet eerlijk voorspellen.
Daarom doen we alsof het systeem al sinds 2019 draait: voor elke week trainen we
een model op wat toen gekend was, en voorspellen we daarmee de zeven dagen erna.
Dat zijn een paar honderd modellen, dus we doen het één keer en bewaren het
resultaat.
"""

import logging
from pathlib import Path

import pandas as pd

from src.config import laad_config, projectpad, stel_logging_in
from src.data import begin_van_dag, laad_verbruik
from src.kenmerken import maak_kenmerken
from src.model import GetraindModel, maak_regressor
from src.predict import voorspel_dag
from src.train import kies_aantal_bomen, volgende_dag

logger = logging.getLogger(__name__)

# Voor één dag kijken we hoogstens twee weken terug. Met drie weken metingen in
# plaats van tien jaar gaat het naspelen veel sneller.
METINGEN_PER_DAG = pd.DateOffset(weeks=3)


def verdeel_in_weken(
    begin: pd.Timestamp, einde: pd.Timestamp
) -> list[pd.DatetimeIndex]:
    """Verdeelt een periode in groepen van zeven dagen, `einde` inbegrepen.

    Elk jaar begint opnieuw op 1 januari, zoals in het notebook. De laatste groep
    van een jaar telt daardoor maar één of twee dagen.
    """
    dagen = pd.date_range(begin, einde, freq="D")
    week_van_het_jaar = (dagen.day_of_year - 1) // 7
    groepen = dagen.to_series().groupby([dagen.year, week_van_het_jaar])
    return [pd.DatetimeIndex(groep) for _, groep in groepen]


def train_voor_week(
    kenmerken: pd.DataFrame,
    verbruik: pd.Series,
    eerste_dag: pd.Timestamp,
    keuze_bomen: tuple[int, float],
    instellingen: dict,
) -> GetraindModel:
    """Traint het model dat op dat moment in gebruik zou zijn geweest."""
    # dezelfde grens als in train.py: de dag vóór `eerste_dag` is nog bezig
    gekend = kenmerken[kenmerken.index < eerste_dag - pd.DateOffset(days=1)]
    aantal_bomen, controle_mape = keuze_bomen
    regressor = maak_regressor(instellingen, aantal_bomen)
    regressor.fit(gekend, verbruik.loc[gekend.index])
    return GetraindModel(
        regressor=regressor,
        getraind_tot=gekend.index.max().normalize(),
        aantal_bomen=aantal_bomen,
        controle_mape=controle_mape,
    )


def voorspel_week(
    model: GetraindModel, verbruik: pd.Series, dagen: pd.DatetimeIndex, config: dict
) -> pd.DataFrame:
    """Voorspelt de dagen van een week, met één rij per kwartier."""
    delen = []
    for dag in dagen:
        recent = verbruik[dag - METINGEN_PER_DAG : dag]
        resultaat = voorspel_dag(model, recent, dag, config)
        delen.append(
            pd.DataFrame(
                {
                    # XGBoost rekent met minder cijfers na de komma; als gewone float
                    # blijft 8504,6 na het afronden ook echt 8504,6
                    "voorspeld": resultaat.verbruik.astype(float).round(1),
                    "methode": str(resultaat.methode),
                    "model_getraind_tot": str(model.getraind_tot.date()),
                }
            )
        )
    return pd.concat(delen)


def bereken_historiek(
    verbruik: pd.Series, begin: pd.Timestamp, einde: pd.Timestamp, config: dict
) -> pd.DataFrame:
    """Speelt alle weken van `begin` tot en met `einde` na."""
    # De kenmerken kijken enkel terug in de tijd. We mogen ze dus één keer voor
    # alle kwartieren berekenen, en daarna per week afknippen.
    kenmerken = maak_kenmerken(
        verbruik, verbruik.index, config["voorspelling"]["uur"]
    ).dropna()
    # het aantal bomen hangt enkel af van het voorbije jaar: één keuze per jaar
    keuze_per_jaar = {}

    weken = []
    for dagen in verdeel_in_weken(begin, einde):
        jaar = dagen[0].year
        if jaar not in keuze_per_jaar:
            logger.info("We spelen %d na", jaar)
            eerdere_jaren = kenmerken[kenmerken.index.year < jaar]
            keuze_per_jaar[jaar] = kies_aantal_bomen(
                eerdere_jaren,
                verbruik.loc[eerdere_jaren.index],
                jaar - 1,
                config["model"],
            )
        model = train_voor_week(
            kenmerken, verbruik, dagen[0], keuze_per_jaar[jaar], config["model"]
        )
        weken.append(voorspel_week(model, verbruik, dagen, config))
    return pd.concat(weken)


def bewaar_historiek(historiek: pd.DataFrame, pad: Path) -> None:
    """Schrijft de historiek weg als gecomprimeerde csv, met tijdstippen in UTC."""
    pad.parent.mkdir(parents=True, exist_ok=True)
    historiek.tz_convert("UTC").to_csv(pad, index_label="kwartier")


def laad_historiek(pad: Path, tijdzone: str) -> pd.DataFrame:
    """Leest de historiek terug, met de kwartieren in Belgische tijd als index."""
    if not pad.exists():
        raise FileNotFoundError(
            f"Er is nog geen historiek: {pad}. Voer eerst uit: python -m src.historiek"
        )
    historiek = pd.read_csv(pad, index_col="kwartier")
    historiek.index = pd.to_datetime(historiek.index, utc=True).tz_convert(tijdzone)
    return historiek


def main() -> None:
    """Berekent de historiek tot en met de dag na de laatste meting."""
    stel_logging_in()
    config = laad_config()
    tijdzone = config["data"]["tijdzone"]

    verbruik = laad_verbruik(projectpad(config["data"]["verbruik"]), tijdzone)
    begin = begin_van_dag(config["historiek"]["begin"], tijdzone)
    historiek = bereken_historiek(verbruik, begin, volgende_dag(verbruik), config)

    pad = projectpad(config["data"]["historiek"])
    bewaar_historiek(historiek, pad)
    logger.info("Historiek bewaard in %s: %d kwartieren", pad, len(historiek))


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

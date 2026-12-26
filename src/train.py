"""Het model trainen.

Gebruik: python -m src.train [--dag JJJJ-MM-DD]

De stappen, in volgorde (zie train_model):
1. de volledige dagen selecteren die op dat moment gekend zijn
2. het aantal bomen kiezen op het voorbije jaar
3. controleren of het model goed genoeg is
4. het eindmodel trainen op alle geselecteerde dagen
"""

import argparse
import logging

import pandas as pd

from src import database
from src.config import laad_config, projectpad, stel_logging_in
from src.data import begin_van_dag
from src.kenmerken import maak_kenmerken
from src.model import GetraindModel, bewaar_model, maak_regressor
from src.vullen import open_database

# elk bestand heeft een eigen logger, zodat je in de log ziet waar iets gebeurde
logger = logging.getLogger(__name__)


def volgende_dag(verbruik: pd.Series) -> pd.Timestamp:
    """De eerste dag die we na de recentste meting kunnen voorspellen."""
    return verbruik.index.max().normalize() + pd.DateOffset(days=1)


def selecteer_trainingsdata(
    verbruik: pd.Series, eerste_dag: pd.Timestamp, uur: int
) -> tuple[pd.DataFrame, pd.Series]:
    """Kenmerken en verbruik van alle volledige dagen die gekend zijn.

    We voorspellen `eerste_dag` de dag ervoor. Die dag zelf is dan nog niet
    voorbij, dus de training stopt nog een dag vroeger.

    Voorbeeld: om vanaf 23 november te voorspellen, leren we uit alles tot en met
    21 november.
    """
    gekend = verbruik[verbruik.index < eerste_dag - pd.DateOffset(days=1)]
    # dropna: een kwartier waarvoor een kenmerk ontbreekt, gebruiken we niet
    kenmerken = maak_kenmerken(gekend, gekend.index, uur).dropna()
    # het doel is wat het model moet leren voorspellen: het gemeten verbruik
    return kenmerken, gekend.loc[kenmerken.index]


def kies_aantal_bomen(
    kenmerken: pd.DataFrame, doel: pd.Series, controlejaar: int, instellingen: dict
) -> tuple[int, float]:
    """Kiest het aantal bomen met de kleinste fout op het controlejaar.

    Te weinig bomen maken het model te grof, met te veel leert het de oude jaren
    vanbuiten. Daarom trainen we een proefmodel op de jaren vóór het controlejaar,
    en kijken we bij hoeveel bomen het dat ongeziene jaar het best voorspelt.

    Geeft het aantal bomen terug, en de fout als MAPE in procent.
    """
    # een lijst van waar en onwaar: hoort dit kwartier bij de training of controle?
    training = kenmerken.index.year < controlejaar
    controle = kenmerken.index.year == controlejaar
    if not training.any() or not controle.any():
        raise ValueError(f"Te weinig data om {controlejaar} als controlejaar te nemen")

    proef = maak_regressor(
        instellingen, instellingen["max_bomen"], instellingen["stop_na"]
    )
    proef.fit(
        kenmerken[training],
        doel[training],
        eval_set=[(kenmerken[controle], doel[controle])],  # hierop meten we de fout
        verbose=False,
    )
    # XGBoost telt vanaf 0 en geeft de MAPE als breuk: 0,03 is 3 %
    return proef.best_iteration + 1, float(proef.best_score) * 100


def controleer_kwaliteit(controle_mape: float, maximum_mape: float) -> None:
    """Weigert een model dat te ver naast het werkelijke verbruik zit.

    De fout stopt het programma vóór het model bewaard wordt. Het vorige model
    blijft dan gewoon in gebruik.
    """
    if controle_mape > maximum_mape:
        raise ValueError(
            f"MAPE van {controle_mape:.2f} % is hoger dan "
            f"het maximum van {maximum_mape:.2f} %"
        )


def train_model(
    verbruik: pd.Series, eerste_dag: pd.Timestamp, config: dict
) -> GetraindModel:
    """Traint het model waarmee we vanaf `eerste_dag` voorspellen.

    Deze functie brengt de stappen hierboven samen.
    """
    instellingen = config["model"]
    kenmerken, doel = selecteer_trainingsdata(
        verbruik, eerste_dag, config["voorspelling"]["uur"]
    )
    aantal_bomen, controle_mape = kies_aantal_bomen(
        kenmerken, doel, eerste_dag.year - 1, instellingen
    )
    controleer_kwaliteit(controle_mape, instellingen["maximum_mape"])

    # Het proefmodel leerde niet uit het controlejaar. Nu het aantal bomen vastligt,
    # trainen we opnieuw op alle dagen, ook de recentste.
    regressor = maak_regressor(instellingen, aantal_bomen)
    regressor.fit(kenmerken, doel)
    return GetraindModel(
        regressor=regressor,
        getraind_tot=kenmerken.index.max().normalize(),
        aantal_bomen=aantal_bomen,
        controle_mape=controle_mape,
    )


def lees_argumenten() -> argparse.Namespace:
    """Leest de opties van de opdrachtregel."""
    parser = argparse.ArgumentParser(description="Traint het voorspelmodel.")
    parser.add_argument(
        "--dag",
        help="eerste dag om te voorspellen (standaard: de dag na de laatste meting)",
    )
    return parser.parse_args()


def main() -> None:
    """Traint het model op de metingen uit de database en schrijft het weg.

    Hier gebeurt alles wat met bestanden en de opdrachtregel te maken heeft. De
    functies hierboven krijgen hun data als argument, zodat we ze kunnen testen
    zonder het Elia-bestand.
    """
    stel_logging_in()
    argumenten = lees_argumenten()
    config = laad_config()
    tijdzone = config["data"]["tijdzone"]

    verbruik = database.laad_verbruik(open_database(config), tijdzone)
    eerste_dag = (
        begin_van_dag(argumenten.dag, tijdzone)
        if argumenten.dag
        else volgende_dag(verbruik)
    )
    model = train_model(verbruik, eerste_dag, config)
    pad = projectpad(config["model"]["pad"])
    bewaar_model(model, pad)
    logger.info(
        "Model bewaard in %s: getraind tot en met %s, %d bomen, MAPE %.2f %%",
        pad,
        model.getraind_tot.date(),
        model.aantal_bomen,
        model.controle_mape,
    )


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

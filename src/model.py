"""Het model maken, bewaren en laden.

Trainen en voorspellen zijn twee aparte programma's. Het modelbestand is de
schakel ertussen: train.py schrijft het weg, predict.py en api.py lezen het in.
"""

from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd
from xgboost import XGBRegressor


# frozen=True: na het trainen kan niemand deze gegevens nog per ongeluk wijzigen
@dataclass(frozen=True)
class GetraindModel:
    """Een getraind model en de gegevens waarmee het tot stand kwam.

    We bewaren die samen, omdat we bij het voorspellen moeten weten tot welke dag
    het model geleerd heeft.
    """

    regressor: XGBRegressor
    getraind_tot: pd.Timestamp  # laatste dag in de trainingsdata
    aantal_bomen: int
    controle_mape: float  # in %, op het controlejaar


def maak_regressor(
    instellingen: dict, aantal_bomen: int, stop_na: int | None = None
) -> XGBRegressor:
    """Maakt een ongetraind XGBoost-model met de instellingen uit de config.

    Een regressor voorspelt een getal, hier het verbruik in MW. Met `stop_na`
    stopt het trainen zodra de fout zoveel bomen lang niet meer daalt. Dat
    gebruiken we enkel om het aantal bomen te kiezen.
    """
    return XGBRegressor(
        n_estimators=aantal_bomen,
        learning_rate=instellingen["leersnelheid"],
        max_depth=instellingen["diepte"],
        eval_metric="mape",
        early_stopping_rounds=stop_na,
        random_state=instellingen["seed"],  # zelfde data geeft zelfde model
        n_jobs=-1,  # alle processorkernen gebruiken
    )


def bewaar_model(model: GetraindModel, pad: Path) -> None:
    """Schrijft het model weg en maakt de map aan als die nog niet bestaat.

    Een vorig model op dezelfde plaats wordt overschreven.
    """
    pad.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, pad)


def laad_model(pad: Path) -> GetraindModel:
    """Laadt een eerder getraind model."""
    if not pad.exists():
        raise FileNotFoundError(
            f"Er is nog geen model: {pad}. Voer eerst uit: python -m src.train"
        )
    return joblib.load(pad)

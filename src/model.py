"""Het model maken, bewaren en laden.

Trainen en voorspellen zijn twee aparte programma's. Het bewaarde model is de
schakel ertussen: train.py schrijft het weg, predict.py en api.py lezen het in.
Het staat in de database, omdat een platform als Vercel geen bestanden bewaart.
"""

from dataclasses import dataclass
from io import BytesIO

import joblib
import pandas as pd
from sqlalchemy import Engine
from xgboost import XGBRegressor

from src import database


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


def bewaar_model(model: GetraindModel, engine: Engine) -> None:
    """Schrijft het model naar de database. Een vorig model wordt overschreven."""
    buffer = BytesIO()  # een bestand in het geheugen
    joblib.dump(model, buffer)
    database.bewaar_modelbestand(engine, buffer.getvalue())


def laad_model(engine: Engine) -> GetraindModel:
    """Laadt een eerder getraind model."""
    inhoud = database.laad_modelbestand(engine)
    if inhoud is None:
        raise FileNotFoundError(
            "Er is nog geen model. Voer eerst uit: python -m src.train"
        )
    # joblib voert bij het laden code uit: enkel een eigen database vertrouwen
    return joblib.load(BytesIO(inhoud))

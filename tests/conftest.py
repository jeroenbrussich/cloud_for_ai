"""Kunstmatige data en een klein model: de tests hebben het Elia-bestand niet nodig."""

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src import api
from src.config import laad_config
from src.historiek import bereken_historiek
from src.train import train_model

TIJDZONE = "Europe/Brussels"


@pytest.fixture(scope="session")
def eerste_dag() -> pd.Timestamp:
    return pd.Timestamp("2025-01-10", tz=TIJDZONE)


@pytest.fixture(scope="session")
def config() -> dict:
    config = laad_config()
    config["model"] |= {"max_bomen": 40, "stop_na": 5}
    return config


@pytest.fixture(scope="session")
def verbruik() -> pd.Series:
    """Twee jaar verbruik met een dagritme, een weekritme en wat ruis."""
    index = pd.date_range(
        "2023-01-01", "2025-01-20", freq="15min", tz=TIJDZONE, inclusive="left"
    )
    ruis = np.random.default_rng(seed=0).normal(0, 100, len(index))
    dagritme = 1_500 * np.sin((index.hour - 6) / 24 * 2 * np.pi)
    weekend = np.where(index.day_of_week >= 5, -1_000, 0)
    return pd.Series(9_500 + dagritme + weekend + ruis, index=index, name="verbruik")


@pytest.fixture(scope="session")
def model(verbruik, eerste_dag, config):
    return train_model(verbruik, eerste_dag, config)


@pytest.fixture(scope="session")
def historiek(verbruik, config) -> pd.DataFrame:
    """Van 1 januari tot en met 20 januari, de dag na de laatste meting."""
    begin = pd.Timestamp("2025-01-01", tz=TIJDZONE)
    einde = pd.Timestamp("2025-01-20", tz=TIJDZONE)
    return bereken_historiek(verbruik, begin, einde, config)


@pytest.fixture
def client(monkeypatch, model, verbruik, historiek, config):
    """Een client voor de API, met kunstmatige data in plaats van bestanden."""
    monkeypatch.setattr(api, "laad_config", lambda: config)
    monkeypatch.setattr(api, "laad_model", lambda pad: model)
    monkeypatch.setattr(api, "laad_verbruik", lambda pad, tijdzone: verbruik)
    monkeypatch.setattr(api, "laad_historiek", lambda pad, tijdzone: historiek)
    onbalanskost = pd.Series({"2025-01-10": 1234.5})
    monkeypatch.setattr(api, "laad_onbalanskost", lambda pad: onbalanskost)
    with TestClient(api.app) as client:
        yield client

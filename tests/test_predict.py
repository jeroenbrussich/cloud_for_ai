import logging

import pandas as pd
import pytest

from src.predict import (
    DagAlGekendError,
    Methode,
    OnvoldoendeDataError,
    voorspel_dag,
)


def verwijder(verbruik, van, tot):
    tijdzone = verbruik.index.tz
    return verbruik[
        (verbruik.index < pd.Timestamp(van, tz=tijdzone))
        | (verbruik.index >= pd.Timestamp(tot, tz=tijdzone))
    ]


def test_model_voorspelt_elk_kwartier(model, verbruik, eerste_dag, config):
    resultaat = voorspel_dag(model, verbruik, eerste_dag, config)

    assert resultaat.methode == Methode.MODEL
    assert len(resultaat.verbruik) == 96
    assert resultaat.verbruik.between(3_000, 20_000).all()


def test_latere_metingen_veranderen_de_voorspelling_niet(
    model, verbruik, eerste_dag, config
):
    moment = eerste_dag - pd.Timedelta(hours=16)
    vervalst = verbruik.where(verbruik.index < moment, 15_000)

    eerlijk = voorspel_dag(model, verbruik, eerste_dag, config)
    met_vervalste_toekomst = voorspel_dag(model, vervalst, eerste_dag, config)

    pd.testing.assert_series_equal(eerlijk.verbruik, met_vervalste_toekomst.verbruik)


def test_ontbrekende_meting_geeft_terugval(model, verbruik, eerste_dag, config):
    met_gat = verwijder(verbruik, "2025-01-09 05:00", "2025-01-09 05:15")

    resultaat = voorspel_dag(model, met_gat, eerste_dag, config)

    week_eerder = verbruik[resultaat.verbruik.index - pd.Timedelta(days=7)]
    assert resultaat.methode == Methode.TERUGVAL
    assert resultaat.verbruik.tolist() == week_eerder.tolist()


def test_zonder_recente_metingen_geen_voorspelling(model, verbruik, eerste_dag, config):
    met_gat = verwijder(verbruik, "2024-12-20", "2025-01-10")

    with pytest.raises(OnvoldoendeDataError):
        voorspel_dag(model, met_gat, eerste_dag, config)


def test_dag_die_het_model_kent_wordt_geweigerd(model, verbruik, eerste_dag, config):
    with pytest.raises(DagAlGekendError):
        voorspel_dag(model, verbruik, eerste_dag - pd.DateOffset(days=1), config)


def test_verouderd_model_geeft_waarschuwing(
    model, verbruik, eerste_dag, config, caplog
):
    with caplog.at_level(logging.WARNING):
        voorspel_dag(model, verbruik, eerste_dag + pd.DateOffset(days=7), config)

    assert "verouderd" in caplog.text

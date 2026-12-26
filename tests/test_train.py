import numpy as np
import pandas as pd
import pytest

from src import database
from src.kenmerken import kwartieren_van_dag, maak_kenmerken
from src.model import bewaar_model, laad_model
from src.train import controleer_kwaliteit, selecteer_trainingsdata, train_model


def test_training_stopt_twee_dagen_voor_de_eerste_voorspelde_dag(verbruik, eerste_dag):
    kenmerken, doel = selecteer_trainingsdata(verbruik, eerste_dag, uur=8)

    assert kenmerken.index.max() < eerste_dag - pd.DateOffset(days=1)
    assert kenmerken.index.equals(doel.index)
    assert not kenmerken.isna().any(axis=None)


def test_zelfde_data_geeft_zelfde_model(model, verbruik, eerste_dag, config):
    kenmerken = maak_kenmerken(verbruik, kwartieren_van_dag(eerste_dag), uur=8)

    opnieuw = train_model(verbruik, eerste_dag, config)

    np.testing.assert_array_equal(
        model.regressor.predict(kenmerken), opnieuw.regressor.predict(kenmerken)
    )


def test_bewaard_model_voorspelt_hetzelfde(model, verbruik, eerste_dag, tmp_path):
    kenmerken = maak_kenmerken(verbruik, kwartieren_van_dag(eerste_dag), uur=8)
    engine = database.maak_engine(f"sqlite:///{tmp_path / 'test.db'}")

    bewaar_model(model, engine)
    geladen = laad_model(engine)

    assert geladen.getraind_tot == model.getraind_tot
    np.testing.assert_array_equal(
        model.regressor.predict(kenmerken), geladen.regressor.predict(kenmerken)
    )


def test_te_zwak_model_wordt_geweigerd():
    with pytest.raises(ValueError, match="hoger dan het maximum"):
        controleer_kwaliteit(controle_mape=6.0, maximum_mape=4.5)


def test_te_weinig_data_geeft_duidelijke_fout(verbruik, config):
    with pytest.raises(ValueError, match="Te weinig data"):
        train_model(verbruik, pd.Timestamp("2023-06-01", tz=verbruik.index.tz), config)


def test_zonder_bewaard_model_duidelijke_fout(tmp_path):
    engine = database.maak_engine(f"sqlite:///{tmp_path / 'test.db'}")

    with pytest.raises(FileNotFoundError, match="nog geen model"):
        laad_model(engine)

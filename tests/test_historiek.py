import pandas as pd
import pytest

from src.historiek import bewaar_historiek, laad_historiek, verdeel_in_weken
from src.predict import voorspel_dag

TIJDZONE = "Europe/Brussels"


def test_weken_volgen_elkaar_op_en_herbeginnen_op_1_januari():
    begin = pd.Timestamp("2024-12-20", tz=TIJDZONE)
    einde = pd.Timestamp("2025-01-10", tz=TIJDZONE)

    weken = verdeel_in_weken(begin, einde)

    dagen = [dag for week in weken for dag in week]
    assert dagen == list(pd.date_range(begin, einde, freq="D"))
    assert pd.Timestamp("2025-01-01", tz=TIJDZONE) in [week[0] for week in weken]
    assert max(len(week) for week in weken) == 7


def test_elke_dag_is_voorspeld_door_een_model_dat_ze_niet_kende(historiek):
    getraind_tot = pd.to_datetime(historiek["model_getraind_tot"])
    dagen = historiek.index.tz_localize(None).normalize()

    assert (getraind_tot <= dagen - pd.DateOffset(days=2)).all()


def test_naspelen_geeft_hetzelfde_als_het_gewone_programma(
    model, historiek, verbruik, config
):
    # het model uit conftest is getraind voor 10 januari, dat van de historiek
    # voor de week van 8 januari: we vergelijken dus de vorm, niet de waarden
    dag = pd.Timestamp("2025-01-10", tz=TIJDZONE)

    gewoon = voorspel_dag(model, verbruik, dag, config).verbruik
    nagespeeld = historiek.loc["2025-01-10", "voorspeld"]

    assert nagespeeld.index.equals(gewoon.index)
    assert nagespeeld.to_numpy() == pytest.approx(gewoon.to_numpy(), rel=0.1)


def test_bewaarde_historiek_blijft_gelijk(historiek, tmp_path):
    pad = tmp_path / "map" / "historiek.csv.gz"

    bewaar_historiek(historiek, pad)
    geladen = laad_historiek(pad, TIJDZONE)

    pd.testing.assert_frame_equal(
        historiek, geladen, check_freq=False, check_names=False, check_dtype=False
    )


def test_ontbrekende_historiek_geeft_duidelijke_fout(tmp_path):
    with pytest.raises(FileNotFoundError, match="src.historiek"):
        laad_historiek(tmp_path / "bestaat_niet.csv.gz", TIJDZONE)

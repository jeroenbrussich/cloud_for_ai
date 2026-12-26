import pandas as pd
import pytest

from src.data import verbruik_gekend_voor
from src.kenmerken import is_feestdag, kwartieren_van_dag, maak_kenmerken

TIJDZONE = "Europe/Brussels"


@pytest.mark.parametrize(
    ("dag", "aantal"), [("2025-01-10", 96), ("2025-03-30", 92), ("2025-10-26", 100)]
)
def test_aantal_kwartieren_volgt_de_klok(dag, aantal):
    assert len(kwartieren_van_dag(pd.Timestamp(dag, tz=TIJDZONE))) == aantal


@pytest.mark.parametrize(
    ("tijdstip", "bron"),
    [("07:45", "2025-01-09 07:45"), ("08:00", "2025-01-08 08:00")],
)
def test_gisteren_gaat_vanaf_acht_uur_twee_dagen_terug(
    verbruik, eerste_dag, tijdstip, bron
):
    kenmerken = maak_kenmerken(verbruik, kwartieren_van_dag(eerste_dag), uur=8)

    gisteren = kenmerken.loc[f"2025-01-10 {tijdstip}", "gisteren"]

    assert gisteren == verbruik[pd.Timestamp(bron, tz=TIJDZONE)]


@pytest.mark.parametrize("dag", ["2025-01-10", "2024-03-31", "2024-10-27"])
def test_kenmerken_gebruiken_geen_metingen_uit_de_toekomst(verbruik, dag):
    dag = pd.Timestamp(dag, tz=TIJDZONE)
    kwartieren = kwartieren_van_dag(dag)
    gekend = verbruik_gekend_voor(verbruik, dag, uur=8)

    met_alles = maak_kenmerken(verbruik, kwartieren, uur=8)
    met_gekend = maak_kenmerken(gekend, kwartieren, uur=8)

    assert not met_gekend.isna().any(axis=None)
    pd.testing.assert_frame_equal(met_alles, met_gekend)


def test_feestdag_en_de_dagen_eromheen():
    kerstdag = kwartieren_van_dag(pd.Timestamp("2025-12-25", tz=TIJDZONE))
    kerstavond = kwartieren_van_dag(pd.Timestamp("2025-12-24", tz=TIJDZONE))

    assert is_feestdag(kerstdag).eq(1).all()
    assert is_feestdag(kerstavond).eq(0).all()
    assert is_feestdag(kerstavond, verschuiving=1).eq(1).all()

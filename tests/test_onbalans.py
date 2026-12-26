import pandas as pd
import pytest

from src.onbalans import (
    bereken_onbalanskost,
    bewaar_onbalanskost,
    laad_onbalanskost,
    tel_op_per_dag,
)

INDEX = pd.date_range("2025-01-10", periods=96, freq="15min", tz="Europe/Brussels")


def maak_prijzen(onbalans: float, dagvooruit: float) -> pd.DataFrame:
    return pd.DataFrame(
        {"overschot": onbalans, "tekort": onbalans, "dagvooruit": dagvooruit},
        index=INDEX,
    )


@pytest.mark.parametrize(
    ("gekocht", "verwacht"),
    [
        # 100 MW verschil x 0,25 uur x 20 euro prijsverschil x 5 % = 25 euro
        (9_900.0, 25.0),  # te weinig gekocht, terwijl onbalans duurder is
        (10_100.0, -25.0),  # te veel gekocht: het overschot brengt meer op
        (10_000.0, 0.0),  # perfect voorspeld
    ],
)
def test_onbalanskost_van_een_kwartier(gekocht, verwacht):
    kost = bereken_onbalanskost(
        pd.Series(gekocht, index=INDEX),
        pd.Series(10_000.0, index=INDEX),
        maak_prijzen(onbalans=120.0, dagvooruit=100.0),
        aandeel=0.05,
    )

    assert kost.iloc[0] == pytest.approx(verwacht)


def test_dag_met_een_ontbrekend_kwartier_valt_weg():
    volledig = pd.Series(1.0, index=INDEX)
    onvolledig = volledig.mask(volledig.index == INDEX[5])

    assert tel_op_per_dag(volledig).to_dict() == {"2025-01-10": 96.0}
    assert tel_op_per_dag(onvolledig).empty


def test_bewaarde_onbalanskost_blijft_gelijk(tmp_path):
    kost = pd.Series({"2025-01-10": 25.5, "2025-01-11": -3.2}, name="euro")
    pad = tmp_path / "map" / "onbalanskost.csv"

    bewaar_onbalanskost(kost, pad)

    assert laad_onbalanskost(pad).to_dict() == kost.to_dict()

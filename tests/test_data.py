import pandas as pd
import pandera.errors
import pytest

from src.data import (
    begin_van_dag,
    lees_dagvooruitprijzen,
    lees_verbruik_csv,
    verbruik_gekend_voor,
)

TIJDZONE = "Europe/Brussels"
KOP = "Datetime;Resolution code;Total Load\n"


@pytest.fixture
def schrijf_csv(tmp_path):
    def schrijf(inhoud: str):
        pad = tmp_path / "verbruik.csv"
        pad.write_text(inhoud, encoding="utf-8-sig")
        return pad

    return schrijf


def test_data_wordt_gesorteerd_en_lege_metingen_vallen_weg(schrijf_csv):
    pad = schrijf_csv(
        KOP
        + "2026-01-01T00:30:00+01:00;PT15M;\n"
        + "2026-01-01T00:15:00+01:00;PT15M;9100.0\n"
        + "2026-01-01T00:00:00+01:00;PT15M;9000.0\n"
    )

    reeks = lees_verbruik_csv(pad, TIJDZONE)

    assert reeks.tolist() == [9000.0, 9100.0]
    assert reeks.index[0] == pd.Timestamp("2026-01-01", tz=TIJDZONE)


@pytest.mark.parametrize("waarde", ["-5.0", "9000000.0"])
def test_onmogelijk_verbruik_wordt_geweigerd(schrijf_csv, waarde):
    pad = schrijf_csv(KOP + f"2026-01-01T00:00:00+01:00;PT15M;{waarde}\n")

    with pytest.raises(pandera.errors.SchemaError):
        lees_verbruik_csv(pad, TIJDZONE)


def test_hernoemde_kolom_wordt_geweigerd(schrijf_csv):
    pad = schrijf_csv("Datetime;Load\n2026-01-01T00:00:00+01:00;9000.0\n")

    with pytest.raises(ValueError, match="Total Load"):
        lees_verbruik_csv(pad, TIJDZONE)


def test_ontbrekend_bestand_geeft_duidelijke_fout(tmp_path):
    with pytest.raises(FileNotFoundError, match="verbruiksbestand"):
        lees_verbruik_csv(tmp_path / "bestaat_niet.csv", TIJDZONE)


def test_enkel_metingen_van_voor_acht_uur_zijn_gekend(verbruik):
    dag = begin_van_dag("2025-01-10", TIJDZONE)

    gekend = verbruik_gekend_voor(verbruik, dag, uur=8)

    assert gekend.index.max() == pd.Timestamp("2025-01-09 07:45", tz=TIJDZONE)


def test_elk_uur_krijgt_vier_kwartieren_ook_het_laatste(tmp_path):
    pad = tmp_path / "prijzen.csv"
    pad.write_text(
        "Datetime (UTC),Price (EUR/MWhe)\n"
        "2026-01-01 00:00:00,50.0\n"
        "2026-01-01 01:00:00,60.0\n",
        encoding="utf-8",
    )

    prijzen = lees_dagvooruitprijzen(pad)

    assert prijzen.tolist() == [50.0] * 4 + [60.0] * 4

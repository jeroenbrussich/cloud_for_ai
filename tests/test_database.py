import pandas as pd
import pytest

from src import database

TIJDZONE = "Europe/Brussels"


@pytest.fixture
def engine(tmp_path):
    return database.maak_engine(f"sqlite:///{tmp_path / 'test.db'}")


def maak_reeks(begin: str, aantal: int, waarde: float = 9_000.0) -> pd.Series:
    index = pd.date_range(begin, periods=aantal, freq="15min", tz=TIJDZONE)
    return pd.Series(waarde, index=index, name="verbruik")


def test_tijdstippen_blijven_juist_als_de_klok_verandert(engine):
    # in de nacht van 26 oktober 2025 komt het uur tussen 2 en 3 twee keer voor
    reeks = maak_reeks("2025-10-26 00:00", aantal=20)

    database.bewaar_verbruik(engine, reeks)
    geladen = database.laad_verbruik(engine, TIJDZONE)

    assert geladen.index.equals(reeks.index)


def test_opnieuw_bewaren_vervangt_en_verdubbelt_niet(engine):
    database.bewaar_verbruik(engine, maak_reeks("2025-01-10", aantal=4))

    database.bewaar_verbruik(engine, maak_reeks("2025-01-10 00:30", 4, 8_000.0))
    geladen = database.laad_verbruik(engine, TIJDZONE)

    assert geladen.tolist() == [9_000.0, 9_000.0, 8_000.0, 8_000.0, 8_000.0, 8_000.0]


def test_onbalanskost_per_dag(engine):
    kost = pd.Series({"2025-01-10": 25.5, "2025-01-11": -3.2})

    database.bewaar_onbalanskost(engine, kost)

    assert database.laad_onbalanskost(engine).to_dict() == kost.to_dict()


def test_nieuwe_tabel_is_leeg(engine):
    assert database.is_leeg(engine, database.VERBRUIK)


def test_adres_uit_de_omgeving_gaat_voor(monkeypatch, config):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///elders.db")

    assert database.database_url(config) == "sqlite:///elders.db"

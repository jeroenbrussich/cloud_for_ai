"""De dagtaak testen, zonder internet en met een model in een tijdelijke map."""

import pandas as pd
import pytest

from src import dagtaak, database
from src.planner import volgende_moment

TIJDZONE = "Europe/Brussels"


def tijd(tekst: str) -> pd.Timestamp:
    return pd.Timestamp(tekst, tz=TIJDZONE)


@pytest.fixture
def testconfig(monkeypatch, tmp_path, config):
    """De gewone config, maar met een eigen database en model, en zonder ophalen."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(dagtaak, "haal_nieuwe_gegevens", lambda *argumenten: [])
    return config | {
        "data": config["data"] | {"database": tmp_path / "test.db"},
        "model": config["model"] | {"pad": tmp_path / "model.joblib"},
    }


@pytest.fixture
def engine(testconfig, verbruik, historiek):
    """Een database met metingen tot 19 januari en voorspellingen tot 12 januari."""
    engine = database.maak_engine(database.database_url(testconfig))
    database.bewaar_verbruik(engine, verbruik)
    database.bewaar_historiek(engine, historiek[: tijd("2025-01-12 23:45")])
    prijzen = pd.DataFrame(
        {"overschot": 100.0, "tekort": 100.0, "dagvooruit": 90.0}, index=verbruik.index
    )
    database.bewaar_prijzen(engine, prijzen)
    database.bewaar_onbalanskost(engine, pd.Series({"2025-01-10": 1.0}))
    return engine


@pytest.mark.parametrize(
    ("nu", "verwacht"),
    [("2025-01-15 08:44", "2025-01-15"), ("2025-01-15 08:45", "2025-01-16")],
)
def test_doeldag(nu, verwacht):
    assert dagtaak.doeldag(tijd(nu), "08:45") == tijd(verwacht)


def test_modelweken_beginnen_opnieuw_op_1_januari():
    assert dagtaak.begin_van_modelweek(tijd("2025-01-01")) == tijd("2025-01-01")
    assert dagtaak.begin_van_modelweek(tijd("2025-01-14")) == tijd("2025-01-08")
    assert dagtaak.begin_van_modelweek(tijd("2025-01-15")) == tijd("2025-01-15")


def test_gemiste_dagen_worden_ingehaald(testconfig, engine):
    gelukt = dagtaak.voer_uit(testconfig, tijd("2025-01-19 09:00"))

    historiek = database.laad_historiek(engine, TIJDZONE)
    assert gelukt
    assert historiek.index.max() == tijd("2025-01-20 23:45")
    # elke week kreeg haar eigen model, dat enkel uit het verleden leerde
    assert historiek.loc[tijd("2025-01-14 12:00"), "model_getraind_tot"] == "2025-01-06"
    assert historiek.loc[tijd("2025-01-20 12:00"), "model_getraind_tot"] == "2025-01-13"


def test_twee_keer_uitvoeren_traint_niet_opnieuw(testconfig, engine, monkeypatch):
    nu = tijd("2025-01-19 09:00")
    dagtaak.voer_uit(testconfig, nu)

    monkeypatch.setattr(dagtaak, "train_model", None)  # trainen zou nu een fout geven

    assert dagtaak.voer_uit(testconfig, nu)


def test_zonder_recente_metingen_niet_gelukt(testconfig, engine):
    # de metingen stoppen op 19 januari, voor 25 januari moeten we terugvallen
    assert not dagtaak.voer_uit(testconfig, tijd("2025-01-24 09:00"))


def test_te_lang_geen_metingen_laat_de_taak_niet_crashen(testconfig, engine):
    assert not dagtaak.voer_uit(testconfig, tijd("2025-03-01 09:00"))

    # de weken waarvoor er wel genoeg was, zijn bewaard
    assert database.laad_historiek(engine, TIJDZONE).index.max() > tijd("2025-01-20")


INSTELLINGEN = {"om": "08:45", "opnieuw_na_minuten": 15, "opnieuw_tot": "12:00"}


@pytest.mark.parametrize(
    ("nu", "gelukt", "verwacht"),
    [
        ("2025-01-15 07:00", True, "2025-01-15 08:45"),
        ("2025-01-15 08:45", True, "2025-01-16 08:45"),
        ("2025-01-15 08:45", False, "2025-01-15 09:00"),
        ("2025-01-15 11:50", False, "2025-01-16 08:45"),
        # de nacht dat de klok verandert, blijft het uur hetzelfde
        ("2025-03-29 09:00", True, "2025-03-30 08:45"),
    ],
)
def test_volgende_moment(nu, gelukt, verwacht):
    assert volgende_moment(tijd(nu), gelukt, INSTELLINGEN) == tijd(verwacht)

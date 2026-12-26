"""Ophalen testen met nagemaakte antwoorden, dus zonder internet."""

import io
import zipfile
from urllib.error import URLError

import pandas as pd
import pytest

from src import database, ophalen

TIJDZONE = "Europe/Brussels"


def ember_zip(uren: dict[str, float]) -> bytes:
    """Een zip zoals die van Ember, met per uur in UTC een prijs."""
    rijen = "".join(f"Belgium,BEL,{uur},{uur},{prijs}\n" for uur, prijs in uren.items())
    kop = "Country,ISO3 Code,Datetime (UTC),Datetime (Local),Price (EUR/MWhe)\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archief:
        archief.writestr("Belgium.csv", kop + rijen)
    return buffer.getvalue()


def elia_rijen(veld: str, begin: str, aantal: int, waarde: float) -> list[dict]:
    """Een antwoord zoals Elia het geeft, met tijdstippen in UTC."""
    tijden = pd.date_range(begin, periods=aantal, freq="15min", tz="UTC")
    return [{"datetime": tijd.isoformat(), veld: waarde} for tijd in tijden]


@pytest.fixture
def engine(tmp_path):
    engine = database.maak_engine(f"sqlite:///{tmp_path / 'test.db'}")
    index = pd.date_range("2025-01-10", periods=4, freq="15min", tz=TIJDZONE)
    database.bewaar_verbruik(engine, pd.Series(9_000.0, index=index))
    prijzen = pd.DataFrame(
        {"overschot": 50.0, "tekort": 50.0, "dagvooruit": 40.0}, index=index
    )
    database.bewaar_prijzen(engine, prijzen)
    return engine


@pytest.fixture
def bronnen(monkeypatch) -> dict:
    """Vervangt het internet. Per bron staat hier het antwoord, of een fout."""
    antwoorden = {
        "ods001": elia_rijen("totalload", "2025-01-10 00:00", 4, 10_000.0),
        "ods002": elia_rijen("measured", "2025-01-10 00:30", 4, 11_000.0),
        "ods134": elia_rijen("imbalanceprice", "2025-01-10 00:00", 4, 120.0),
        "ember": ember_zip({"2025-01-10 00:00:00": 90.0, "2025-01-10 01:00:00": 95.0}),
    }

    def nep_antwoord(url, *argumenten):
        naam = next(naam for naam in antwoorden if naam in url)
        antwoord = antwoorden[naam]
        if isinstance(antwoord, Exception):
            raise antwoord
        return antwoord

    monkeypatch.setattr(ophalen, "haal_json", nep_antwoord)
    monkeypatch.setattr(ophalen, "haal_bestand", nep_antwoord)
    return antwoorden


def test_historiek_gaat_voor_op_vandaag(engine, config, bronnen):
    ophalen.werk_verbruik_bij(engine, config)

    geladen = database.laad_verbruik(engine, TIJDZONE)
    # de 4 oude kwartieren uit de fixture, dan 4 uit ods001 en 2 extra uit ods002
    assert geladen.tolist()[4:] == [10_000.0] * 4 + [11_000.0] * 2


def test_prijzen_enkel_als_beide_bekend_zijn(engine, config, bronnen):
    ophalen.werk_prijzen_bij(engine, config)

    nieuw = database.laad_prijzen(engine, TIJDZONE).iloc[4:]
    # de prijs van een uur geldt voor de vier kwartieren van dat uur
    assert nieuw["tekort"].tolist() == [120.0] * 4
    assert nieuw["dagvooruit"].tolist() == [90.0] * 4


def test_twee_keer_ophalen_verdubbelt_niet(engine, config, bronnen):
    ophalen.haal_nieuwe_gegevens(engine, config)
    eerste = database.laad_verbruik(engine, TIJDZONE)

    ophalen.haal_nieuwe_gegevens(engine, config)

    assert database.laad_verbruik(engine, TIJDZONE).equals(eerste)


def test_een_kapotte_bron_houdt_de_andere_niet_tegen(engine, config, bronnen):
    bronnen["ember"] = URLError("503 Service Unavailable")

    mislukt = ophalen.haal_nieuwe_gegevens(engine, config)

    assert mislukt == ["prijzen"]
    assert len(database.laad_verbruik(engine, TIJDZONE)) == 10


def test_onmogelijk_verbruik_wordt_niet_bewaard(engine, config, bronnen):
    bronnen["ods001"] = elia_rijen("totalload", "2025-01-10", 4, 99_999.0)

    mislukt = ophalen.haal_nieuwe_gegevens(engine, config)

    assert mislukt == ["verbruik"]
    assert len(database.laad_verbruik(engine, TIJDZONE)) == 4


def test_nog_geen_meting_vandaag(engine, config, bronnen):
    bronnen["ods002"] = []

    assert ophalen.haal_nieuwe_gegevens(engine, config) == []


def test_begin_ligt_voor_het_laatste_kwartier(engine):
    begin = ophalen.begin_van_ophalen(engine, database.VERBRUIK, overlap_dagen=7)

    assert begin == pd.Timestamp("2025-01-03 00:45", tz=TIJDZONE)

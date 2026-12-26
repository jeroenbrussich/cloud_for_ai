import pytest

from src import api


def test_health(client):
    antwoord = client.get("/health")

    assert antwoord.status_code == 200
    assert antwoord.json()["model_getraind_tot"] == "2025-01-08"


def test_voorspelling_geeft_96_kwartieren(client):
    antwoord = client.get("/voorspelling/2025-01-10")

    inhoud = antwoord.json()
    assert antwoord.status_code == 200
    assert inhoud["methode"] == "model"
    assert len(inhoud["kwartieren"]) == 96
    eerste = inhoud["kwartieren"][0]
    assert eerste["begin"] == "2025-01-10T00:00:00+01:00"
    assert eerste["verbruik_leverancier"] == pytest.approx(
        eerste["verbruik_belgie"] * 0.05, abs=0.01
    )


@pytest.mark.parametrize(
    ("dag", "status"),
    [("2025-13-01", 422), ("morgen", 422), ("2025-01-09", 409), ("2025-06-01", 503)],
)
def test_onbruikbare_dag_geeft_foutcode(client, dag, status):
    assert client.get(f"/voorspelling/{dag}").status_code == status


def test_dagtaak_is_dicht_zonder_geheim(client, monkeypatch):
    monkeypatch.delenv("CRON_SECRET", raising=False)

    antwoord = client.get("/taken/dagtaak", headers={"Authorization": "Bearer None"})

    assert antwoord.status_code == 401


@pytest.mark.parametrize(("sleutel", "status"), [("geheim", 200), ("fout", 401)])
def test_dagtaak_enkel_met_het_juiste_geheim(client, monkeypatch, sleutel, status):
    monkeypatch.setenv("CRON_SECRET", "geheim")
    # de echte dagtaak zou gegevens van het internet halen
    monkeypatch.setattr(api, "voer_uit", lambda config: True)

    antwoord = client.get(
        "/taken/dagtaak", headers={"Authorization": f"Bearer {sleutel}"}
    )

    assert antwoord.status_code == status

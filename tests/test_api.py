import pytest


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

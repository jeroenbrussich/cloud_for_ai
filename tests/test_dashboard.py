import json

import pytest


def test_hoofdadres_toont_het_dashboard(client):
    antwoord = client.get("/")

    assert antwoord.status_code == 200
    assert "text/html" in antwoord.headers["content-type"]


def test_bereik_geeft_de_grenzen_van_de_kalender(client):
    assert client.get("/historiek").json() == {
        "eerste_dag": "2025-01-01",
        "laatste_dag": "2025-01-20",
    }


def test_dag_bevat_voorspelling_en_meting(client, verbruik):
    inhoud = client.get("/historiek/2025-01-10").json()

    assert len(inhoud["kwartieren"]) == 96
    assert inhoud["methode"] == "model"
    assert inhoud["mape"] > 0
    assert inhoud["onbalanskost"] == 1234.5
    eerste_meting = verbruik.loc["2025-01-10"].iloc[0]
    assert inhoud["kwartieren"][0]["werkelijk"] == pytest.approx(eerste_meting, abs=0.1)


def test_dag_zonder_metingen_heeft_geen_mape(client):
    inhoud = client.get("/historiek/2025-01-20").json()

    assert inhoud["mape"] is None
    assert inhoud["onbalanskost"] is None
    assert all(kwartier["werkelijk"] is None for kwartier in inhoud["kwartieren"])


def test_maand_geeft_een_gemiddelde_per_dag(client):
    inhoud = client.get("/historiek/maand/2025/1").json()

    assert [dag["dag"] for dag in inhoud][:2] == ["2025-01-01", "2025-01-02"]
    assert len(inhoud) == 20
    assert inhoud[-1]["werkelijk"] is None


def test_export_als_csv_is_leesbaar_voor_excel(client):
    antwoord = client.get("/historiek/2025-01-10/export?formaat=csv")

    regels = antwoord.content.decode("utf-8-sig").splitlines()
    assert "voorspelling_2025-01-10.csv" in antwoord.headers["content-disposition"]
    assert regels[0] == "kwartier;voorspeld_mw;werkelijk_mw;verbruik_leverancier_mw"
    assert len(regels) == 97
    eerste_getal = regels[1].split(";")[1]
    assert len(eerste_getal.split(",")[1]) == 1


def test_export_als_json_is_gelijk_aan_het_scherm(client):
    antwoord = client.get("/historiek/2025-01-10/export?formaat=json")

    assert "voorspelling_2025-01-10.json" in antwoord.headers["content-disposition"]
    assert json.loads(antwoord.content) == client.get("/historiek/2025-01-10").json()


@pytest.mark.parametrize(
    ("adres", "status"),
    [
        ("/historiek/2018-01-01", 404),
        ("/historiek/gisteren", 422),
        ("/historiek/maand/2025/13", 422),
        ("/historiek/2025-01-10/export?formaat=pdf", 422),
    ],
)
def test_onbruikbaar_verzoek_geeft_foutcode(client, adres, status):
    assert client.get(adres).status_code == status

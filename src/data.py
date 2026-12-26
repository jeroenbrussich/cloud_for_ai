"""Het gemeten verbruik inlezen en afbakenen in de tijd.

Dit is de eerste stap, zowel bij het trainen als bij het voorspellen:
csv-bestand -> controle -> reeks met het verbruik per kwartier.

Hier staat ook welke metingen gekend zijn op het moment van voorspellen. Die
afbakening voorkomt data leakage.
"""

from pathlib import Path

import pandas as pd

from src.schema import VERBRUIK


def lees_ruwe_data(pad: Path) -> pd.DataFrame:
    """Leest de twee kolommen die we nodig hebben uit het bestand van Elia."""
    if not pad.exists():
        raise FileNotFoundError(f"Het verbruiksbestand ontbreekt: {pad}")
    # utf-8-sig: het bestand begint met een onzichtbaar teken, dat anders in de
    # naam van de eerste kolom terechtkomt
    return pd.read_csv(
        pad, sep=";", encoding="utf-8-sig", usecols=["Datetime", "Total Load"]
    )


def maak_verbruiksreeks(ruwe_data: pd.DataFrame, tijdzone: str) -> pd.Series:
    """Zet gecontroleerde data om naar een reeks in MW, zonder lege metingen.

    De index van de reeks is het begin van elk kwartier, in Belgische tijd.
    """
    # Eerst alles naar UTC: het bestand bevat zowel zomertijd (+02:00) als
    # wintertijd (+01:00), en in UTC komt elk tijdstip maar één keer voor.
    tijd = pd.to_datetime(ruwe_data["Datetime"], utc=True)
    reeks = pd.Series(ruwe_data["Total Load"].to_numpy(), index=tijd, name="verbruik")
    # Daarna naar Belgische tijd, zodat dagen en uren overeenkomen met de kalender.
    return reeks.tz_convert(tijdzone).sort_index().dropna()


def laad_verbruik(pad: Path, tijdzone: str) -> pd.Series:
    """Leest, controleert en ordent het gemeten verbruik per kwartier.

    Dit is de functie die de andere bestanden gebruiken. Ze voert de stappen
    hierboven na elkaar uit.
    """
    ruwe_data = VERBRUIK.validate(lees_ruwe_data(pad))
    return maak_verbruiksreeks(ruwe_data, tijdzone)


def begin_van_dag(dag: str | pd.Timestamp, tijdzone: str) -> pd.Timestamp:
    """Middernacht van een kalenderdag, in de opgegeven tijdzone.

    Zo wordt een tekst als "2026-11-25" een tijdstip waarmee we kunnen rekenen.
    """
    return pd.Timestamp(dag).tz_localize(None).normalize().tz_localize(tijdzone)


def moment_van_voorspelling(dag: pd.Timestamp, uur: int) -> pd.Timestamp:
    """Het moment waarop we `dag` voorspellen: om `uur`, de dag ervoor.

    Voorbeeld: 25 november voorspellen we op 24 november om 08:00.
    """
    # DateOffset rekent in kalenderdagen. Een Timedelta van 24 uur zou een uur
    # verspringen op de dagen dat de klok verandert.
    return (dag - pd.DateOffset(days=1)).replace(hour=uur)


def verbruik_gekend_voor(verbruik: pd.Series, dag: pd.Timestamp, uur: int) -> pd.Series:
    """Het verbruik dat al gemeten is op het moment dat we `dag` voorspellen.

    Alles vanaf dat moment knippen we weg. Zo kan het model geen metingen uit de
    toekomst gebruiken, ook al staan ze in ons historische bestand.
    """
    return verbruik[verbruik.index < moment_van_voorspelling(dag, uur)]

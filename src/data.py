"""De csv-bestanden inlezen en het verbruik afbakenen in de tijd.

De csv-bestanden dienen om de database de eerste keer te vullen:
csv-bestand -> controle -> reeks met het verbruik per kwartier.

Hier staat ook welke metingen gekend zijn op het moment van voorspellen. Die
afbakening voorkomt data leakage.
"""

from pathlib import Path
from typing import IO

import pandas as pd

from src.config import projectpad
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


def lees_verbruik_csv(pad: Path, tijdzone: str) -> pd.Series:
    """Leest, controleert en ordent het gemeten verbruik per kwartier.

    Dit is de functie die de andere bestanden gebruiken. Ze voert de stappen
    hierboven na elkaar uit.
    """
    ruwe_data = VERBRUIK.validate(lees_ruwe_data(pad))
    return maak_verbruiksreeks(ruwe_data, tijdzone)


def lees_onbalansprijzen(
    pad: Path, tijdkolom: str, kolom_overschot: str, kolom_tekort: str
) -> pd.DataFrame:
    """Leest een prijsbestand van Elia, met een prijs voor overschot en voor tekort."""
    ruwe_data = pd.read_csv(pad, sep=";", encoding="utf-8-sig", low_memory=False)
    return pd.DataFrame(
        {
            "overschot": ruwe_data[kolom_overschot].to_numpy(),
            "tekort": ruwe_data[kolom_tekort].to_numpy(),
        },
        index=pd.to_datetime(ruwe_data[tijdkolom], utc=True),
    )


def lees_dagvooruitprijzen(pad: Path | IO[bytes]) -> pd.Series:
    """Leest de day-ahead prijs per uur en geeft elk kwartier de prijs van zijn uur."""
    ruwe_data = pd.read_csv(pad)
    per_uur = pd.Series(
        ruwe_data["Price (EUR/MWhe)"].to_numpy(),
        index=pd.to_datetime(ruwe_data["Datetime (UTC)"], utc=True),
        name="dagvooruit",
    )
    per_uur = per_uur.sort_index()
    # ook het laatste uur telt vier kwartieren; resample stopt bij het eerste
    einde = per_uur.index.max() + pd.Timedelta(minutes=45)
    kwartieren = pd.date_range(per_uur.index.min(), einde, freq="15min")
    return per_uur.reindex(kwartieren, method="ffill")


def lees_prijzen_csv(databestanden: dict, tijdzone: str) -> pd.DataFrame:
    """Voegt alle prijzen samen: overschot, tekort en day-ahead, in euro per MWh."""
    # Elia veranderde in mei 2024 van bestand. Sindsdien is er één prijs voor
    # overschot en tekort, dus lezen we dezelfde kolom twee keer.
    oud = lees_onbalansprijzen(
        projectpad(databestanden["onbalansprijs_oud"]),
        "DateTime",
        "Positive imbalance price",
        "Negative imbalance price",
    )
    nieuw = lees_onbalansprijzen(
        projectpad(databestanden["onbalansprijs_nieuw"]),
        "Datetime",
        "Imbalance Price",
        "Imbalance Price",
    )
    dagvooruit = lees_dagvooruitprijzen(projectpad(databestanden["dagvooruitprijs"]))
    prijzen = pd.concat([oud, nieuw]).sort_index().join(dagvooruit, how="inner")
    # staat een kwartier in beide bestanden, dan houden we het nieuwste
    prijzen = prijzen[~prijzen.index.duplicated(keep="last")]
    return prijzen.tz_convert(tijdzone)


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

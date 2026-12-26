"""De onbalanskost per dag berekenen, voor het dashboard.

Gebruik: python -m src.onbalans (na python -m src.historiek)

De onbalanskost is wat de leverancier meer of minder betaalde dan met een
perfecte voorspelling. Kocht hij te weinig, dan betaalt hij het tekort aan de
onbalansprijs in plaats van aan de day-ahead prijs. Kocht hij te veel, dan krijgt
hij voor het overschot de onbalansprijs terug. Dat kan ook voordelig uitvallen,
en hangt dus niet enkel af van hoe goed de voorspelling was.

We bewaren het resultaat per dag. De grote prijsbestanden zijn daarna niet meer
nodig om het dashboard te tonen.
"""

import logging
from pathlib import Path

import pandas as pd

from src.config import laad_config, projectpad, stel_logging_in
from src.data import laad_verbruik
from src.historiek import laad_historiek

logger = logging.getLogger(__name__)

KWARTIEREN_PER_UUR = 4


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


def lees_dagvooruitprijzen(pad: Path) -> pd.Series:
    """Leest de day-ahead prijs per uur en geeft elk kwartier de prijs van zijn uur."""
    ruwe_data = pd.read_csv(pad)
    per_uur = pd.Series(
        ruwe_data["Price (EUR/MWhe)"].to_numpy(),
        index=pd.to_datetime(ruwe_data["Datetime (UTC)"], utc=True),
        name="dagvooruit",
    )
    return per_uur.sort_index().resample("15min").ffill()


def laad_prijzen(databestanden: dict, tijdzone: str) -> pd.DataFrame:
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
    return prijzen.tz_convert(tijdzone)


def bereken_onbalanskost(
    gekocht: pd.Series, verbruik: pd.Series, prijzen: pd.DataFrame, aandeel: float
) -> pd.Series:
    """De onbalanskost per kwartier in euro, voor het aandeel van de leverancier.

    Het resultaat is leeg voor kwartieren zonder meting of zonder prijs.
    """
    prijs = prijzen.reindex(gekocht.index)
    verschil = verbruik.reindex(gekocht.index) - gekocht
    # clip(lower=0) maakt van negatieve waarden nul: een kwartier heeft ofwel een
    # tekort, ofwel een overschot, nooit allebei
    tekort = verschil.clip(lower=0)
    overschot = (-verschil).clip(lower=0)
    kost_per_uur = tekort * (prijs["tekort"] - prijs["dagvooruit"]) + overschot * (
        prijs["dagvooruit"] - prijs["overschot"]
    )
    # een vermogen van 1 MW is op een kwartier 0,25 MWh
    return kost_per_uur / KWARTIEREN_PER_UUR * aandeel


def tel_op_per_dag(kost: pd.Series) -> pd.Series:
    """De som per dag. Een dag met ontbrekende kwartieren laten we weg."""
    dagen = kost.index.strftime("%Y-%m-%d")
    # skipna=False: één leeg kwartier maakt de hele dag leeg, dropna gooit ze weg
    per_dag = kost.groupby(dagen).agg(lambda dag: dag.sum(skipna=False))
    return per_dag.dropna().round(2).rename("euro")


def bewaar_onbalanskost(kost_per_dag: pd.Series, pad: Path) -> None:
    """Schrijft de kost per dag weg als csv."""
    pad.parent.mkdir(parents=True, exist_ok=True)
    kost_per_dag.to_csv(pad, index_label="dag")


def laad_onbalanskost(pad: Path) -> pd.Series:
    """Leest de kost per dag terug, met de datum als tekst in de index."""
    if not pad.exists():
        raise FileNotFoundError(
            f"De onbalanskost ontbreekt: {pad}. Voer eerst uit: python -m src.onbalans"
        )
    return pd.read_csv(pad, index_col="dag")["euro"]


def main() -> None:
    """Berekent de onbalanskost voor alle dagen in de historiek."""
    stel_logging_in()
    config = laad_config()
    databestanden = config["data"]
    tijdzone = databestanden["tijdzone"]

    historiek = laad_historiek(projectpad(databestanden["historiek"]), tijdzone)
    verbruik = laad_verbruik(projectpad(databestanden["verbruik"]), tijdzone)
    prijzen = laad_prijzen(databestanden, tijdzone)
    kost = bereken_onbalanskost(
        historiek["voorspeld"], verbruik, prijzen, config["voorspelling"]["aandeel"]
    )

    kost_per_dag = tel_op_per_dag(kost)
    pad = projectpad(databestanden["onbalanskost"])
    bewaar_onbalanskost(kost_per_dag, pad)
    logger.info("Onbalanskost bewaard in %s: %d dagen", pad, len(kost_per_dag))


# enkel uitvoeren als je dit bestand start, niet als een ander bestand het importeert
if __name__ == "__main__":
    main()

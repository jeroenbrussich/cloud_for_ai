"""De gegevens voor het dashboard: historische dagen, maanden en de export.

Het dashboard zelf is een webpagina in src/static/. Die pagina vraagt haar
gegevens op bij de adressen in dit bestand. Er wordt hier niets voorspeld: we
lezen enkel wat historiek.py en onbalans.py vooraf berekend hebben, en leggen de
metingen ernaast.
"""

from datetime import date, datetime
from enum import StrEnum

import pandas as pd
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from src.data import begin_van_dag
from src.predict import Methode

# een router bundelt een aantal adressen; api.py voegt ze toe aan de toepassing
router = APIRouter(prefix="/historiek")


class Formaat(StrEnum):
    """De bestandstypes waarin je een dag kunt downloaden."""

    CSV = "csv"
    JSON = "json"


class HistorischKwartier(BaseModel):
    """Voorspeld en gemeten verbruik van één kwartier, in MW."""

    begin: datetime
    voorspeld: float
    werkelijk: float | None  # leeg zolang er geen meting is
    verbruik_leverancier: float


class HistorischeDag(BaseModel):
    """Alle kwartieren van een dag die al voorspeld is."""

    dag: date
    methode: Methode
    model_getraind_tot: date
    mape: float | None  # in %, enkel als alle kwartieren gemeten zijn
    # In euro, voor onze leverancier. Boven nul betaalde hij meer dan met een
    # perfecte voorspelling, onder nul minder.
    onbalanskost: float | None
    kwartieren: list[HistorischKwartier]


class Dagtotaal(BaseModel):
    """Het gemiddelde verbruik van een dag, in MW."""

    dag: date
    voorspeld: float
    werkelijk: float | None
    mape: float | None


class Bereik(BaseModel):
    """De eerste en de laatste dag die het dashboard kan tonen."""

    eerste_dag: date
    laatste_dag: date


def selecteer_periode(
    request: Request, begin: pd.Timestamp, einde: pd.Timestamp
) -> pd.DataFrame:
    """Voorspelling en meting naast elkaar, vanaf `begin` tot vóór `einde`."""
    historiek = request.app.state.historiek
    periode = historiek[(historiek.index >= begin) & (historiek.index < einde)]
    if periode.empty:
        raise HTTPException(
            status_code=404, detail=f"Geen historiek voor {begin.date()}"
        )
    # reindex geeft een lege waarde voor kwartieren die nog niet gemeten zijn
    return periode.assign(
        werkelijk=request.app.state.verbruik.reindex(periode.index),
    )


def selecteer_dag(request: Request, dag: date) -> pd.DataFrame:
    """Voorspelling en meting van één dag."""
    begin = begin_van_dag(dag, request.app.state.config["data"]["tijdzone"])
    return selecteer_periode(request, begin, begin + pd.DateOffset(days=1))


def bereken_mape(periode: pd.DataFrame) -> float | None:
    """De gemiddelde fout in procent, of niets als er metingen ontbreken."""
    if periode["werkelijk"].isna().any():
        return None
    fout = (periode["voorspeld"] - periode["werkelijk"]).abs() / periode["werkelijk"]
    return round(float(fout.mean()) * 100, 2)


def leeg_of_getal(waarde: float) -> float | None:
    """JSON kent geen NaN. Een ontbrekende meting wordt daarom null."""
    return None if pd.isna(waarde) else round(float(waarde), 1)


def maak_historische_dag(
    dag: date, kwartieren: pd.DataFrame, aandeel: float, onbalanskost: float | None
) -> HistorischeDag:
    """Zet de tabel van een dag om naar het formaat van het antwoord."""
    # methode en trainingsdatum zijn voor alle kwartieren van een dag gelijk
    eerste = kwartieren.iloc[0]
    return HistorischeDag(
        dag=dag,
        methode=eerste["methode"],
        model_getraind_tot=eerste["model_getraind_tot"],
        mape=bereken_mape(kwartieren),
        onbalanskost=onbalanskost,
        kwartieren=[
            HistorischKwartier(
                begin=begin,
                voorspeld=rij.voorspeld,
                werkelijk=leeg_of_getal(rij.werkelijk),
                verbruik_leverancier=round(rij.voorspeld * aandeel, 2),
            )
            for begin, rij in zip(
                kwartieren.index, kwartieren.itertuples(), strict=True
            )
        ],
    )


def maak_dagtotaal(dag: pd.Timestamp, kwartieren: pd.DataFrame) -> Dagtotaal:
    """Vat een dag samen tot één gemiddelde.

    Is een dag niet volledig gemeten, dan laten we het gemiddelde leeg: enkel de
    nacht meetellen zou een veel te laag verbruik tonen.
    """
    return Dagtotaal(
        dag=dag.date(),
        voorspeld=round(float(kwartieren["voorspeld"].mean()), 1),
        werkelijk=leeg_of_getal(kwartieren["werkelijk"].mean(skipna=False)),
        mape=bereken_mape(kwartieren),
    )


def maak_csv(historische_dag: HistorischeDag) -> str:
    """Zet een dag om naar csv die Excel in België meteen goed opent.

    Dat betekent een puntkomma tussen de kolommen en een komma in de getallen.
    """
    tabel = pd.DataFrame(
        {
            "kwartier": kwartier.begin.isoformat(),
            "voorspeld_mw": kwartier.voorspeld,
            "werkelijk_mw": kwartier.werkelijk,
            "verbruik_leverancier_mw": kwartier.verbruik_leverancier,
        }
        for kwartier in historische_dag.kwartieren
    )
    return tabel.to_csv(index=False, sep=";", decimal=",")


@router.get("")
def bereik(request: Request) -> Bereik:
    """Zegt welke dagen de kalender mag aanbieden."""
    index = request.app.state.historiek.index
    return Bereik(eerste_dag=index.min().date(), laatste_dag=index.max().date())


@router.get("/maand/{jaar}/{maand}")
def toon_maand(jaar: int, maand: int, request: Request) -> list[Dagtotaal]:
    """Het gemiddelde verbruik van elke dag in een maand."""
    try:
        eerste_dag = date(jaar, maand, 1)
    except ValueError as fout:
        raise HTTPException(status_code=422, detail="Geen geldige maand") from fout

    tijdzone = request.app.state.config["data"]["tijdzone"]
    begin = begin_van_dag(eerste_dag, tijdzone)
    periode = selecteer_periode(request, begin, begin + pd.DateOffset(months=1))
    return [
        maak_dagtotaal(dag, kwartieren)
        for dag, kwartieren in periode.groupby(periode.index.normalize())
    ]


@router.get("/{dag}")
def toon_dag(dag: date, request: Request) -> HistorischeDag:
    """Voorspeld en werkelijk verbruik voor elk kwartier van een dag."""
    toestand = request.app.state
    return maak_historische_dag(
        dag,
        selecteer_dag(request, dag),
        toestand.config["voorspelling"]["aandeel"],
        toestand.onbalanskost.get(str(dag)),  # leeg als de dag er niet in staat
    )


@router.get("/{dag}/export")
def exporteer_dag(dag: date, formaat: Formaat, request: Request) -> Response:
    """Dezelfde gegevens als toon_dag, maar als bestand om te downloaden."""
    historische_dag = toon_dag(dag, request)
    if formaat is Formaat.CSV:
        # utf-8-sig zet een onzichtbaar teken vooraan, waaraan Excel utf-8 herkent
        inhoud, mediatype = maak_csv(historische_dag).encode("utf-8-sig"), "text/csv"
    else:
        inhoud = historische_dag.model_dump_json(indent=2).encode()
        mediatype = "application/json"

    # "attachment" zegt de browser om te downloaden in plaats van te tonen
    bestandsnaam = f"voorspelling_{dag}.{formaat}"
    return Response(
        content=inhoud,
        media_type=mediatype,
        headers={"Content-Disposition": f'attachment; filename="{bestandsnaam}"'},
    )

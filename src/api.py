"""Het model achter een endpoint.

Gebruik: uvicorn src.api:app

Wie een voorspelling nodig heeft, vraagt ze op via een webadres en krijgt JSON
terug. Python of het modelbestand heeft hij daarvoor niet nodig.

Dit bestand rekent zelf niets uit. Het vertaalt een verzoek naar voorspel_dag()
en het resultaat naar JSON. De documentatie staat automatisch op /docs, en het
dashboard op het hoofdadres.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.config import laad_config, projectpad, stel_logging_in
from src.dashboard import router
from src.data import begin_van_dag, laad_verbruik
from src.historiek import laad_historiek
from src.model import laad_model
from src.onbalans import laad_onbalanskost
from src.predict import (
    DagAlGekendError,
    Dagvoorspelling,
    Methode,
    OnvoldoendeDataError,
    voorspel_dag,
)

logger = logging.getLogger(__name__)

# de webpagina van het dashboard, met haar opmaak en script
WEBMAP = Path(__file__).resolve().parent / "static"


# De drie klassen hieronder leggen vast hoe een antwoord eruitziet. FastAPI
# controleert elk antwoord daarop en toont de vorm in /docs.
class Kwartier(BaseModel):
    """De voorspelling voor één kwartier, in MW."""

    begin: datetime  # met tijdzone, zodat er bij het winteruur geen verwarring is
    verbruik_belgie: float
    aankoop_leverancier: float


class Antwoord(BaseModel):
    """De voorspelling voor een hele dag."""

    dag: date
    methode: Methode
    model_getraind_tot: date
    kwartieren: list[Kwartier]


class Gezondheid(BaseModel):
    """De toestand van de toepassing."""

    status: str
    model_getraind_tot: date
    laatste_meting: datetime


@asynccontextmanager
async def levensduur(app: FastAPI) -> AsyncIterator[None]:
    """Laadt het model en alle gegevens één keer, bij het opstarten.

    Bij elk verzoek opnieuw laden zou elk antwoord vertragen. Het gevolg is wel
    dat je de server moet herstarten om een nieuw model te gebruiken.
    """
    stel_logging_in()
    config = laad_config()
    # app.state is het geheugen van de toepassing: elk verzoek kan eraan
    app.state.config = config
    app.state.model = laad_model(projectpad(config["model"]["pad"]))
    app.state.verbruik = laad_verbruik(
        projectpad(config["data"]["verbruik"]), config["data"]["tijdzone"]
    )
    app.state.historiek = laad_historiek(
        projectpad(config["data"]["historiek"]), config["data"]["tijdzone"]
    )
    app.state.onbalanskost = laad_onbalanskost(
        projectpad(config["data"]["onbalanskost"])
    )
    logger.info("Model en gegevens geladen")
    # tot hier gebeurt het vóór de start; bij yield begint de server te antwoorden
    yield


app = FastAPI(title="Voorspelling elektriciteitsverbruik", lifespan=levensduur)
app.include_router(router)
app.mount("/static", StaticFiles(directory=WEBMAP), name="static")


def maak_kwartieren(voorspelling: Dagvoorspelling, aandeel: float) -> list[Kwartier]:
    """Zet de voorspelling om naar het formaat van het antwoord.

    De voorspelling geldt voor heel België. De leverancier koopt daar zijn aandeel
    van, 5 % volgens de config.
    """
    return [
        Kwartier(
            begin=begin,
            verbruik_belgie=round(float(waarde), 1),
            aankoop_leverancier=round(float(waarde) * aandeel, 2),
        )
        for begin, waarde in voorspelling.verbruik.items()
    ]


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    """Toont het dashboard."""
    return FileResponse(WEBMAP / "index.html")


@app.get("/health")
def health(request: Request) -> Gezondheid:
    """Zegt of de toepassing klaar is, en hoe recent het model en de metingen zijn.

    Het platform waarop de container draait, kan hiermee nagaan of alles werkt.
    """
    toestand = request.app.state
    return Gezondheid(
        status="ok",
        model_getraind_tot=toestand.model.getraind_tot.date(),
        laatste_meting=toestand.verbruik.index.max(),
    )


@app.get("/voorspelling/{dag}")
def voorspelling(dag: date, request: Request) -> Antwoord:
    """Voorspelt het verbruik voor elk kwartier van een dag.

    Geeft 409 als het model de dag al kent, 503 als er te weinig metingen zijn en
    422 als het geen geldige datum is.
    """
    # die laatste controle doet FastAPI zelf, omdat `dag` hierboven een date is
    toestand = request.app.state
    config = toestand.config
    try:
        resultaat = voorspel_dag(
            toestand.model,
            toestand.verbruik,
            begin_van_dag(dag, config["data"]["tijdzone"]),
            config,
        )
    # de fouten uit predict.py vertalen we naar foutcodes die een client begrijpt
    except DagAlGekendError as fout:
        raise HTTPException(status_code=409, detail=str(fout)) from fout
    except OnvoldoendeDataError as fout:
        raise HTTPException(status_code=503, detail=str(fout)) from fout

    return Antwoord(
        dag=dag,
        methode=resultaat.methode,
        model_getraind_tot=toestand.model.getraind_tot.date(),
        kwartieren=maak_kwartieren(resultaat, config["voorspelling"]["aandeel"]),
    )

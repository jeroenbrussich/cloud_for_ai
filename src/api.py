"""Het model achter een endpoint.

Gebruik: uvicorn src.api:app

Wie een voorspelling nodig heeft, vraagt ze op via een webadres en krijgt JSON
terug. Python of het modelbestand heeft hij daarvoor niet nodig.

Dit bestand rekent zelf niets uit. Het vertaalt een verzoek naar voorspel_dag()
en het resultaat naar JSON. De documentatie staat automatisch op /docs, en het
dashboard op het hoofdadres.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src import database
from src.config import laad_config, projectpad, stel_logging_in
from src.dagtaak import begin_van_modelweek, doeldag, model_voor_week
from src.dashboard import router
from src.data import begin_van_dag
from src.model import laad_model
from src.planner import plan_dagtaak
from src.predict import (
    DagAlGekendError,
    Dagvoorspelling,
    Methode,
    OnvoldoendeDataError,
    voorspel_dag,
)
from src.vullen import open_database

logger = logging.getLogger(__name__)

# de webpagina van het dashboard, met haar opmaak en script
WEBMAP = Path(__file__).resolve().parent / "static"


# De drie klassen hieronder leggen vast hoe een antwoord eruitziet. FastAPI
# controleert elk antwoord daarop en toont de vorm in /docs.
class Kwartier(BaseModel):
    """De voorspelling voor één kwartier, in MW."""

    begin: datetime  # met tijdzone, zodat er bij het winteruur geen verwarring is
    verbruik_belgie: float
    verbruik_leverancier: float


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


def zorg_voor_model(config: dict) -> None:
    """Traint een model als er nog geen is, bijvoorbeeld bij de allereerste start."""
    if projectpad(config["model"]["pad"]).exists():
        return
    tijdzone = config["data"]["tijdzone"]
    verbruik = database.laad_verbruik(open_database(config), tijdzone)
    dag = doeldag(pd.Timestamp.now(tz=tijdzone), config["dagtaak"]["om"])
    model_voor_week(verbruik, begin_van_modelweek(dag), config)


def laad_gegevens(app: FastAPI) -> None:
    """Leest het model en alle gegevens in het geheugen van de toepassing.

    Bij elk verzoek opnieuw lezen zou elk antwoord vertragen. We doen het daarom
    bij het opstarten en na elke dagtaak.
    """
    config = app.state.config
    engine = open_database(config)
    tijdzone = config["data"]["tijdzone"]
    # app.state is het geheugen van de toepassing: elk verzoek kan eraan
    app.state.model = laad_model(projectpad(config["model"]["pad"]))
    app.state.verbruik = database.laad_verbruik(engine, tijdzone)
    app.state.historiek = database.laad_historiek(engine, tijdzone)
    app.state.onbalanskost = database.laad_onbalanskost(engine)
    logger.info("Model en gegevens geladen")


@asynccontextmanager
async def levensduur(app: FastAPI) -> AsyncIterator[None]:
    """Wat er gebeurt bij het starten en het stoppen van de server."""
    stel_logging_in()
    config = laad_config()
    app.state.config = config
    actief = config["dagtaak"]["actief"]
    if actief:
        zorg_voor_model(config)
    laad_gegevens(app)

    planner = None
    if actief:
        # loopt op de achtergrond: de server antwoordt al terwijl er ingehaald wordt
        planner = asyncio.create_task(plan_dagtaak(config, lambda: laad_gegevens(app)))
    # tot hier gebeurt het vóór de start; bij yield begint de server te antwoorden
    yield
    if planner:
        planner.cancel()
        with suppress(asyncio.CancelledError):
            await planner


app = FastAPI(title="Voorspelling elektriciteitsverbruik", lifespan=levensduur)
app.include_router(router)
app.mount("/static", StaticFiles(directory=WEBMAP), name="static")


def maak_kwartieren(voorspelling: Dagvoorspelling, aandeel: float) -> list[Kwartier]:
    """Zet de voorspelling om naar het formaat van het antwoord.

    De voorspelling geldt voor heel België. De klanten van de leverancier verbruiken
    daar een deel van, 5 % volgens de config.
    """
    return [
        Kwartier(
            begin=begin,
            verbruik_belgie=round(float(waarde), 1),
            verbruik_leverancier=round(float(waarde) * aandeel, 2),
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

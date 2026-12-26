"""Gegevens bewaren in een database en er weer uit lezen.

Lokaal is dat SQLite: één bestand, data/verbruik.db. Door SQLAlchemy te gebruiken
werkt dezelfde code ook met PostgreSQL. Enkel het adres van de database wijzigt,
via de omgevingsvariabele DATABASE_URL.

Alle tijdstippen staan in UTC in de database, zodat elk kwartier maar één keer
voorkomt, ook wanneer de klok verandert. Bij het lezen zetten we ze om naar
Belgische tijd.
"""

import os

import pandas as pd
from sqlalchemy import (
    Column,
    DateTime,
    Engine,
    Float,
    LargeBinary,
    MetaData,
    String,
    Table,
    bindparam,
    create_engine,
    delete,
    func,
    insert,
    select,
)

from src.config import projectpad

# De beschrijving van de tabellen. De primaire sleutel zorgt ervoor dat een
# kwartier of dag nooit twee keer in een tabel kan staan.
METADATA = MetaData()

VERBRUIK = Table(
    "verbruik",
    METADATA,
    Column("kwartier", DateTime, primary_key=True),
    Column("verbruik", Float, nullable=False),  # in MW
)

PRIJZEN = Table(
    "prijzen",
    METADATA,
    Column("kwartier", DateTime, primary_key=True),
    Column("overschot", Float),  # in euro per MWh, net als de twee hieronder
    Column("tekort", Float),
    Column("dagvooruit", Float),
)

HISTORIEK = Table(
    "historiek",
    METADATA,
    Column("kwartier", DateTime, primary_key=True),
    Column("voorspeld", Float),
    Column("methode", String(20)),
    Column("model_getraind_tot", String(10)),
)

ONBALANSKOST = Table(
    "onbalanskost",
    METADATA,
    Column("dag", String(10), primary_key=True),
    Column("euro", Float, nullable=False),
)

# het getrainde model, als bytes. Er is er altijd hoogstens één.
MODEL = Table(
    "model",
    METADATA,
    Column("naam", String(20), primary_key=True),
    Column("inhoud", LargeBinary, nullable=False),
)
MODELNAAM = "verbruik"


def database_url(config: dict) -> str:
    """Het adres van de database.

    Staat DATABASE_URL in de omgeving, dan gebruiken we die. Anders het
    SQLite-bestand uit de config.
    """
    pad = projectpad(config["data"]["database"])
    return os.environ.get("DATABASE_URL") or f"sqlite:///{pad}"


def maak_engine(url: str) -> Engine:
    """Opent de database en maakt de tabellen die nog niet bestaan."""
    # pool_pre_ping: een databank in de cloud verbreekt stille verbindingen. We testen
    # daarom eerst of de verbinding nog leeft.
    engine = create_engine(url, pool_pre_ping=True)
    METADATA.create_all(engine)
    return engine


def is_leeg(engine: Engine, tabel: Table) -> bool:
    """Zegt of een tabel nog geen enkele rij bevat."""
    with engine.connect() as verbinding:
        return verbinding.scalar(select(func.count()).select_from(tabel)) == 0


def laatste_kwartier(engine: Engine, tabel: Table) -> pd.Timestamp:
    """Het recentste kwartier in een tabel, in UTC."""
    with engine.connect() as verbinding:
        laatste = verbinding.scalar(select(func.max(tabel.c.kwartier)))
    return pd.Timestamp(laatste, tz="UTC")


def bewaar(engine: Engine, tabel: Table, rijen: pd.DataFrame) -> None:
    """Voegt rijen toe, en vervangt de rijen die al bestonden.

    De kolommen van `rijen` heten zoals die van de tabel. Alles gebeurt in één
    transactie: stopt het programma halverwege, dan verandert er niets.
    """
    if rijen.empty:
        return
    sleutel = list(tabel.primary_key.columns)[0]
    # een lege waarde schrijven we als NULL, niet als NaN
    gegevens = rijen.astype(object).where(rijen.notna(), None).to_dict("records")
    with engine.begin() as verbinding:
        verbinding.execute(
            delete(tabel).where(sleutel == bindparam("oude_sleutel")),
            [{"oude_sleutel": rij[sleutel.name]} for rij in gegevens],
        )
        verbinding.execute(insert(tabel), gegevens)


def bewaar_reeks(engine: Engine, tabel: Table, data: pd.DataFrame) -> None:
    """Bewaart gegevens per kwartier. De index bevat de tijdstippen."""
    utc = data.index.tz_convert("UTC").tz_localize(None)
    rijen = data.reset_index(drop=True)
    rijen.insert(0, "kwartier", pd.Series(utc.to_pydatetime(), dtype=object))
    bewaar(engine, tabel, rijen)


def laad_reeks(engine: Engine, tabel: Table, tijdzone: str) -> pd.DataFrame:
    """Leest een tabel per kwartier, met de tijdstippen in Belgische tijd."""
    with engine.connect() as verbinding:
        data = pd.read_sql(select(tabel).order_by(tabel.c.kwartier), verbinding)
    tijd = pd.to_datetime(data.pop("kwartier")).dt.tz_localize("UTC")
    data.index = pd.DatetimeIndex(tijd.dt.tz_convert(tijdzone), name="kwartier")
    return data


def laad_verbruik(engine: Engine, tijdzone: str) -> pd.Series:
    """Het gemeten verbruik per kwartier, in MW."""
    return laad_reeks(engine, VERBRUIK, tijdzone)["verbruik"]


def laad_prijzen(engine: Engine, tijdzone: str) -> pd.DataFrame:
    """De onbalansprijzen en de day-ahead prijs per kwartier."""
    return laad_reeks(engine, PRIJZEN, tijdzone)


def laad_historiek(engine: Engine, tijdzone: str) -> pd.DataFrame:
    """De nagespeelde voorspellingen per kwartier."""
    return laad_reeks(engine, HISTORIEK, tijdzone)


def laad_onbalanskost(engine: Engine) -> pd.Series:
    """De onbalanskost per dag, met de datum als tekst in de index."""
    with engine.connect() as verbinding:
        data = pd.read_sql(
            select(ONBALANSKOST).order_by(ONBALANSKOST.c.dag), verbinding
        )
    return data.set_index("dag")["euro"]


def bewaar_verbruik(engine: Engine, verbruik: pd.Series) -> None:
    """Bewaart gemeten verbruik."""
    bewaar_reeks(engine, VERBRUIK, verbruik.to_frame("verbruik"))


def bewaar_prijzen(engine: Engine, prijzen: pd.DataFrame) -> None:
    """Bewaart prijzen."""
    bewaar_reeks(engine, PRIJZEN, prijzen)


def bewaar_historiek(engine: Engine, historiek: pd.DataFrame) -> None:
    """Bewaart voorspellingen."""
    bewaar_reeks(engine, HISTORIEK, historiek)


def bewaar_onbalanskost(engine: Engine, kost_per_dag: pd.Series) -> None:
    """Bewaart de onbalanskost per dag."""
    bewaar(
        engine, ONBALANSKOST, kost_per_dag.rename_axis("dag").reset_index(name="euro")
    )


def bewaar_modelbestand(engine: Engine, inhoud: bytes) -> None:
    """Bewaart het model en vervangt het vorige."""
    bewaar(engine, MODEL, pd.DataFrame({"naam": [MODELNAAM], "inhoud": [inhoud]}))


def laad_modelbestand(engine: Engine) -> bytes | None:
    """Het bewaarde model, of None als er nog geen is."""
    vraag = select(MODEL.c.inhoud).where(MODEL.c.naam == MODELNAAM)
    with engine.connect() as verbinding:
        return verbinding.scalar(vraag)

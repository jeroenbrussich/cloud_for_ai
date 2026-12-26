"""Instellingen inlezen en logging klaarzetten.

Alle paden en instellingen staan in configs/default.yaml. Zo kun je bijvoorbeeld
de diepte van het model wijzigen zonder aan de code te komen.
"""

import logging
from pathlib import Path

import yaml

# De map waarin src/, configs/ en data/ staan. We leiden ze af van de plaats van
# dit bestand, zodat de code op elke computer en in een container werkt.
PROJECTMAP = Path(__file__).resolve().parent.parent
STANDAARDCONFIG = PROJECTMAP / "configs" / "default.yaml"


def laad_config(pad: Path = STANDAARDCONFIG) -> dict:
    """Leest de instellingen uit een yaml-bestand.

    Het resultaat is een woordenboek met dezelfde indeling als het bestand,
    bijvoorbeeld config["model"]["diepte"].
    """
    with pad.open(encoding="utf-8") as bestand:
        # safe_load leest enkel gegevens en kan geen code uitvoeren
        return yaml.safe_load(bestand)


def projectpad(relatief_pad: str) -> Path:
    """Maakt van een pad uit de config een volledig pad.

    Zo vindt de code haar bestanden, ook als je ze vanuit een andere map start.
    """
    return PROJECTMAP / relatief_pad


def stel_logging_in() -> None:
    """Stuurt logberichten naar de console, met tijdstip en niveau.

    Docker toont wat er op de console verschijnt. Een apart logbestand zou
    verdwijnen wanneer de container stopt.
    """
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

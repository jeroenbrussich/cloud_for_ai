"""De dagtaak elke dag op het juiste uur starten, zolang de toepassing draait.

Bij het opstarten voeren we de dagtaak meteen uit, om in te halen wat gemist is.
Daarna elke dag op het uur uit de config. Is de voorspelling dan nog niet
volledig, dan proberen we om het kwartier opnieuw, tot de markt bijna sluit.
"""

import asyncio
import logging
from collections.abc import Callable

import pandas as pd

from src import dagtaak

logger = logging.getLogger(__name__)

# zo lang slapen we hoogstens aan één stuk, zie wacht_tot
SECONDEN_PER_SLAAPJE = 60


def volgende_moment(nu: pd.Timestamp, gelukt: bool, instellingen: dict) -> pd.Timestamp:
    """Wanneer de dagtaak opnieuw moet draaien."""
    vandaag = dagtaak.op_tijdstip(nu, instellingen["om"])
    if nu < vandaag:
        return vandaag
    opnieuw = nu + pd.Timedelta(minutes=instellingen["opnieuw_na_minuten"])
    if not gelukt and opnieuw <= dagtaak.op_tijdstip(nu, instellingen["opnieuw_tot"]):
        return opnieuw
    return dagtaak.op_tijdstip(nu + pd.DateOffset(days=1), instellingen["om"])


async def wacht_tot(moment: pd.Timestamp) -> None:
    """Wacht tot een tijdstip.

    Eén lange slaap volstaat niet: slaapt de computer, dan telt die tijd niet mee.
    Daarom kijken we elke minuut opnieuw naar de klok.
    """
    while pd.Timestamp.now(tz=moment.tz) < moment:
        await asyncio.sleep(SECONDEN_PER_SLAAPJE)


async def plan_dagtaak(config: dict, na_afloop: Callable[[], None]) -> None:
    """Voert de dagtaak steeds opnieuw uit. `na_afloop` leest de nieuwe gegevens in."""
    while True:
        try:
            # in een aparte draad, zodat de server intussen blijft antwoorden
            gelukt = await asyncio.to_thread(dagtaak.voer_uit, config)
            await asyncio.to_thread(na_afloop)
        except Exception:
            # wat er ook misloopt: morgen moet de dagtaak weer draaien
            logger.exception("De dagtaak is mislukt")
            gelukt = False
        nu = pd.Timestamp.now(tz=config["data"]["tijdzone"])
        moment = volgende_moment(nu, gelukt, config["dagtaak"])
        logger.info("Volgende dagtaak: %s", moment.strftime("%d/%m om %H:%M"))
        await wacht_tot(moment)

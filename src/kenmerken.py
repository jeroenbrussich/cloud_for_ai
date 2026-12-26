"""De kenmerken berekenen die het model als invoer krijgt.

Per kwartier zijn dat er negen:
- drie over het verbruik: gisteren, een week eerder en het laatste daggemiddelde
- drie over de kalender: het kwartier van de dag, de weekdag en de maand
- drie over feestdagen: de dag zelf, de dag ervoor en de dag erna

Trainen en voorspellen gebruiken allebei maak_kenmerken(). Zo krijgt het model
bij het voorspellen precies dezelfde soort invoer als waaruit het geleerd heeft.
"""

import holidays
import pandas as pd

from src.data import moment_van_voorspelling

KWARTIER = pd.Timedelta(minutes=15)
UREN_PER_DAG = 24
UREN_PER_WEEK = 7 * UREN_PER_DAG


def kwartieren_van_dag(dag: pd.Timestamp) -> pd.DatetimeIndex:
    """Alle kwartieren van een dag: 96, of 92 en 100 wanneer het uur verandert."""
    # inclusive="left": middernacht van de volgende dag hoort er niet meer bij
    return pd.date_range(
        dag, dag + pd.DateOffset(days=1), freq=KWARTIER, inclusive="left"
    )


def verbruik_eerder(
    verbruik: pd.Series, kwartieren: pd.DatetimeIndex, uren: int
) -> pd.Series:
    """Het verbruik van een aantal uren vóór elk kwartier.

    Ontbreekt die meting, dan is het resultaat voor dat kwartier leeg (NaN).
    """
    # shift schuift de metingen `uren` vooruit in de tijd: de meting van maandag
    # 10:00 komt bij 24 uur op dinsdag 10:00 te staan. Met reindex houden we
    # daarna enkel de kwartieren over die we nodig hebben.
    return verbruik.shift(freq=pd.Timedelta(hours=uren)).reindex(kwartieren)


def is_gisteren_gemeten(kwartieren: pd.DatetimeIndex, uur: int) -> pd.Series:
    """Zegt of het verbruik van 24 uur eerder gekend is op het moment van voorspellen.

    We voorspellen om 08:00. Voor morgen 07:45 is 24 uur eerder al gemeten, voor
    morgen 08:00 nog niet.

    We vergelijken tijdstippen en geen uren op de klok: op de dag dat het
    winteruur ingaat, valt 24 uur vóór 07:45 pas om 08:45.
    """
    dagen = kwartieren.normalize()  # middernacht van de dag van elk kwartier
    # Het moment van voorspellen is voor alle kwartieren van een dag hetzelfde.
    # We berekenen het dus één keer per dag, dat is veel sneller.
    momenten = {dag: moment_van_voorspelling(dag, uur) for dag in dagen.unique()}
    een_dag_eerder = kwartieren - pd.Timedelta(hours=UREN_PER_DAG)
    return pd.Series(een_dag_eerder < dagen.map(momenten), index=kwartieren)


def verbruik_gisteren(
    verbruik: pd.Series, kwartieren: pd.DatetimeIndex, uur: int
) -> pd.Series:
    """Het recentste gemeten verbruik van hetzelfde kwartier: 24 of 48 uur eerder."""
    een_dag = verbruik_eerder(verbruik, kwartieren, UREN_PER_DAG)
    twee_dagen = verbruik_eerder(verbruik, kwartieren, 2 * UREN_PER_DAG)
    # where behoudt de waarde van 24 uur eerder als die al gemeten is, en neemt
    # anders die van 48 uur eerder
    return een_dag.where(is_gisteren_gemeten(kwartieren, uur), twee_dagen)


def gemiddelde_laatste_dag(
    verbruik: pd.Series, kwartieren: pd.DatetimeIndex
) -> pd.Series:
    """Het gemiddelde van de laatste volledige dag: twee dagen vóór elk kwartier.

    Hieraan merkt het model dat het verbruik de laatste tijd hoger of lager ligt.
    De dag vóór het kwartier gebruiken we niet, want die is nog bezig.
    """
    per_dag = verbruik.resample("D").mean()
    twee_dagen_eerder = kwartieren.normalize() - pd.DateOffset(days=2)
    # Alle kwartieren van een dag krijgen hetzelfde gemiddelde. set_axis zet de
    # kwartieren terug als index, in plaats van de dag van het gemiddelde.
    return per_dag.reindex(twee_dagen_eerder).set_axis(kwartieren)


def is_feestdag(kwartieren: pd.DatetimeIndex, verschuiving: int = 0) -> pd.Series:
    """Geeft 1 als de dag een Belgische feestdag is, en anders 0.

    Met `verschuiving` kijken we naar een andere dag: 1 is de dag erna, -1 de dag
    ervoor. Zo herkennen we ook de dag vóór en de dag na een feestdag.
    """
    feestdagen = holidays.country_holidays("BE")
    dagen = kwartieren.normalize()
    # één keer opzoeken per dag, en niet voor elk kwartier apart
    per_dag = {
        dag: int((dag + pd.DateOffset(days=verschuiving)).date() in feestdagen)
        for dag in dagen.unique()
    }
    return pd.Series(dagen.map(per_dag), index=kwartieren)


def maak_kenmerken(
    verbruik: pd.Series, kwartieren: pd.DatetimeIndex, uur: int
) -> pd.DataFrame:
    """Alle kenmerken voor de gevraagde kwartieren, zoals ze om `uur` gekend zijn.

    Het resultaat heeft één rij per kwartier en één kolom per kenmerk.
    """
    return pd.DataFrame(
        {
            "gisteren": verbruik_gisteren(verbruik, kwartieren, uur),
            "week_eerder": verbruik_eerder(verbruik, kwartieren, UREN_PER_WEEK),
            "gemiddelde_laatste_dag": gemiddelde_laatste_dag(verbruik, kwartieren),
            # van 0 (00:00) tot en met 95 (23:45)
            "kwartier_van_de_dag": kwartieren.hour * 4 + kwartieren.minute // 15,
            "weekdag": kwartieren.day_of_week,  # 0 is maandag, 6 is zondag
            "maand": kwartieren.month,
            "feestdag": is_feestdag(kwartieren),
            # is morgen een feestdag, dan is het vandaag de dag ervoor
            "dag_voor_feestdag": is_feestdag(kwartieren, verschuiving=1),
            "dag_na_feestdag": is_feestdag(kwartieren, verschuiving=-1),
        },
        index=kwartieren,
    )

"""Beschrijft hoe de ruwe Elia-data eruit moet zien.

Verandert Elia een kolomnaam of een eenheid, dan stopt het programma met een
duidelijke fout. Zonder controle zou het model gewoon verder rekenen met
verkeerde cijfers.
"""

import pandera.pandas as pa

VERBRUIK = pa.DataFrameSchema(
    {
        # elk kwartier mag maar één keer voorkomen
        "Datetime": pa.Column(str, unique=True),
        # Sinds 2015 lag het verbruik tussen 5.900 en 13.800 MW. De grenzen zijn
        # ruimer: ze moeten fouten tegenhouden, geen uitzonderlijke dagen.
        # Leeg mag wel, want de recentste kwartieren hebben nog geen meting.
        "Total Load": pa.Column(float, pa.Check.in_range(3_000, 20_000), nullable=True),
    },
    strict="filter",  # andere kolommen laten we vallen
)

# Het recept voor de container: de toepassing met alles wat ze nodig heeft.
# Bouwen:  docker build -t verbruiksvoorspelling .

FROM python:3.15-slim

WORKDIR /app

# Eerst enkel de pakketten.
# Zolang dit bestand niet wijzigt, hergebruikt Docker deze stap en bouwt het veel sneller.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/
COPY configs/ configs/
# De csv-bestanden vullen de database bij de allereerste start.
COPY data/raw/ data/raw/
COPY data/processed/ data/processed/

# De toepassing draait als gewone gebruiker, niet als beheerder (root).
# Enkel in opslag/ en models/ mag ze schrijven.
# Op de computer kunnen de bestanden enkel voor de eigenaar leesbaar zijn.
# a+rX: iedereen mag de bestanden lezen en de mappen openen.
RUN chmod -R a+rX /app \
    && useradd --create-home app && mkdir opslag models && chown app opslag models
USER app

# De database komt in opslag/, apart van de csv-bestanden in data/.
ENV DATABASE_URL=sqlite:////app/opslag/verbruik.db

EXPOSE 8000
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000"]

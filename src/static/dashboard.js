// Verbindt de kalender, de cijfers en de grafieken met de API.
//
// Datums houden we bij als tekst, zoals "2026-11-25". Zo speelt de tijdzone van
// de computer van de gebruiker geen rol.

import { tekenGrafiek } from "/static/grafiek.js";

const element = (id) => document.getElementById(id);
const GETAL = new Intl.NumberFormat("nl-BE", { maximumFractionDigits: 0 });
const PROCENT = new Intl.NumberFormat("nl-BE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const WEEKDAGEN = ["ma", "di", "wo", "do", "vr", "za", "zo"];

// wat het dashboard op dit moment toont
const toestand = { eersteDag: "", laatsteDag: "", dag: "", maand: "", dagdata: null, maanddata: [] };

// ---- hulpfuncties voor datums ----

// Rekenen met datums doen we in UTC, want daar telt elke dag 24 uur.
const naarDatum = (dag) => new Date(`${dag}T00:00:00Z`);
const naarTekst = (datum) => datum.toISOString().slice(0, 10);

function verschuifDag(dag, aantal) {
  const datum = naarDatum(dag);
  datum.setUTCDate(datum.getUTCDate() + aantal);
  return naarTekst(datum);
}

function verschuifMaand(maand, aantal) {
  const datum = naarDatum(`${maand}-01`);
  datum.setUTCMonth(datum.getUTCMonth() + aantal);
  return naarTekst(datum).slice(0, 7);
}

function schrijfVoluit(dag, opties) {
  return new Intl.DateTimeFormat("nl-BE", { ...opties, timeZone: "UTC" }).format(naarDatum(dag));
}

const bestaat = (dag) => dag >= toestand.eersteDag && dag <= toestand.laatsteDag;

// ---- de gekozen dag in het adres ----

// De gekozen dag staat in het adres, bijvoorbeeld /?dag=2026-07-06. Zo kun je een
// link naar een dag delen, en werken de knoppen vorige en volgende van de browser.

const adresVan = (dag) => `/?dag=${dag}`;

// Geeft de dag uit het adres, of null als er geen bruikbare dag in staat.
function leesDagUitAdres() {
  const dag = new URLSearchParams(window.location.search).get("dag");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dag)) return null;
  const datum = naarDatum(dag);
  // van 31 februari maakt JavaScript soms 3 maart: dan is de tekst niet meer gelijk
  const echteDatum = !Number.isNaN(datum.getTime()) && naarTekst(datum) === dag;
  return echteDatum && bestaat(dag) ? dag : null;
}

// Past het adres aan zonder de pagina opnieuw te laden.
function zetDagInAdres(dag) {
  if (dag !== leesDagUitAdres()) window.history.pushState(null, "", adresVan(dag));
}

// ---- gegevens ophalen ----

async function haalOp(adres) {
  const antwoord = await fetch(adres);
  if (!antwoord.ok) throw new Error(`De gegevens konden niet geladen worden (fout ${antwoord.status}).`);
  return antwoord.json();
}

function toonMelding(tekst) {
  element("melding").textContent = tekst;
  element("melding").hidden = tekst === "";
}

// ---- onderdelen tekenen ----

function tekenKalender() {
  const eerste = `${toestand.maand}-01`;
  const kopjes = WEEKDAGEN.map((naam) => {
    const kopje = document.createElement("span");
    kopje.textContent = naam;
    return kopje;
  });

  const knoppen = [];
  for (let dag = eerste; dag.startsWith(toestand.maand); dag = verschuifDag(dag, 1)) {
    const knop = document.createElement("button");
    knop.type = "button";
    knop.textContent = Number(dag.slice(8));
    knop.disabled = !bestaat(dag);
    knop.ariaPressed = String(dag === toestand.dag);
    knop.ariaLabel = schrijfVoluit(dag, { dateStyle: "full" });
    knop.addEventListener("click", () => kiesDag(dag));
    knoppen.push(knop);
  }
  // de eerste dag onder de juiste weekdag zetten; getUTCDay telt vanaf zondag
  knoppen[0].style.gridColumnStart = ((naarDatum(eerste).getUTCDay() + 6) % 7) + 1;
  element("kalender").replaceChildren(...kopjes, ...knoppen);

  element("maandveld").value = toestand.maand;
  element("vorige-maand").disabled = toestand.maand <= toestand.eersteDag.slice(0, 7);
  element("volgende-maand").disabled = toestand.maand >= toestand.laatsteDag.slice(0, 7);
}

// "meer" en "minder" zijn duidelijker dan een minteken voor een bedrag.
function beschrijfOnbalanskost(euro) {
  if (euro === null) return "onbekend";
  return `€ ${GETAL.format(Math.abs(euro))} ${euro >= 0 ? "meer" : "minder"}`;
}

// De CSS-klasse bij het bedrag: meer betaald kleurt rood, minder betaald groen.
function kleurOnbalanskost(euro) {
  if (euro === null) return "";
  return euro >= 0 ? "meer" : "minder";
}

function tekenCijfers() {
  const { mape, onbalanskost, methode, model_getraind_tot: getraindTot, kwartieren } = toestand.dagdata;
  const som = kwartieren.reduce((totaal, kwartier) => totaal + kwartier.voorspeld, 0);
  const gemeten = kwartieren.every((kwartier) => kwartier.werkelijk !== null);
  const somWerkelijk = kwartieren.reduce((totaal, kwartier) => totaal + kwartier.werkelijk, 0);
  element("terugval").hidden = methode === "model";
  const cijfers = {
    "Fout (MAPE)": mape === null ? "onbekend" : `${PROCENT.format(mape)} %`,
    Onbalanskost: beschrijfOnbalanskost(onbalanskost),
    "Gemiddeld voorspeld": `${GETAL.format(som / kwartieren.length)} MW`,
    "Gemiddeld werkelijk": gemeten ? `${GETAL.format(somWerkelijk / kwartieren.length)} MW` : "onbekend",
    "Model getraind tot en met": schrijfVoluit(getraindTot, { day: "numeric", month: "short", year: "numeric" }),
  };
  element("cijfers").replaceChildren(
    ...Object.entries(cijfers).map(([naam, waarde]) => {
      const blok = document.createElement("div");
      const titel = document.createElement("dt");
      const inhoud = document.createElement("dd");
      titel.textContent = naam;
      inhoud.textContent = waarde;
      if (naam === "Onbalanskost") inhoud.className = kleurOnbalanskost(onbalanskost);
      blok.append(titel, inhoud);
      return blok;
    }),
  );
}

// "2026-11-25T08:15:00+01:00" bevat het uur al in Belgische tijd
const uurVan = (kwartier) => kwartier.begin.slice(11, 16);

function tekenDaggrafiek() {
  const punten = toestand.dagdata.kwartieren.map((kwartier) => ({
    ...kwartier,
    naam: uurVan(kwartier),
    // enkel om de twee uur een label op de as
    label: Number(uurVan(kwartier).slice(0, 2)) % 2 === 0 && uurVan(kwartier).endsWith(":00") ? uurVan(kwartier) : "",
  }));
  tekenGrafiek(element("daggrafiek"), punten);
}

function tekenMaandgrafiek() {
  const punten = toestand.maanddata.map((totaal) => ({
    ...totaal,
    naam: schrijfVoluit(totaal.dag, { weekday: "long", day: "numeric", month: "long" }),
    label: String(Number(totaal.dag.slice(8))),
  }));
  tekenGrafiek(element("maandgrafiek"), punten, (punt) => kiesDag(punt.dag));
}

function tekenTabel() {
  const maakRij = (cellen, soort) => {
    const rij = document.createElement("tr");
    rij.append(
      ...cellen.map((inhoud) => {
        const cel = document.createElement(soort);
        cel.textContent = inhoud;
        return cel;
      }),
    );
    return rij;
  };
  element("dagtabel").replaceChildren(
    maakRij(["Kwartier", "Voorspeld (MW)", "Werkelijk (MW)"], "th"),
    ...toestand.dagdata.kwartieren.map((kwartier) =>
      maakRij(
        [uurVan(kwartier), GETAL.format(kwartier.voorspeld), kwartier.werkelijk === null ? "-" : GETAL.format(kwartier.werkelijk)],
        "td",
      ),
    ),
  );
}

function tekenDag() {
  const { dag } = toestand;
  element("dagtitel").textContent = schrijfVoluit(dag, { dateStyle: "full" });
  document.title = `${schrijfVoluit(dag, { dateStyle: "long" })} - Verbruiksvoorspelling België`;
  element("vorige-dag").disabled = !bestaat(verschuifDag(dag, -1));
  element("volgende-dag").disabled = !bestaat(verschuifDag(dag, 1));
  // de knoppen zijn gewone links: de API zorgt dat de browser een bestand downloadt
  element("export-csv").href = `/historiek/${dag}/export?formaat=csv`;
  element("export-json").href = `/historiek/${dag}/export?formaat=json`;
  tekenCijfers();
  tekenDaggrafiek();
  tekenTabel();
}

// ---- een dag of een maand kiezen ----

async function toonMaand(maand) {
  toestand.maand = maand;
  tekenKalender();
  const [jaar, nummer] = maand.split("-").map(Number);
  const maanddata = await haalOp(`/historiek/maand/${jaar}/${nummer}`);
  if (toestand.maand !== maand) return; // intussen is een andere maand gekozen
  toestand.maanddata = maanddata;
  element("maandtitel").textContent = schrijfVoluit(`${maand}-01`, { month: "long", year: "numeric" });
  tekenMaandgrafiek();
}

async function kiesDag(dag) {
  toestand.dag = dag;
  zetDagInAdres(dag);
  element("inhoud").classList.add("laden");
  try {
    const maand = dag.slice(0, 7);
    if (maand === toestand.maand) tekenKalender();
    const [dagdata] = await Promise.all([
      haalOp(`/historiek/${dag}`),
      maand === toestand.maand ? null : toonMaand(maand),
    ]);
    if (toestand.dag !== dag) return; // intussen is een andere dag gekozen
    toestand.dagdata = dagdata;
    tekenDag();
    toonMelding("");
  } catch (fout) {
    toonMelding(fout.message);
  } finally {
    element("inhoud").classList.remove("laden");
  }
}

// Bladeren in de kalender verandert enkel de maand, niet de gekozen dag.
function bladerNaar(maand) {
  toonMaand(maand).catch((fout) => toonMelding(fout.message));
}

// ---- starten ----

function koppelKnoppen() {
  element("vorige-dag").addEventListener("click", () => kiesDag(verschuifDag(toestand.dag, -1)));
  element("volgende-dag").addEventListener("click", () => kiesDag(verschuifDag(toestand.dag, 1)));
  element("vorige-maand").addEventListener("click", () => bladerNaar(verschuifMaand(toestand.maand, -1)));
  element("volgende-maand").addEventListener("click", () => bladerNaar(verschuifMaand(toestand.maand, 1)));
  element("maandveld").addEventListener("change", (gebeurtenis) => {
    const maand = gebeurtenis.target.value;
    const geldig = maand >= toestand.eersteDag.slice(0, 7) && maand <= toestand.laatsteDag.slice(0, 7);
    if (geldig) bladerNaar(maand);
    else tekenKalender(); // zet de vorige maand terug
  });
  // de knoppen vorige en volgende van de browser
  window.addEventListener("popstate", () => {
    const dag = leesDagUitAdres();
    if (dag) kiesDag(dag);
  });
  // de grafieken hebben een vaste breedte in pixels, dus hertekenen we ze
  window.addEventListener("resize", () => {
    if (toestand.dagdata) tekenDaggrafiek();
    if (toestand.maanddata.length) tekenMaandgrafiek();
  });
}

async function start() {
  try {
    const bereik = await haalOp("/historiek");
    toestand.eersteDag = bereik.eerste_dag;
    toestand.laatsteDag = bereik.laatste_dag;
    element("maandveld").min = bereik.eerste_dag.slice(0, 7);
    element("maandveld").max = bereik.laatste_dag.slice(0, 7);
    koppelKnoppen();
    const gevraagd = new URLSearchParams(window.location.search).has("dag");
    const dagUitAdres = leesDagUitAdres();
    // zonder dag in het adres openen we op de laatste dag die voorspeld is
    const dag = dagUitAdres ?? toestand.laatsteDag;
    // replaceState in plaats van pushState: anders brengt "vorige" je naar een leeg adres
    window.history.replaceState(null, "", adresVan(dag));
    await kiesDag(dag);
    if (gevraagd && !dagUitAdres) toonMelding("De dag in deze link bestaat niet. Je ziet de laatste voorspelde dag.");
  } catch (fout) {
    toonMelding(fout.message);
  }
}

start();

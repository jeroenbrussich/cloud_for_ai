// Tekent een lijngrafiek met twee lijnen: voorspeld en werkelijk.
// We gebruiken geen externe bibliotheek. De grafiek is een SVG-tekening, en die
// kan de browser zelf tonen.

const HOOGTE = 300;
const MARGE = { boven: 14, rechts: 14, onder: 28, links: 56 };
const REEKSEN = ["voorspeld", "werkelijk"];

const getal = new Intl.NumberFormat("nl-BE", { maximumFractionDigits: 0 });

// Maakt een onderdeel van de tekening, zoals een lijn of een tekst.
function maakSvg(soort, eigenschappen, tekst = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", soort);
  for (const [naam, waarde] of Object.entries(eigenschappen)) {
    element.setAttribute(naam, waarde);
  }
  element.textContent = tekst;
  return element;
}

// Kiest ronde waarden voor de verticale as, bijvoorbeeld 8.000, 9.000, 10.000.
function kiesAsWaarden(punten) {
  const waarden = punten
    .flatMap((punt) => REEKSEN.map((reeks) => punt[reeks]))
    .filter((waarde) => waarde !== null);
  const laagste = Math.min(...waarden);
  const hoogste = Math.max(...waarden);
  const stap = [100, 200, 500, 1000, 2000].find((s) => (hoogste - laagste) / s <= 5) ?? 5000;

  const as = [];
  for (let w = Math.floor(laagste / stap) * stap; w < hoogste + stap; w += stap) as.push(w);
  return as;
}

// Zet de punten om naar een pad: M is "ga naar", L is "trek een lijn naar".
// Na een ontbrekende meting beginnen we opnieuw, zodat er een gat zichtbaar is.
function maakPad(punten, reeks, x, y) {
  let nieuwStuk = true;
  let pad = "";
  punten.forEach((punt, i) => {
    if (punt[reeks] === null) {
      nieuwStuk = true;
      return;
    }
    pad += `${nieuwStuk ? "M" : "L"}${x(i).toFixed(1)},${y(punt[reeks]).toFixed(1)}`;
    nieuwStuk = false;
  });
  return pad;
}

// Vult het kadertje dat verschijnt wanneer je over de grafiek beweegt.
function vulTooltip(tooltip, punt) {
  const titel = document.createElement("strong");
  titel.textContent = punt.naam;
  const regels = REEKSEN.map((reeks) => {
    const regel = document.createElement("div");
    const lijn = document.createElement("i");
    lijn.className = `lijn ${reeks}`;
    const waarde = punt[reeks] === null ? "geen meting" : `${getal.format(punt[reeks])} MW`;
    regel.append(lijn, `${waarde} ${reeks}`);
    return regel;
  });
  tooltip.replaceChildren(titel, ...regels);
}

// Tekent de grafiek in `kader`.
// Elk punt heeft: naam (voor de tooltip), label (voor de as, of leeg),
// voorspeld en werkelijk. `bijKlik` krijgt het punt waarop geklikt wordt.
export function tekenGrafiek(kader, punten, bijKlik = null) {
  const breedte = kader.clientWidth;
  const as = kiesAsWaarden(punten);
  const onderkant = HOOGTE - MARGE.onder;

  // x en y rekenen een volgnummer en een verbruik om naar een plaats op het scherm
  const tussenruimte = (breedte - MARGE.links - MARGE.rechts) / Math.max(punten.length - 1, 1);
  const x = (i) => MARGE.links + i * tussenruimte;
  const bereik = as.at(-1) - as[0];
  const y = (waarde) => onderkant - ((waarde - as[0]) / bereik) * (onderkant - MARGE.boven);

  const svg = maakSvg("svg", {
    height: HOOGTE,
    role: "img",
    "aria-label": "Voorspeld en werkelijk verbruik in MW",
  });

  for (const waarde of as) {
    svg.append(
      maakSvg("line", { class: "raster", x1: MARGE.links, x2: breedte - MARGE.rechts, y1: y(waarde), y2: y(waarde) }),
      maakSvg("text", { x: MARGE.links - 8, y: y(waarde) + 4, "text-anchor": "end" }, getal.format(waarde)),
    );
  }
  // op een smal scherm tonen we maar een deel van de labels, anders overlappen ze
  const labels = punten.map((punt, i) => ({ ...punt, i })).filter((punt) => punt.label);
  const overslaan = Math.ceil((labels.length * 44) / breedte);
  labels
    .filter((_, nummer) => nummer % overslaan === 0)
    .forEach((punt) => {
      svg.append(maakSvg("text", { x: x(punt.i), y: HOOGTE - 6, "text-anchor": "middle" }, punt.label));
    });

  for (const reeks of ["werkelijk", "voorspeld"]) {
    svg.append(maakSvg("path", { class: `reeks ${reeks}`, d: maakPad(punten, reeks, x, y) }));
  }

  const aanwijzer = maakSvg("line", { class: "aanwijzer", y1: MARGE.boven, y2: onderkant });
  svg.append(aanwijzer);
  const tooltip = document.createElement("div");
  tooltip.className = "tooltip";
  tooltip.hidden = true;

  // zoekt het punt dat het dichtst bij de muis ligt
  const zoekPunt = (gebeurtenis) => {
    const plaats = gebeurtenis.clientX - svg.getBoundingClientRect().left;
    const i = Math.round((plaats - MARGE.links) / tussenruimte);
    return Math.min(Math.max(i, 0), punten.length - 1);
  };

  svg.addEventListener("pointermove", (gebeurtenis) => {
    const i = zoekPunt(gebeurtenis);
    aanwijzer.setAttribute("x1", x(i));
    aanwijzer.setAttribute("x2", x(i));
    aanwijzer.style.visibility = "visible";
    vulTooltip(tooltip, punten[i]);
    tooltip.hidden = false;
    // voorbij het midden tonen we het kadertje links van de muis
    const links = x(i) > breedte / 2 ? x(i) - tooltip.offsetWidth - 12 : x(i) + 12;
    tooltip.style.left = `${links}px`;
  });
  svg.addEventListener("pointerleave", () => {
    aanwijzer.style.visibility = "hidden";
    tooltip.hidden = true;
  });
  if (bijKlik) svg.addEventListener("click", (gebeurtenis) => bijKlik(punten[zoekPunt(gebeurtenis)]));

  kader.classList.toggle("klikbaar", bijKlik !== null);
  kader.replaceChildren(svg, tooltip);
}

"use strict";
// aprs2tak: la pagina. Niente librerie; i dati del server entrano nella pagina solo come testo (textContent).

const stato = { dati: null, prima: true, ultimaLettura: 0 };
const NOMI_LAVORI = { aggiorna: "Aggiornamento", canali: "Elenco dei canali", certificati: "Certificati delle organizzazioni" };
const ESITI = { in_coda: ["avviso", "In attesa"], in_corso: ["avviso", "In corso"], ok: ["ok", "Completata"], errore: ["errore", "Non riuscita"] };

const $ = (id) => document.getElementById(id);

function el(tag, attributi, ...figli) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attributi || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "testo") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : String(v));
  }
  for (const f of figli.flat()) {
    if (f === null || f === undefined || f === false) continue;
    e.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return e;
}

function maiuscola(s) { return s ? s[0].toUpperCase() + s.slice(1) : s; }

function spia(tipo) { return el("span", { class: "spia " + (tipo || "") }); }

function pillola(tipo, testo) {
  return el("span", { class: "pillola " + (tipo || "") }, spia(), el("span", { testo }));
}

function quando(secondi) {
  if (!secondi) return "mai";
  const d = new Date(secondi * 1000);
  const due = (n) => String(n).padStart(2, "0");
  return `${due(d.getDate())}/${due(d.getMonth() + 1)}/${d.getFullYear()} ${due(d.getHours())}:${due(d.getMinutes())}`;
}

function fa(secondi) {
  if (!secondi) return "mai";
  const s = Math.max(0, Date.now() / 1000 - secondi);
  if (s < 60) return "meno di un minuto fa";
  if (s < 3600) { const m = Math.round(s / 60); return m === 1 ? "un minuto fa" : `${m} minuti fa`; }
  if (s < 86400) { const h = Math.round(s / 3600); return h === 1 ? "un'ora fa" : `${h} ore fa`; }
  const g = Math.round(s / 86400);
  return g === 1 ? "ieri" : `${g} giorni fa`;
}

function da(secondi) {
  if (!secondi) return "";
  const s = Math.max(0, Date.now() / 1000 - secondi);
  if (s < 90) return "da meno di due minuti";
  if (s < 5400) return `da ${Math.round(s / 60)} minuti`;
  if (s < 172800) return `da ${Math.round(s / 3600)} ore`;
  return `da ${Math.round(s / 86400)} giorni`;
}

function piuNuova(a, b) {
  const x = String(a || "").split(".").map(Number), y = String(b || "").split(".").map(Number);
  for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); }
  return false;
}

let timerMessaggio = null;
function messaggio(testo, errore) {
  const m = $("messaggio");
  m.textContent = testo;
  m.className = "messaggio" + (errore ? " errore" : "");
  m.hidden = false;
  clearTimeout(timerMessaggio);
  timerMessaggio = setTimeout(() => { m.hidden = true; }, errore ? 9000 : 6000);
}

async function chiama(percorso, dati) {
  const r = await fetch(percorso, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Aprs2tak": "1" }, body: JSON.stringify(dati || {}),
  });
  let corpo = {};
  try { corpo = await r.json(); } catch (e) { /* risposta senza corpo */ }
  if (r.status === 401) { mostraAccesso(corpo); throw new Error(corpo.errore || "Accesso richiesto"); }
  if (!r.ok) throw new Error(corpo.errore || `Operazione non riuscita (codice ${r.status})`);
  return corpo;
}

function mostraAccesso(corpo) {
  if (corpo && corpo.accesso === false) {          // nello stack: il login lo gestisce lo stack
    location.reload();
    return;
  }
  $("principale").hidden = true;
  $("accesso").hidden = false;
  $("password-accesso").focus();
}

async function leggi() {
  if (document.hidden && !stato.prima) return;
  try {
    const r = await fetch("/api/stato", { credentials: "same-origin", cache: "no-store" });
    let corpo = {};
    try { corpo = await r.json(); } catch (e) { /* niente */ }
    if (r.status === 401) { mostraAccesso(corpo); return; }
    if (!r.ok) throw new Error(corpo.errore || `codice ${r.status}`);
    stato.dati = corpo;
    stato.ultimaLettura = Date.now();
    $("accesso").hidden = true;
    $("principale").hidden = false;
    disegna();
  } catch (e) {
    if (Date.now() - stato.ultimaLettura > 30000 && !stato.prima) messaggio("La pagina non riceve risposta dal servizio: verificare che sia avviato", true);
  } finally {
    stato.prima = false;
  }
}

// ---- disegno
function disegna() {
  const d = stato.dati;
  const stack = d.modo === "takit-stack";
  const g = $("stato-generale");
  g.className = "pillola " + d.generale.tipo;
  g.querySelector(".testo").textContent = d.generale.testo;
  document.title = `APRS · ${d.generale.testo}`;

  const problemi = $("problemi");
  problemi.replaceChildren(...d.problemi.map((p) => el("div", { class: "problema " + p.tipo }, spia(p.tipo), el("span", { testo: p.testo }))));

  disegnaCollegamenti(d);
  const contenitore = $("organizzazioni");
  if (!d.organizzazioni.length) {
    contenitore.replaceChildren(el("div", { class: "carta vuoto" },
      el("p", { testo: "Nessuna organizzazione. Per cominciare: «Aggiungi un'organizzazione», poi scrivere i nominativi delle sue stazioni" + (stack ? "." : " e caricare il suo certificato.") })));
  } else {
    const aperti = new Set([...contenitore.querySelectorAll("details[open]")].map((x) => x.dataset.id));
    contenitore.replaceChildren(...d.organizzazioni.map((o) => cartaOrganizzazione(o, d, aperti)));
  }
  disegnaLavori(d);
  $("imp-tak").hidden = stack;
  $("imp-posta").hidden = stack;
  $("imp-password").hidden = stack;
  $("imp-certificati").hidden = !stack;
  $("esci").hidden = stack;
  if (!stato.compilati) { compilaImpostazioni(d); stato.compilati = true; }
  disegnaVersione(d);
  $("piede-versione").textContent = `aprs2tak ${d.versione} · ${stack ? "modulo dello stack takit" : "da solo"}`;
  $("piede-utente").textContent = stack ? `Accesso: ${d.utente}` : "";
  const tipo = $("tipo-mappa");
  if (!tipo.options.length) tipo.replaceChildren(...Object.entries(d.tipi_mappa).map(([k, v]) => el("option", { value: k, testo: v })));
}

function disegnaCollegamenti(d) {
  const a = d.aprsis;
  const collegati = a.collegamenti.filter((c) => c.collegato);
  let tipoA = "", valoreA = "Nessun nominativo da ricevere", sottoA = `${a.server}:${a.porta}`;
  if (a.collegamenti.length) {
    if (collegati.length === a.collegamenti.length) {
      tipoA = "ok";
      valoreA = "Collegato";
      const primo = collegati[0];
      sottoA = `${primo.risponde || a.server} ${da(primo.da)} · ${a.collegamenti.reduce((n, c) => n + (c.pacchetti || 0), 0)} pacchetti ricevuti`;
    } else {
      tipoA = "errore";
      valoreA = "Non collegato";
      const errato = a.collegamenti.find((c) => !c.collegato);
      sottoA = `${a.server}:${a.porta}: ` + (errato && errato.errore ? errato.errore : "collegamento in corso");
    }
  }
  const conCert = d.organizzazioni.filter((o) => o.attiva && o.collegamento);
  const takOk = conCert.filter((o) => o.collegamento.collegato).length;
  let tipoT = "", valoreT = "Nessuna organizzazione con certificato";
  if (conCert.length) {
    const gravi = d.problemi.some((p) => (p.chiave === "tak" || p.chiave.startsWith("tak-")) && p.tipo === "errore");
    tipoT = takOk === conCert.length ? "ok" : (gravi ? "errore" : "avviso");
    valoreT = takOk === conCert.length ? "Collegato" : `${takOk} di ${conCert.length} collegate`;
  }
  const inviate = d.organizzazioni.reduce((n, o) => n + ((o.collegamento && o.collegamento.inviati) || 0), 0);
  const sentite = d.organizzazioni.reduce((n, o) => n + (o.sentite_ultima_ora || 0), 0);
  $("collegamenti").replaceChildren(
    misura("APRS-IS", tipoA, valoreA, sottoA),
    misura("TAK Server", tipoT, valoreT, (d.tak.server ? `${d.tak.server}:${d.tak.porta}` : "Indirizzo non impostato") + ` · ${inviate} posizioni inviate`),
    misura("Stazioni", sentite ? "ok" : "", `${sentite} nell'ultima ora`, `${a.nominativi} nominativi richiesti ad APRS-IS`),
  );
}

function misura(nome, tipo, valore, sotto) {
  return el("div", { class: "misura" }, el("div", { class: "nome", testo: nome }),
    el("div", { class: "valore " + tipo }, spia(tipo), el("span", { testo: valore })), el("div", { class: "sotto", testo: sotto }));
}

function problemiDi(o, d) {
  const chiavi = ["cert-", "scade-", "canale-", "tak-"].map((p) => p + o.id);
  return d.problemi.filter((p) => chiavi.includes(p.chiave));
}

function cartaOrganizzazione(o, d, aperti) {
  const stack = d.modo === "takit-stack";
  const suoi = problemiDi(o, d);
  let tipo = "ok", testo = "Funziona";
  if (!o.attiva) { tipo = ""; testo = "Disattivata"; }
  else if (suoi.some((p) => p.tipo === "errore")) { tipo = "errore"; testo = "Da verificare"; }
  else if (suoi.length) { tipo = "avviso"; testo = suoi[0].testo.replace(`${o.nome}: `, ""); }
  else if (o.collegamento && !o.collegamento.collegato) { tipo = "avviso"; testo = "Collegamento in corso"; }
  const zona = o.zona ? `zona di ${o.zona.raggio_km} km da ${o.zona.lat}, ${o.zona.lon}` : "nessuna zona";
  const dati = `Canale «${o.canale}» · ${o.stazioni_in_elenco} ${o.stazioni_in_elenco === 1 ? "nominativo" : "nominativi"} · ` +
    `${d.tipi_mappa[o.tipo] || ""} · ${o.durata_min} minuti sulla mappa · ${zona}`;
  const azioni = el("div", { class: "azioni" },
    !stack ? el("button", { type: "button", class: "piccolo", onclick: () => apriCertificato(o) }, o.certificato_presente ? "Cambia il certificato" : "Carica il certificato") : null,
    el("button", { type: "button", class: "piccolo", onclick: () => apriOrganizzazione(o) }, "Modifica"),
    el("button", { type: "button", class: "piccolo pericolo", onclick: () => rimuovi(o) }, "Rimuovi"));

  const righe = [];
  const meta = o.certificato || {};
  if (o.certificato_presente) {
    const nome = meta.programma || meta.nome || "certificato";
    righe.push(rigaStato("Certificato", "ok", `«${nome}», valido fino al ${quando(meta.scade)}` + (stack ? " (creato dalla console)" : "")));
  } else {
    righe.push(rigaStato("Certificato", "avviso", stack ? "In preparazione nella console" : "Da caricare: senza certificato le posizioni non arrivano al TAK Server"));
  }
  const c = o.collegamento;
  if (c) {
    if (c.collegato) righe.push(rigaStato("TAK Server", "ok", `Collegato ${da(c.da)} · ${c.inviati} posizioni inviate` + (c.ultimo_invio ? `, l'ultima ${fa(c.ultimo_invio)}` : "")));
    else {
      const p = suoi.find((x) => x.chiave === `tak-${o.id}`);
      righe.push(rigaStato("TAK Server", p ? p.tipo : "avviso", maiuscola(c.errore || "collegamento in corso")));
    }
  }
  righe.push(rigaStato("Stazioni", o.sentite_ultima_ora ? "ok" : "", `${o.sentite_ultima_ora} sentite nell'ultima ora, ${o.sentite.length} negli ultimi giorni`));

  const tabella = o.sentite.length ? el("details", { class: "stazioni", "data-id": o.id, open: aperti.has(o.id) || o.sentite.length <= 6 },
    el("summary", { testo: `Stazioni sentite (${o.sentite.length})` }), tabellaStazioni(o.sentite)) : null;

  return el("article", { class: "carta organizzazione" + (o.attiva ? "" : " spenta") },
    el("div", { class: "testa" },
      el("div", { class: "nome" }, el("div", { class: "titolo-riga" }, el("h3", { testo: o.nome }), pillola(tipo, testo)), el("div", { class: "dati", testo: dati })),
      azioni),
    el("div", { class: "righe-stato" }, righe), tabella);
}

function rigaStato(chiave, tipo, testo) {
  return el("div", { class: "riga-stato" }, spia(tipo), el("span", { class: "chiave", testo: chiave }), el("span", { testo }));
}

function tabellaStazioni(sentite) {
  const corpo = sentite.map((s) => {
    const etichette = [];
    if (s.emergenza) etichette.push(el("span", { class: "etichetta male", testo: "EMERGENZA" }));
    if (s.fuori_zona) etichette.push(el("span", { class: "etichetta avviso", testo: "fuori zona: non inviata" }));
    else if (s.lat !== null && s.lat !== undefined && s.inviata === false) etichette.push(el("span", { class: "etichetta avviso", testo: "non inviata" }));
    if (s.approssimata) etichette.push(el("span", { class: "etichetta", testo: "posizione approssimata" }));
    if (s.cancellato) etichette.push(el("span", { class: "etichetta", testo: "oggetto rimosso" }));
    if (s.oggetto) etichette.push(el("span", { class: "etichetta", testo: "oggetto" }));
    let dove = "Nessuna posizione";
    if (s.lat !== null && s.lat !== undefined) {
      const link = el("a", { href: `https://www.openstreetmap.org/?mlat=${s.lat}&mlon=${s.lon}#map=14/${s.lat}/${s.lon}`, target: "_blank", rel: "noopener noreferrer", testo: `${Number(s.lat).toFixed(5)}, ${Number(s.lon).toFixed(5)}` });
      const extra = [];
      if (s.altitudine !== null && s.altitudine !== undefined) extra.push(`${Math.round(s.altitudine)} m`);
      if (s.velocita_kmh) extra.push(`${Math.round(s.velocita_kmh)} km/h`);
      dove = el("span", {}, link, extra.length ? ` · ${extra.join(" · ")}` : "");
    }
    const note = [s.stato ? `Stato: ${s.stato}` : "", s.commento || ""].filter(Boolean).join(" · ");
    return el("tr", {},
      el("td", { class: "stazione" }, el("b", { testo: s.oggetto ? `${s.oggetto}` : s.nominativo }), el("span", { testo: s.oggetto ? `da ${s.nominativo}` : (s.nome || "") })),
      el("td", { class: "quando", title: quando(s.quando), testo: fa(s.quando) }),
      el("td", { class: "dove" }, dove),
      el("td", { class: "note" }, etichette, note ? el("div", { testo: note }) : null));
  });
  return el("table", { class: "tabella" },
    el("thead", {}, el("tr", {}, el("th", { testo: "Stazione" }), el("th", { testo: "Ultimo pacchetto" }), el("th", { testo: "Posizione" }), el("th", { testo: "Note" }))),
    el("tbody", {}, corpo));
}

function disegnaLavori(d) {
  const recenti = d.lavori.filter((l) => Date.now() / 1000 - l.quando < 86400 * 2);
  $("sezione-lavori").hidden = !recenti.length;
  $("lavori").replaceChildren(...recenti.map((l) => {
    const [tipo, testo] = ESITI[l.esito] || ["", l.esito];
    return el("div", { class: "lavoro" }, spia(tipo), el("div", { class: "testo" },
      el("b", { testo: `${NOMI_LAVORI[l.azione] || l.azione}: ${testo}` }), el("div", {}, el("span", { testo: `${l.messaggio} · ${quando(l.quando)}` + (l.da ? ` · ${l.da}` : "") }))));
  }));
}

function disegnaVersione(d) {
  const v = d.novita || {};
  const stack = d.modo === "takit-stack";
  const figli = [el("p", { testo: `Versione installata: ${d.versione}.` })];
  if (v.ultima && piuNuova(v.ultima, d.versione)) {
    figli.push(el("p", { testo: `È disponibile la versione ${v.ultima}.` + (stack ? " L'aggiornamento viene eseguito dalla console takit." : " Durante l'aggiornamento la pagina e i collegamenti si fermano per circa un minuto.") }));
    figli.push(el("div", { class: "pulsanti" }, el("button", { type: "button", class: "principale", onclick: aggiorna }, `Aggiorna alla versione ${v.ultima}`)));
    if (v.note) figli.push(el("div", { class: "note-versione", testo: v.note }));
    $("imp-versione").open = true;
  } else if (v.errore) {
    figli.push(el("p", { class: "tenue", testo: `Impossibile verificare le versioni nuove: ${v.errore}.` }));
  } else {
    figli.push(el("p", { class: "tenue", testo: v.ultima ? "Nessuna versione nuova." : "Le versioni nuove vengono verificate due volte al giorno." }));
  }
  $("versione").replaceChildren(...figli);
}

function compilaImpostazioni(d) {
  const a = $("modulo-aprsis");
  a.server.value = d.aprsis.server; a.porta.value = d.aprsis.porta; a.nominativo.value = d.aprsis.nominativo;
  const t = $("modulo-tak");
  t.server.value = d.tak.server || ""; t.porta.value = d.tak.porta || 8089;
  if (d.posta) {
    const p = $("modulo-posta");
    p.server.value = d.posta.server || ""; p.porta.value = d.posta.porta || "";
    p.sicurezza.value = d.posta.sicurezza || "starttls"; p.utente.value = d.posta.utente || "";
    p.mittente.value = d.posta.mittente || ""; p.destinatari.value = d.posta.destinatari || "";
  }
}

// ---- organizzazioni
async function apriOrganizzazione(o) {
  const d = stato.dati;
  const stack = d.modo === "takit-stack";
  const f = $("modulo-organizzazione");
  f.reset();
  $("errore-organizzazione").textContent = "";
  $("titolo-organizzazione").textContent = o ? `Modifica: ${o.nome}` : "Aggiungi un'organizzazione";
  f.id.value = o ? o.id : "";
  f.nome.value = o ? o.nome : "";
  f.nominativi.value = o ? o.nominativi : "";
  f.zona_lat.value = o && o.zona ? o.zona.lat : "";
  f.zona_lon.value = o && o.zona ? o.zona.lon : "";
  f.zona_raggio.value = o && o.zona ? o.zona.raggio_km : "";
  f.tipo.value = o ? o.tipo : "simbolo";
  f.durata_min.value = o ? o.durata_min : 15;
  f.oggetti.checked = o ? o.oggetti : true;
  f.attiva.checked = o ? o.attiva : true;
  preparaCanale(o ? o.canale : "", d);
  $("aiuto-canale").textContent = stack
    ? "I canali sono i gruppi del portale di arruolamento il cui nome inizia con tak_. Le persone del gruppo vedono le stazioni di questa organizzazione; il certificato lo crea la console."
    : "Il canale in cui scrive il certificato dell'organizzazione, come è registrato sul TAK Server.";
  $("finestra-organizzazione").showModal();
  f.nome.focus();
  if (stack) {
    try { await chiama("/api/canali", {}); setTimeout(async () => { await leggi(); preparaCanale(sceltoOra(), stato.dati); }, 2500); } catch (e) { /* resta la riga da scrivere */ }
  }
}

function sceltoOra() {
  const s = $("canale-scelta");
  return !s.hidden && s.value !== "__altro__" ? s.value : $("canale-scritto").value;
}

function preparaCanale(valore, d) {
  const scelta = $("canale-scelta"), scritto = $("canale-scritto");
  const canali = d.modo === "takit-stack" ? (d.canali || []) : [];
  if (!canali.length) { scelta.hidden = true; scritto.hidden = false; scritto.value = valore || ""; return; }
  scelta.replaceChildren(el("option", { value: "", testo: "Scegliere un canale" }),
    ...canali.map((c) => el("option", { value: c, testo: c })), el("option", { value: "__altro__", testo: "Altro canale (da scrivere)" }));
  scelta.hidden = false;
  if (!valore || canali.includes(valore)) { scelta.value = valore || ""; scritto.hidden = true; scritto.value = valore || ""; }
  else { scelta.value = "__altro__"; scritto.hidden = false; scritto.value = valore; }
}

$("canale-scelta").addEventListener("change", (e) => {
  const altro = e.target.value === "__altro__";
  $("canale-scritto").hidden = !altro;
  $("canale-scritto").value = altro ? "" : e.target.value;
  if (altro) $("canale-scritto").focus();
});

$("modulo-organizzazione").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const zona = [f.zona_lat.value, f.zona_lon.value, f.zona_raggio.value].map((x) => x.trim());
  const dati = {
    nome: f.nome.value, canale: sceltoOra(), nominativi: f.nominativi.value, tipo: f.tipo.value,
    durata_min: f.durata_min.value, oggetti: f.oggetti.checked, attiva: f.attiva.checked,
    zona: zona.some(Boolean) ? { lat: zona[0], lon: zona[1], raggio_km: zona[2] } : null,
  };
  if (f.id.value) dati.id = f.id.value;
  const pulsante = f.querySelector("button[type=submit]");
  pulsante.disabled = true;
  try {
    const r = await chiama("/api/organizzazione", dati);
    $("finestra-organizzazione").close();
    messaggio(r.messaggio || "Salvata");
    await leggi();
  } catch (err) {
    $("errore-organizzazione").textContent = err.message;
  } finally {
    pulsante.disabled = false;
  }
});

async function rimuovi(o) {
  const stack = stato.dati.modo === "takit-stack";
  const ok = await conferma(`Rimuovere «${o.nome}»?`,
    "Le sue stazioni non arriveranno più sulla mappa e l'elenco dei nominativi viene cancellato." +
    (stack ? " La console rimuove anche l'accesso del suo certificato al TAK Server." : " Il certificato caricato viene cancellato da questo server."),
    "Rimuovi");
  if (!ok) return;
  try { messaggio((await chiama("/api/organizzazione/rimuovi", { id: o.id })).messaggio); await leggi(); }
  catch (err) { messaggio(err.message, true); }
}

// ---- certificato (da solo)
function apriCertificato(o) {
  const f = $("modulo-certificato");
  f.reset();
  f.id.value = o.id;
  $("titolo-certificato").textContent = `Certificato: ${o.nome}`;
  $("errore-certificato").textContent = "";
  $("finestra-certificato").showModal();
}

function inBase64(buffer) {
  const byte = new Uint8Array(buffer);
  let testo = "";
  for (let i = 0; i < byte.length; i += 0x8000) testo += String.fromCharCode.apply(null, byte.subarray(i, i + 0x8000));
  return btoa(testo);
}

$("modulo-certificato").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const file = f.file.files[0];
  if (!file) { $("errore-certificato").textContent = "Scegliere il file del certificato"; return; }
  if (file.size > 2 * 1024 * 1024) { $("errore-certificato").textContent = "Il file è troppo grande per essere un certificato"; return; }
  const pulsante = f.querySelector("button[type=submit]");
  pulsante.disabled = true;
  try {
    const contenuto = inBase64(await file.arrayBuffer());
    const r = await chiama("/api/certificato", { id: f.id.value, nome_file: file.name, file: contenuto, password: f.password.value });
    $("finestra-certificato").close();
    messaggio(r.messaggio);
    stato.compilati = false;
    await leggi();
  } catch (err) {
    $("errore-certificato").textContent = err.message;
  } finally {
    pulsante.disabled = false;
    f.password.value = "";
  }
});

// ---- conferma
function conferma(titolo, testo, etichetta) {
  return new Promise((risolvi) => {
    const fin = $("finestra-conferma");
    $("titolo-conferma").textContent = titolo;
    $("testo-conferma").textContent = testo;
    $("conferma-si").textContent = etichetta || "Conferma";
    const chiudi = (valore) => { fin.close(); risolvi(valore); };
    fin.querySelector(".annulla").onclick = () => chiudi(false);
    fin.querySelector("form").onsubmit = (ev) => { ev.preventDefault(); chiudi(true); };
    fin.oncancel = () => risolvi(false);
    fin.showModal();
  });
}

for (const pulsante of document.querySelectorAll("dialog .annulla")) {
  pulsante.addEventListener("click", (e) => { const d = e.target.closest("dialog"); if (d.id !== "finestra-conferma") d.close(); });
}

// ---- impostazioni
async function invia(modulo, percorso, dati, dopo) {
  const pulsante = modulo.querySelector("button[type=submit]");
  if (pulsante) pulsante.disabled = true;
  try {
    const r = await chiama(percorso, dati);
    messaggio(r.messaggio || "Salvato");
    if (dopo) dopo();
    stato.compilati = false;
    await leggi();
  } catch (err) {
    messaggio(err.message, true);
  } finally {
    if (pulsante) pulsante.disabled = false;
  }
}

$("modulo-aprsis").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  invia(f, "/api/aprsis", { server: f.server.value, porta: f.porta.value, nominativo: f.nominativo.value });
});

$("modulo-tak").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  invia(f, "/api/tak", { server: f.server.value, porta: f.porta.value });
});

$("modulo-posta").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  invia(f, "/api/posta", { server: f.server.value, porta: f.porta.value || (f.sicurezza.value === "ssl" ? 465 : 587),
    sicurezza: f.sicurezza.value, utente: f.utente.value, password: f.password.value, mittente: f.mittente.value,
    destinatari: f.destinatari.value }, () => { f.password.value = ""; });
});

$("prova-posta").addEventListener("click", async () => {
  try { messaggio((await chiama("/api/posta/prova", {})).messaggio); } catch (err) { messaggio(err.message, true); }
});

$("modulo-password").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  if (f.nuova.value !== f.ripetuta.value) { messaggio("Le due password nuove non coincidono", true); return; }
  invia(f, "/api/password", { attuale: f.attuale.value, nuova: f.nuova.value }, () => f.reset());
});

$("aggiorna-certificati").addEventListener("click", async () => {
  try { messaggio((await chiama("/api/certificati", {})).messaggio); await leggi(); } catch (err) { messaggio(err.message, true); }
});

async function aggiorna() {
  const v = stato.dati.novita.ultima;
  const ok = await conferma(`Aggiornare alla versione ${v}?`,
    "Il programma viene scaricato dalla release su GitHub e verificato. Durante l'aggiornamento le posizioni APRS non arrivano sulla mappa per circa un minuto.",
    "Aggiorna");
  if (!ok) return;
  try { messaggio((await chiama("/api/aggiorna", {})).messaggio); await leggi(); } catch (err) { messaggio(err.message, true); }
}

$("aggiungi").addEventListener("click", () => apriOrganizzazione(null));

$("esci").addEventListener("click", async () => {
  try { await chiama("/api/esci", {}); } catch (e) { /* niente */ }
  mostraAccesso({});
});

$("modulo-accesso").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  $("errore-accesso").textContent = "";
  try {
    await chiama("/api/accesso", { password: f.password.value });
    f.reset();
    stato.prima = true;
    await leggi();
  } catch (err) {
    $("errore-accesso").textContent = err.message;
  }
});

document.addEventListener("visibilitychange", () => { if (!document.hidden) leggi(); });
leggi();
setInterval(leggi, 5000);

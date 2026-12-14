
# ---------------------------------------------------------------------------------------------------------------------
# Impostazioni: organizzazioni, elenchi, collegamenti
# ---------------------------------------------------------------------------------------------------------------------
# Un file solo, scritto per intero o per niente, sotto il blocco: lo cambiano la pagina (attraverso il servizio) e i
# comandi da terminale. Il servizio si accorge dei cambiamenti e si riallinea da solo.

FORMATO_IMPOSTAZIONI = 1
ORGANIZZAZIONI_MAX = 20
RE_CANALE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,62}$")      # come lo scrive il TAK Server
RE_LOGIN_APRSIS = re.compile(r"^[A-Z0-9]{3,9}(?:-[0-9]{1,2})?$")
DURATA_PREDEFINITA_MIN = 15
APRSIS_PREDEFINITO = {"server": "euro.aprs2.net", "porta": 14580}


def nome_di_accesso_nuovo() -> str:
    """Un nome di accesso ad APRS-IS diverso per ogni installazione: due collegamenti con lo stesso nome sullo stesso
    server si escludono a vicenda. "AT" e sei caratteri a caso, che non sono il nominativo di nessuna stazione."""
    return "AT" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
FILTRO_MAX = 400             # caratteri del filtro in una riga di accesso ad APRS-IS (le righe sono di 512 al massimo)
COLLEGAMENTI_APRSIS_MAX = 4


def impostazioni_di_fabbrica() -> dict:
    return {"formato": FORMATO_IMPOSTAZIONI, "aprsis": dict(APRSIS_PREDEFINITO, nominativo=nome_di_accesso_nuovo()),
            "tak": {"server": "", "porta": PORTA_TAK},
            "organizzazioni": [], "posta": {}, "accesso": {}}


def carica_impostazioni() -> dict:
    d = leggi_json(P(IMPOSTAZIONI))
    base = impostazioni_di_fabbrica()
    if not isinstance(d, dict):
        return base
    for chiave in ("aprsis", "tak", "posta", "accesso"):
        if isinstance(d.get(chiave), dict):
            base[chiave].update(d[chiave])
    base["organizzazioni"] = [o for o in d.get("organizzazioni") or [] if isinstance(o, dict) and RE_ID.match(str(o.get("id", "")))]
    return base


def salva_impostazioni(d: dict) -> None:
    d["formato"] = FORMATO_IMPOSTAZIONI
    scrivi_json(P(IMPOSTAZIONI), d, 0o600, utente_del_servizio() if os.geteuid() == 0 else None)


@contextlib.contextmanager
def impostazioni_da_cambiare():
    """Legge, lascia cambiare e salva le impostazioni sotto il blocco: due modifiche insieme non si perdono."""
    with Blocco():
        d = carica_impostazioni()
        yield d
        salva_impostazioni(d)


def id_da_nome(nome: str, usati: Iterable[str]) -> str:
    import unicodedata
    semplice = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii").lower()
    base = re.sub(r"[^a-z0-9]+", "-", semplice).strip("-")[:26].strip("-") or "organizzazione"
    usati = set(usati)
    candidato, n = base, 2
    while candidato in usati:
        candidato, n = f"{base}-{n}", n + 1
    return candidato


def numero(valore: Any, minimo: float, massimo: float, nome: str) -> float:
    try:
        v = float(str(valore).replace(",", ".").strip())
    except (TypeError, ValueError):
        raise Errore(f"{nome}: scrivere un numero")
    if not (minimo <= v <= massimo) or math.isnan(v):
        raise Errore(f"{nome}: deve essere tra {minimo:g} e {massimo:g}")
    return v


def zona_scritta(zona: Any) -> Optional[dict]:
    """La zona di un'organizzazione: centro e raggio, oppure None (nessun limite)."""
    if zona in (None, "", {}) or (isinstance(zona, dict) and not any(str(v).strip() for v in zona.values())):
        return None
    if isinstance(zona, str):
        pezzi = [x for x in re.split(r"[\s;]+", zona.strip()) if x]
        if len(pezzi) == 1:
            pezzi = pezzi[0].split(",")
        if len(pezzi) != 3:
            raise Errore("zona: scrivere latitudine, longitudine e raggio in km (esempio: 45.82 8.83 60)")
        zona = {"lat": pezzi[0], "lon": pezzi[1], "raggio_km": pezzi[2]}
    if not isinstance(zona, dict):
        raise Errore("zona non valida")
    return {"lat": round(numero(zona.get("lat"), -90, 90, "Latitudine del centro della zona"), 5),
            "lon": round(numero(zona.get("lon"), -180, 180, "Longitudine del centro della zona"), 5),
            "raggio_km": round(numero(zona.get("raggio_km"), 1, 1000, "Raggio della zona (km)"), 1)}


def organizzazione_scritta(dati: dict, d: dict, id_attuale: str = "") -> dict:
    """Un'organizzazione da quello che e' stato scritto (pagina o terminale), controllata. Errore se qualcosa non va:
    il messaggio dice che cosa correggere."""
    nome = nome_pulito(dati.get("nome", ""))
    if not nome:
        raise Errore("Nome dell'organizzazione mancante")
    altre = [o for o in d["organizzazioni"] if o["id"] != id_attuale]
    if any(o["nome"].lower() == nome.lower() for o in altre):
        raise Errore(f"Esiste già un'organizzazione \"{nome}\"")
    canale = " ".join(str(dati.get("canale", "")).split())
    if not RE_CANALE.match(canale):
        raise Errore("Canale non valido: scriverlo come nel TAK Server (lettere senza accento, cifre, spazi, punti, "
                     "trattini e trattini bassi). Per un gruppo del portale \"tak_APRS Soccorso\" il canale è \"APRS Soccorso\"")
    if "stazioni" in dati and isinstance(dati["stazioni"], list):
        testo = scrivi_elenco(s for s in dati["stazioni"] if isinstance(s, dict) and isinstance(s.get("nominativo"), str))
    else:
        testo = str(dati.get("nominativi", ""))
    stazioni, difetti = leggi_elenco(testo)
    if difetti:
        raise Errore("Elenco dei nominativi da correggere: " + "; ".join(difetti[:5])
                     + (f" (e altri {len(difetti) - 5})" if len(difetti) > 5 else ""))
    if not stazioni:
        raise Errore("Elenco dei nominativi vuoto: scrivere almeno un nominativo")
    tipo = str(dati.get("tipo") or "simbolo")
    if tipo not in TIPI_MAPPA:
        raise Errore("Aspetto sulla mappa non valido")
    durata = int(numero(dati.get("durata_min", DURATA_PREDEFINITA_MIN), 1, 1440, "Durata sulla mappa (minuti)"))
    o = {"nome": nome, "canale": canale, "stazioni": stazioni, "zona": zona_scritta(dati.get("zona")), "tipo": tipo,
         "durata_min": durata, "attiva": dati.get("attiva", True) is not False, "oggetti": dati.get("oggetti", True) is not False}
    return o


def aggiungi_organizzazione(d: dict, dati: dict) -> dict:
    if len(d["organizzazioni"]) >= ORGANIZZAZIONI_MAX:
        raise Errore(f"Sono già presenti {ORGANIZZAZIONI_MAX} organizzazioni: è il massimo")
    o = organizzazione_scritta(dati, d)
    o["id"] = id_da_nome(o["nome"], (x["id"] for x in d["organizzazioni"]))
    o["creata"] = int(adesso())
    d["organizzazioni"].append(o)
    try:
        controlla_filtri(d)
    except Errore:
        d["organizzazioni"].remove(o)
        raise
    return o


def trova_organizzazione(d: dict, chi: str) -> dict:
    chi = str(chi or "").strip()
    for o in d["organizzazioni"]:
        if o["id"] == chi or o["nome"].lower() == chi.lower():
            return o
    raise Errore(f"Organizzazione \"{chi}\" non trovata")


def cambia_organizzazione(d: dict, chi: str, dati: dict) -> dict:
    o = trova_organizzazione(d, chi)
    completi = {"nome": o["nome"], "canale": o["canale"], "stazioni": o["stazioni"], "zona": o.get("zona"),
                "tipo": o.get("tipo", "simbolo"), "durata_min": o.get("durata_min", DURATA_PREDEFINITA_MIN),
                "attiva": o.get("attiva", True), "oggetti": o.get("oggetti", True)}
    completi.update({k: v for k, v in dati.items() if k in completi or k == "nominativi"})
    if "nominativi" in dati:
        completi.pop("stazioni", None)
    nuovo = organizzazione_scritta(completi, d, o["id"])
    prima = dict(o)
    o.update(nuovo)
    try:
        controlla_filtri(d)
    except Errore:
        o.clear()
        o.update(prima)
        raise
    return o


def rimuovi_organizzazione(d: dict, chi: str) -> dict:
    o = trova_organizzazione(d, chi)
    d["organizzazioni"] = [x for x in d["organizzazioni"] if x["id"] != o["id"]]
    return o


def modelli_per_aprsis(organizzazioni: List[dict]) -> List[str]:
    """I nominativi da chiedere ad APRS-IS, senza quelli gia' compresi in un asterisco."""
    tutti = sorted({s["nominativo"] for o in organizzazioni if o.get("attiva", True) for s in o.get("stazioni") or []})
    prefissi = sorted({m[:-1] for m in tutti if m.endswith("*")}, key=len)
    tenuti = []
    for m in tutti:
        base = m[:-1] if m.endswith("*") else m
        if any(base.startswith(p) and (base != p or not m.endswith("*")) for p in prefissi):
            continue
        tenuti.append(m)
    return tenuti


def _impacchetta(modelli: List[str], zone: List[str]) -> Tuple[List[str], List[str]]:
    """I filtri dei collegamenti: le zone ("r/LAT/LON/KM") nel primo, poi i nominativi ("b/NOM1/NOM2...") divisi in
    modo che ogni filtro resti entro FILTRO_MAX caratteri. Restituisce i filtri e i nominativi che non ci stanno."""
    filtri: List[List[str]] = [[]]
    for z in zone:
        if len(" ".join(filtri[-1] + [z])) > FILTRO_MAX:
            filtri.append([])
        filtri[-1].append(z)
    budlist: List[str] = []
    fuori: List[str] = []

    def chiudi() -> None:
        if budlist:
            filtri[-1].append("b/" + "/".join(budlist))
            budlist.clear()

    for m in modelli:
        prova = " ".join(filtri[-1] + ["b/" + "/".join(budlist + [m])])
        if len(prova) > FILTRO_MAX:
            chiudi()
            filtri.append([])
        budlist.append(m)
    chiudi()
    testi = [" ".join(f) for f in filtri if f]
    if len(testi) > COLLEGAMENTI_APRSIS_MAX:
        for f in testi[COLLEGAMENTI_APRSIS_MAX:]:
            for termine in f.split():
                fuori += termine[2:].split("/") if termine.startswith("b/") else [termine]
        testi = testi[:COLLEGAMENTI_APRSIS_MAX]
    return testi, fuori


def filtri_aprsis(organizzazioni: List[dict]) -> Tuple[List[str], List[str]]:
    """I filtri per i collegamenti ad APRS-IS e i nominativi che non ci stanno. Di norma si chiedono i soli nominativi
    degli elenchi. Se sono troppi, le organizzazioni che hanno una zona si chiedono per zona: arrivano tutte le
    stazioni della zona e i nominativi si controllano qui (APRS-IS somma i filtri, non li incrocia)."""
    attive = [o for o in organizzazioni if o.get("attiva", True)]
    filtri, fuori = _impacchetta(modelli_per_aprsis(attive), [])
    if not fuori:
        return filtri, []
    zone = sorted({f"r/{o['zona']['lat']:g}/{o['zona']['lon']:g}/{o['zona']['raggio_km']:g}" for o in attive if o.get("zona")})
    return _impacchetta(modelli_per_aprsis([o for o in attive if not o.get("zona")]), zone)


def controlla_filtri(d: dict) -> None:
    _, fuori = filtri_aprsis(d["organizzazioni"])
    if fuori:
        raise Errore(f"Troppi nominativi in tutto per il filtro di APRS-IS ({len(fuori)} non entrerebbero): "
                     "raggrupparli con l'asterisco (IZ2ABC* al posto di IZ2ABC-7 e IZ2ABC-9) oppure indicare una zona "
                     "per le organizzazioni con gli elenchi più lunghi")


def aprsis_scritto(dati: dict) -> dict:
    server = str(dati.get("server", "")).strip().lower()
    if not RE_HOST.match(server):
        raise Errore("Server APRS-IS non valido (esempio: euro.aprs2.net)")
    porta = int(numero(dati.get("porta", 14580), 1, 65535, "Porta di APRS-IS"))
    login = str(dati.get("nominativo", "")).strip().upper()
    if not RE_LOGIN_APRSIS.match(login):
        raise Errore("Nome di accesso ad APRS-IS non valido: da 3 a 9 lettere senza accento o cifre, con un SSID "
                      "facoltativo (esempio: IU2ABC-10)")
    return {"server": server, "porta": porta, "nominativo": login}


def tak_scritto(dati: dict) -> dict:
    server = str(dati.get("server", "")).strip().lower()
    if server and not RE_HOST.match(server):
        raise Errore("Indirizzo del TAK Server non valido (esempio: tak.esempio.org)")
    return {"server": server, "porta": int(numero(dati.get("porta", PORTA_TAK), 1, 65535, "Porta del TAK Server"))}

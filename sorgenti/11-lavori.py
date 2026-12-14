
# ---------------------------------------------------------------------------------------------------------------------
# Le richieste per l'amministratore del server
# ---------------------------------------------------------------------------------------------------------------------
# Il servizio gira senza privilegi. Quello che richiede l'amministratore del server (installare una versione nuova,
# chiedere alla console takit un certificato) lo lascia come richiesta in una cartella; un'unita' di systemd
# (aprs2tak-lavori.path) se ne accorge e lancia "aprs2tak.py lavora" da amministratore, che la esegue. Chi esegue non si
# fida di nulla di quello che trova nella cartella: legge solo richieste dei tipi previsti, con valori controllati.

TMP_DIR = DATI_DIR + "/.tmp"
LAVORO_MAX = 16 << 10
AZIONI_LAVORO = ("aggiorna", "canali", "certificati")
ATTESA_CONSOLE_S = 10 * 60
ESITI_TENUTI = 20


def metti_in_coda(lavoro: dict) -> str:
    """Lascia una richiesta per l'amministratore del server. Restituisce il suo numero."""
    lavoro = dict(lavoro, id=secrets.token_hex(8), quando=round(adesso(), 3))
    for cartella in (TMP_DIR, CODA_DIR, ESITI_DIR):
        os.makedirs(P(cartella), mode=0o700, exist_ok=True)
    scrivi_esito(lavoro, "in_coda", "In attesa")
    tmp = P(f"{TMP_DIR}/{lavoro['id']}.json")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as f:
        json.dump(lavoro, f)
    os.replace(tmp, P(f"{CODA_DIR}/{lavoro['id']}.json"))
    return lavoro["id"]


def scrivi_esito(lavoro: dict, esito: str, messaggio: str) -> None:
    os.makedirs(P(ESITI_DIR), mode=0o700, exist_ok=True)
    proprietario = utente_del_servizio() if os.geteuid() == 0 else None
    if proprietario and not RADICE:
        with contextlib.suppress(OSError):
            os.chown(P(ESITI_DIR), *proprietario)
    scrivi_json(P(f"{ESITI_DIR}/{lavoro['id']}.json"),
                {"id": lavoro["id"], "azione": lavoro["azione"], "da": lavoro.get("da", ""), "esito": esito,
                 "messaggio": messaggio[:600], "quando": round(adesso(), 3), "chiesto": lavoro.get("quando", 0)},
                0o600, proprietario)
    with contextlib.suppress(OSError):
        nomi = sorted(glob.glob(P(ESITI_DIR) + "/*.json"), key=os.path.getmtime)
        for vecchio in nomi[:-ESITI_TENUTI]:
            os.unlink(vecchio)


def esiti_recenti(quanti: int = 8) -> List[dict]:
    r = []
    for f in glob.glob(P(ESITI_DIR) + "/*.json"):
        d = leggi_json(f, 64 << 10)
        if isinstance(d, dict) and RE_LAVORO.match(str(d.get("id", ""))):
            r.append(d)
    return sorted(r, key=lambda d: -float(d.get("quando") or 0))[:quanti]


def leggi_lavoro(percorso: str) -> Optional[dict]:
    if not re.match(r"^[0-9a-f]{16}\.json$", os.path.basename(percorso)):
        return None
    d = leggi_json(percorso, LAVORO_MAX)
    if not isinstance(d, dict) or d.get("id") != os.path.basename(percorso)[:-5] or d.get("azione") not in AZIONI_LAVORO:
        return None
    if not RE_UTENTE_PAGINA.match(str(d.get("da") or "aprs")):
        d["da"] = "aprs"
    if d["azione"] == "aggiorna" and not RE_VERSIONE.match(str(d.get("versione", ""))):
        return None
    return d


def scarica(url: str, massimo: int) -> bytes:
    richiesta = urllib.request.Request(url, headers={"User-Agent": f"aprs2tak/{VERSIONE}"})
    try:
        with urllib.request.urlopen(richiesta, timeout=60) as r:
            dati = r.read(massimo + 1)
    except urllib.error.HTTPError as e:
        raise Errore(f"GitHub risponde {e.code} per {url.rsplit('/', 1)[-1]}")
    except (OSError, ValueError) as e:
        raise Errore(f"impossibile scaricare da GitHub ({type(e).__name__}): verificare il collegamento a internet")
    if len(dati) > massimo:
        raise Errore(f"{url.rsplit('/', 1)[-1]} è troppo grande")
    return dati


def programma_della_release(versione: str) -> bytes:
    """aprs2tak.py di una release, controllato con il SHA256SUMS della stessa release e con la versione scritta dentro."""
    base = f"{GITHUB}/{PROGETTO}/releases/download/v{versione}"
    somme = scarica(f"{base}/SHA256SUMS", 65536).decode("utf-8", "replace")
    attesa = next((r.split()[0].lower() for r in somme.splitlines()
                   if len(r.split()) == 2 and r.split()[1].lstrip("*") == "aprs2tak.py"), "")
    if not re.match(r"^[0-9a-f]{64}$", attesa):
        raise Errore(f"nella release {versione} manca l'impronta di aprs2tak.py (SHA256SUMS)")
    programma = scarica(f"{base}/aprs2tak.py", 8 << 20)
    if hashlib.sha256(programma).hexdigest() != attesa:
        raise Errore("il file scaricato non corrisponde alla sua release (impronta diversa): non viene installato")
    if f'VERSIONE = "{versione}"'.encode() not in programma:
        raise Errore(f"nel file scaricato non c'è scritta la versione {versione}: non viene installato")
    return programma


def aggiorna_da_solo(versione: str) -> str:
    if not piu_nuova(versione, VERSIONE):
        return f"Già alla versione {VERSIONE}: nessuna modifica"
    programma = programma_della_release(versione)
    nuovo = P(PROGRAMMA_DIR + "/nuovo.py")
    scrivi_atomico(nuovo, programma, 0o644)
    try:
        r = subprocess.run([sys.executable or "/usr/bin/python3", "-I", nuovo, "installa", "--aggiorna"],
                           capture_output=True, text=True, timeout=900, cwd="/", stdin=subprocess.DEVNULL)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(nuovo)
    righe = [x for x in (r.stdout + r.stderr).splitlines() if x.strip()]
    if r.returncode != 0:
        raise Errore("aggiornamento non riuscito: " + (righe[-1] if righe else f"codice {r.returncode}"))
    return f"Aggiornato alla versione {versione}"


def impianto_dello_stack(piattaforma: dict) -> dict:
    d = leggi_json(P(piattaforma.get("impianto", "")))
    return d if isinstance(d, dict) else {}


def chiedi_alla_console(piattaforma: dict, modulo: str, azione: str, utente: str) -> str:
    """Mette in coda un pulsante della console takit per conto di chi l'ha chiesto dalla pagina. Restituisce il numero
    dell'operazione nella console."""
    programma = P(piattaforma.get("radice", "") + "/console/takit_console.py")
    if not os.path.isfile(programma):
        raise Errore("console dello stack non trovata")
    comando = [sys.executable or "/usr/bin/python3", programma, "chiedi", "--impianto", P(piattaforma.get("impianto", "")),
               "--modulo", modulo, "--azione", azione, "--utente", utente if RE_UTENTE_PAGINA.match(utente) else "aprs"]
    ambiente = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}
    if RADICE:
        ambiente["TAKIT_PROVA_CHIEDI"] = "1"
    try:
        r = subprocess.run(comando, capture_output=True, text=True, timeout=60, cwd="/", stdin=subprocess.DEVNULL,
                           env=ambiente)
    except (OSError, subprocess.SubprocessError) as e:
        raise Errore(f"la console non risponde ({type(e).__name__})")
    if r.returncode != 0:
        raise Errore("la console non ha accettato la richiesta: " + ((r.stderr or r.stdout).strip().splitlines() or ["errore"])[-1][:200])
    return (r.stdout or "").strip()[:40]


def attendi_la_console(piattaforma: dict, numero: str, attesa: float = ATTESA_CONSOLE_S) -> Tuple[bool, str]:
    """Aspetta che la console finisca l'operazione e restituisce (riuscita, la prima riga del suo riassunto)."""
    lavoro = str(impianto_dello_stack(piattaforma).get("lavoro") or "/var/lib/takit-stack/console")
    if not re.match(r"^[0-9a-f]{16}$", numero):
        return False, "la console non ha dato un numero all'operazione"
    fine = adesso() + attesa
    while adesso() < fine:
        for f in glob.glob(P(lavoro) + f"/pubblico/esiti/*-{numero}.json"):
            e = leggi_json(f, 4 << 20)
            if isinstance(e, dict) and "codice" in e:
                testo = str(e.get("uscita") or "")
                dopo = testo.split("== In breve", 1)[1] if "== In breve" in testo else testo
                riga = next((x.strip() for x in dopo.splitlines() if x.strip() and not x.strip().startswith("==")), "")
                for segno in ("✔ ", "! ", "ERRORE: "):
                    riga = riga[len(segno):] if riga.startswith(segno) else riga
                return e.get("codice") == 0, riga[:400] or ("Fatto" if e.get("codice") == 0 else "Non riuscito")
        time.sleep(2)
    return False, "la console non ha ancora finito: l'esito è nella console, pagina APRS"


def copia_i_canali(piattaforma: dict) -> str:
    lavoro = str(impianto_dello_stack(piattaforma).get("lavoro") or "/var/lib/takit-stack/console")
    d = leggi_json(P(lavoro + "/canali.json"), 1 << 20)
    canali = sorted({c for c in (d.get("canali") or []) if isinstance(c, str) and RE_CANALE.match(c)}, key=str.lower) \
        if isinstance(d, dict) else []
    scrivi_json(P(CANALI), {"quando": d.get("quando", 0) if isinstance(d, dict) else 0, "canali": canali[:200]}, 0o600,
                utente_del_servizio())
    return f"Elenco dei canali aggiornato: {len(canali)}"


def esegui_lavoro(lavoro: dict, piattaforma: dict) -> str:
    stack = nello_stack(piattaforma)
    if lavoro["azione"] == "canali":
        if not stack:
            raise Errore("operazione disponibile solo nello stack takit")
        return copia_i_canali(piattaforma)
    if lavoro["azione"] == "certificati":
        if not stack:
            raise Errore("operazione disponibile solo nello stack takit")
        numero = chiedi_alla_console(piattaforma, "aprs", "certificati", lavoro["da"])
        riuscita, riga = attendi_la_console(piattaforma, numero)
        if not riuscita:
            raise Errore(riga)
        return riga
    if stack:
        for modulo, azione in (("sistema", "aggiornamenti"), ("aprs", "sistema-aggiorna")):
            chiedi_alla_console(piattaforma, modulo, azione, lavoro["da"])
        return (f"Aggiornamento alla {lavoro['versione']} richiesto alla console: l'esito è nella console, pagina APRS. "
                "La pagina si riavvia con la versione nuova")
    return aggiorna_da_solo(lavoro["versione"])


def cmd_lavora(_: argparse.Namespace) -> int:
    if os.geteuid() != 0 and not RADICE:
        print("ERRORE: questo comando lo esegue l'amministratore del server (lo avvia systemd).")
        return 1
    piattaforma = leggi_piattaforma()
    cartella = P(CODA_DIR)
    if not os.path.isdir(cartella):
        return 0
    with Blocco(P(DATI_DIR + "/.blocco-lavori")):
        for nome in sorted(os.listdir(cartella)):
            percorso = os.path.join(cartella, nome)
            lavoro = leggi_lavoro(percorso)
            try:
                if os.path.isdir(percorso) and not os.path.islink(percorso):
                    shutil.rmtree(percorso, ignore_errors=True)
                else:
                    os.unlink(percorso)
            except OSError:
                pass
            if lavoro is None:
                registra(f"lavori: richiesta non valida scartata ({nome[:40]!r})")
                continue
            registra(f"lavori: {lavoro['azione']} chiesto da {lavoro['da']}")
            scrivi_esito(lavoro, "in_corso", "In corso")
            try:
                messaggio = esegui_lavoro(lavoro, piattaforma)
                scrivi_esito(lavoro, "ok", messaggio)
            except Errore as e:
                scrivi_esito(lavoro, "errore", str(e)[:1].upper() + str(e)[1:])
                registra(f"lavori: {lavoro['azione']}: {e}")
            except Exception as e:  # noqa: BLE001 - una richiesta che si rompe non deve fermare le altre
                scrivi_esito(lavoro, "errore", f"Errore imprevisto ({type(e).__name__}): verificare il registro")
                registra(f"lavori: {lavoro['azione']}: errore imprevisto {e!r}")
    return 0


# ---------------------------------------------------------------------------------------------------------------------
# Comandi da terminale
# ---------------------------------------------------------------------------------------------------------------------

PAGINA_INCLUSA: Dict[str, str] = {}  # @@PAGINA@@ (la costruzione mette qui i file della pagina)


def leggi_stato() -> Optional[dict]:
    d = leggi_json(P(STATO), 16 << 20)
    return d if isinstance(d, dict) and isinstance(d.get("quando"), (int, float)) else None


def cmd_stato(a: argparse.Namespace) -> int:
    d = leggi_stato()
    piattaforma = leggi_piattaforma()
    print(f"== aprs2tak {VERSIONE} " + ("nello stack takit" if nello_stack(piattaforma) else "da solo"))
    if d is None:
        print("\n== In breve\nERRORE: stato del servizio non disponibile: il servizio è fermo? "
              "(sudo systemctl status aprs2tak)")
        return 1
    eta = adesso() - d["quando"]
    for c in d.get("aprsis") or []:
        if c.get("collegato"):
            print(f"  APRS-IS: collegato a {c.get('server')} ({c.get('risponde') or 'server'}) da "
                  f"{durata_leggibile(adesso() - (c.get('da') or adesso()))}, {c.get('pacchetti', 0)} pacchetti, "
                  f"{c.get('nominativi', 0)} nominativi nel filtro")
        else:
            print(f"  APRS-IS: non collegato a {c.get('server')}" + (f" ({c['errore']})" if c.get("errore") else ""))
    if not d.get("aprsis"):
        print("  APRS-IS: nessun collegamento (nessun nominativo da ricevere)")
    organizzazioni = d.get("organizzazioni") or []
    sentite_ora = 0
    for o in organizzazioni:
        sentite_ora += int(o.get("sentite_ultima_ora") or 0)
        c, meta = o.get("collegamento"), o.get("certificato") or {}
        tak = ("TAK Server collegato" if c and c.get("collegato") else
               ("TAK Server non collegato" + (f" ({c['errore']})" if c and c.get("errore") else "")) if c else
               "senza certificato")
        print(f"  - {o['nome']} (canale \"{o['canale']}\"{'' if o.get('attiva', True) else ', disattivata'}): "
              f"{o.get('stazioni_in_elenco', 0)} nominativi, {o.get('sentite_ultima_ora', 0)} stazioni sentite "
              f"nell'ultima ora; {tak}" + (f", {c.get('inviati', 0)} posizioni inviate" if c else "")
              + (f"; certificato valido fino al {ora_leggibile(meta['scade'])}" if meta.get("scade") else ""))
    print("\n== In breve")
    if eta > 120:
        print(f"ERRORE: il servizio non aggiorna lo stato da {durata_leggibile(eta)}: verificare con "
              "sudo systemctl status aprs2tak")
        return 1
    problemi = d.get("problemi") or []
    errori = [p for p in problemi if p.get("tipo") == "errore"]
    if errori:
        print("ERRORE: " + "; ".join(p["testo"] for p in errori))
    else:
        print(f"✔ {d.get('generale', {}).get('testo', 'Funziona')}: {len(organizzazioni)} "
              + ("organizzazione" if len(organizzazioni) == 1 else "organizzazioni")
              + f", {sentite_ora} stazioni sentite nell'ultima ora.")
    for p in problemi:
        if p.get("tipo") == "avviso":
            print(f"! {p['testo']}")
    return 1 if errori else 0


def cmd_controlla(_: argparse.Namespace) -> int:
    """Per la sorveglianza: 0 se va tutto bene; l'ultima riga dice perche' no."""
    d = leggi_stato()
    if d is None:
        print("ERRORE: stato del servizio non disponibile: il servizio è fermo?")
        return 1
    eta = adesso() - d["quando"]
    if eta > 120:
        print(f"ERRORE: il servizio non aggiorna lo stato da {durata_leggibile(eta)}")
        return 1
    errori = [p["testo"] for p in d.get("problemi") or [] if p.get("tipo") == "errore"]
    if errori:
        print("ERRORE: " + "; ".join(errori)[:400])
        return 1
    print(f"✔ {d.get('generale', {}).get('testo', 'Funziona')}")
    return 0


def cmd_elenco(a: argparse.Namespace) -> int:
    d = carica_impostazioni()
    if a.json:
        print(json.dumps([{k: v for k, v in o.items()} for o in d["organizzazioni"]], ensure_ascii=False, indent=1))
        return 0
    if a.per_i_certificati:
        # per la console takit: id, canale, impronta del certificato in uso, canale del certificato, programma
        for o in d["organizzazioni"]:
            meta = o.get("certificato") or {}
            impronta = meta.get("impronta", "") if file_del_certificato(o["id"]) else ""
            print("\t".join((o["id"], o["canale"], impronta, str(meta.get("canale", "")), str(meta.get("programma", "")),
                             "attiva" if o.get("attiva", True) else "disattivata")))
        return 0
    if not d["organizzazioni"]:
        print("Nessuna organizzazione.")
        return 0
    for o in d["organizzazioni"]:
        zona = o.get("zona")
        print(f"== {o['nome']} (codice {o['id']}, canale \"{o['canale']}\")"
              + ("" if o.get("attiva", True) else " - disattivata"))
        print(f"  Aspetto sulla mappa: {TIPI_MAPPA.get(o.get('tipo', 'simbolo'), '')}; durata: {o.get('durata_min')} minuti"
              + (f"; zona: {zona['raggio_km']:g} km da {zona['lat']}, {zona['lon']}" if zona else "; nessuna zona"))
        for s in o.get("stazioni") or []:
            print(f"  {s['nominativo']}" + (f"  {s['nome']}" if s.get("nome") else ""))
    return 0


def dati_da_argomenti(a: argparse.Namespace) -> dict:
    dati: Dict[str, Any] = {}
    for chiave in ("nome", "canale", "tipo"):
        if getattr(a, chiave, None) is not None:
            dati[chiave] = getattr(a, chiave)
    if getattr(a, "durata", None) is not None:
        dati["durata_min"] = a.durata
    if getattr(a, "nominativi_da_ingresso", False):
        dati["nominativi"] = sys.stdin.read(256 << 10)
    elif getattr(a, "nominativi", None) is not None:
        dati["nominativi"] = a.nominativi
    if getattr(a, "senza_zona", False):
        dati["zona"] = None
    elif getattr(a, "zona", None) is not None:
        dati["zona"] = a.zona
    if getattr(a, "attiva", None) is not None:
        dati["attiva"] = a.attiva == "si"
    if getattr(a, "oggetti", None) is not None:
        dati["oggetti"] = a.oggetti == "si"
    return dati


def cmd_organizzazione(a: argparse.Namespace) -> int:
    try:
        with impostazioni_da_cambiare() as d:
            if a.azione == "aggiungi":
                o = aggiungi_organizzazione(d, dati_da_argomenti(a))
                fatto = f"✔ Organizzazione \"{o['nome']}\" aggiunta (codice {o['id']}): {len(o['stazioni'])} nominativi."
            elif a.azione == "cambia":
                o = cambia_organizzazione(d, a.chi, dati_da_argomenti(a))
                fatto = f"✔ Organizzazione \"{o['nome']}\" modificata: {len(o['stazioni'])} nominativi."
            else:
                o = rimuovi_organizzazione(d, a.chi)
                fatto = f"✔ Organizzazione \"{o['nome']}\" rimossa."
            o["modificata"] = int(adesso())
        if a.azione == "rimuovi":
            rimuovi_certificato(o["id"])
    except Errore as e:
        print(f"== In breve\nERRORE: {e}. Nessuna modifica.")
        return 1
    print("== In breve\n" + fatto)
    return 0


def cmd_certificato(a: argparse.Namespace) -> int:
    try:
        with impostazioni_da_cambiare() as d:
            o = trova_organizzazione(d, a.chi)
            if a.rimuovi:
                rimuovi_certificato(o["id"])
                o.pop("certificato", None)
                fatto = f"✔ Certificato di \"{o['nome']}\" rimosso."
            else:
                if not a.pacchetto:
                    raise Errore("indicare il file con --pacchetto")
                with open(a.pacchetto, "rb") as f:
                    contenuto = f.read(4 * FILE_MAX + 1)
                password = sys.stdin.readline().rstrip("\n") if a.password_da_ingresso else ""
                pacchetto = leggi_pacchetto(a.pacchetto, contenuto, password)
                if a.canale and not RE_CANALE.match(a.canale):
                    raise Errore("canale non valido")
                if a.programma and not re.match(r"^[A-Za-z][A-Za-z0-9-]{4,39}$", a.programma):
                    raise Errore("nome del programma non valido")
                salva_certificato(o["id"], pacchetto)
                o["certificato"] = metadati_certificato(pacchetto, programma=a.programma or "", canale=a.canale or "")
                fatto = (f"✔ Certificato \"{pacchetto['nome']}\" di \"{o['nome']}\" salvato, valido fino al "
                         f"{ora_leggibile(pacchetto['scade'])}.")
    except (Errore, OSError) as e:
        print(f"ERRORE: {e}")
        return 1
    print(fatto)
    return 0


def cmd_versione(_: argparse.Namespace) -> int:
    print(VERSIONE)
    return 0


def cmd_servizio(_: argparse.Namespace) -> int:
    return Servizio().esegui()


def main(argomenti: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="aprs2tak.py", description=f"aprs2tak {VERSIONE}: posizioni APRS sulla mappa TAK.")
    s = p.add_subparsers(dest="comando", metavar="COMANDO")

    x = s.add_parser("installa", help="installa o aggiorna (da amministratore)")
    x.add_argument("--porta", type=int, default=0, help=f"porta della pagina, da solo (predefinita {PORTA_PAGINA_SOLO})")
    x.add_argument("--solo-locale", action="store_true", help="la pagina risponde solo su questo server (http://127.0.0.1)")
    x.add_argument("--da-rete", action="store_true",
                   help="la pagina risponde da tutta la rete, in https (cosi' alla prima installazione)")
    x.add_argument("--password-da-ingresso", action="store_true", help="legge la password della pagina dall'ingresso")
    x.add_argument("--cambia-password", action="store_true", help="chiede una password nuova per la pagina")
    x.add_argument("--aggiorna", action="store_true", help="porta un'installazione esistente a questa versione")
    x.add_argument("--takit-stack", action="store_true", help="dentro lo stack takit (lo usa il modulo APRS della console)")
    x.add_argument("--dominio", default="", help="con --takit-stack: il dominio dello stack")
    x.add_argument("--takit-radice", default="", help="con --takit-stack: la cartella dello stack")
    x.add_argument("--takit-impianto", default="", help="con --takit-stack: il file dell'impianto dello stack")
    x.set_defaults(funzione=cmd_installa)

    x = s.add_parser("disinstalla", help="rimuove il programma (i dati restano, salvo --cancella-i-dati)")
    x.add_argument("--si", action="store_true", help="conferma la rimozione")
    x.add_argument("--cancella-i-dati", action="store_true", help="cancella anche organizzazioni e certificati")
    x.set_defaults(funzione=cmd_disinstalla)

    x = s.add_parser("stato", help="stato dei collegamenti e delle organizzazioni")
    x.set_defaults(funzione=cmd_stato)
    x = s.add_parser("controlla", help="per la sorveglianza: esce con 0 se funziona")
    x.set_defaults(funzione=cmd_controlla)

    x = s.add_parser("elenco", help="organizzazioni e nominativi")
    x.add_argument("--json", action="store_true", help="in formato JSON, per altri programmi")
    x.add_argument("--per-i-certificati", action="store_true", help=argparse.SUPPRESS)
    x.set_defaults(funzione=cmd_elenco)

    x = s.add_parser("organizzazione", help="aggiunge, cambia o rimuove un'organizzazione")
    o = x.add_subparsers(dest="azione", metavar="AZIONE", required=True)
    for nome in ("aggiungi", "cambia", "rimuovi"):
        y = o.add_parser(nome, help={"aggiungi": "aggiunge un'organizzazione", "cambia": "cambia un'organizzazione",
                                     "rimuovi": "rimuove un'organizzazione e il suo certificato"}[nome])
        if nome != "aggiungi":
            y.add_argument("chi", help="codice o nome dell'organizzazione")
        if nome != "rimuovi":
            y.add_argument("--nome", help="il nome mostrato sulla pagina e sulla mappa")
            y.add_argument("--canale", help="il canale TAK in cui scrive il certificato dell'organizzazione")
            y.add_argument("--nominativi", help="separati da una virgola, oppure una riga per stazione")
            y.add_argument("--nominativi-da-ingresso", action="store_true", help="un nominativo per riga dall'ingresso")
            y.add_argument("--zona", help="latitudine, longitudine e raggio in km: \"45.82 8.83 60\"")
            y.add_argument("--senza-zona", action="store_true", help="rimuove la zona: tutte le posizioni")
            y.add_argument("--tipo", choices=sorted(TIPI_MAPPA), help="aspetto sulla mappa (predefinito: simbolo)")
            y.add_argument("--durata", type=int, help="minuti sulla mappa dopo l'ultima posizione")
            y.add_argument("--attiva", choices=("si", "no"), help="no: l'organizzazione resta, senza ricevere")
            y.add_argument("--oggetti", choices=("si", "no"), help="anche gli oggetti messi dalle stazioni")
        y.set_defaults(funzione=cmd_organizzazione)

    x = s.add_parser("certificato", help="carica o rimuove il certificato di un'organizzazione")
    x.add_argument("chi", help="codice o nome dell'organizzazione")
    x.add_argument("--pacchetto", help="file .zip, .p12 o .pem")
    x.add_argument("--password-da-ingresso", action="store_true", help="legge la password del file dall'ingresso")
    x.add_argument("--programma", default="", help=argparse.SUPPRESS)
    x.add_argument("--canale", default="", help=argparse.SUPPRESS)
    x.add_argument("--rimuovi", action="store_true", help="rimuove il certificato dell'organizzazione")
    x.set_defaults(funzione=cmd_certificato)

    x = s.add_parser("password", help="cambia la password della pagina (da solo)")
    x.add_argument("--password-da-ingresso", action="store_true", help="legge la password nuova dall'ingresso")
    x.set_defaults(funzione=cmd_password)

    x = s.add_parser("esporta", help="salva organizzazioni e certificati in un archivio")
    x.add_argument("file", help="l'archivio da scrivere (.tar, contiene le chiavi: da custodire)")
    x.set_defaults(funzione=cmd_esporta)
    x = s.add_parser("rimetti", help="ripristina un archivio fatto con esporta")
    x.add_argument("file", help="l'archivio fatto con esporta")
    x.set_defaults(funzione=cmd_rimetti)

    for nome, funzione, aiuto in (("servizio", cmd_servizio, "il servizio (lo avvia systemd)"),
                                  ("lavora", cmd_lavora, "le richieste della pagina (lo avvia systemd)"),
                                  ("versione", cmd_versione, "la versione del programma")):
        x = s.add_parser(nome, help=aiuto)
        x.set_defaults(funzione=funzione)

    a = p.parse_args(argomenti)
    if not getattr(a, "funzione", None):
        p.print_help()
        return 0
    return int(a.funzione(a) or 0)


if __name__ == "__main__":
    sys.exit(main())

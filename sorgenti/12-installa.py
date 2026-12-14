
# ---------------------------------------------------------------------------------------------------------------------
# Installazione, aggiornamento, disinstallazione, backup
# ---------------------------------------------------------------------------------------------------------------------

UNITA = {
    SERVIZIO: """[Unit]
Description=aprs2tak: posizioni APRS sulla mappa TAK
Documentation={sorgente}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={utente}
Group={utente}
ExecStart={python} -I {programma} servizio
Restart=always
RestartSec=5
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths={dati}
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native
CapabilityBoundingSet=
AmbientCapabilities=
MemoryMax=256M
TasksMax=64

[Install]
WantedBy=multi-user.target
""",
    LAVORI_PATH: """[Unit]
Description=aprs2tak: richieste per l'amministratore del server

[Path]
DirectoryNotEmpty={dati}/coda

[Install]
WantedBy=multi-user.target
""",
    LAVORI_SERVIZIO: """[Unit]
Description=aprs2tak: esecuzione delle richieste per l'amministratore del server

[Service]
Type=oneshot
ExecStart={python} -I {programma} lavora
TimeoutStartSec=20min
""",
}


def riga(segno: str, testo: str) -> None:
    print(f"  {SEGNI.get(segno, '')}{testo}" if segno != "errore" else f"ERRORE: {testo}", flush=True)


def comando_di_sistema(argomenti: List[str], timeout: int = 120) -> Tuple[int, str]:
    if RADICE:
        return 0, ""
    try:
        r = subprocess.run(argomenti, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)
    return r.returncode, (r.stdout + r.stderr).strip()


def crea_utente() -> None:
    if RADICE:
        return
    try:
        pwd.getpwnam(UTENTE)
        riga("ok", f"utente di sistema \"{UTENTE}\" presente")
        return
    except KeyError:
        pass
    shell = "/usr/sbin/nologin" if os.path.exists("/usr/sbin/nologin") else "/bin/false"
    codice, testo = comando_di_sistema(["useradd", "--system", "--user-group", "--home-dir", DATI_DIR, "--no-create-home",
                                        "--shell", shell, "--comment", "aprs2tak", UTENTE])
    if codice != 0:
        raise Errore(f"impossibile creare l'utente di sistema {UTENTE}: {testo[-200:]}")
    riga("ok", f"utente di sistema \"{UTENTE}\" creato (senza accesso al terminale)")


def prepara_cartelle() -> None:
    proprietario = utente_del_servizio()
    gruppo = proprietario[1] if proprietario else None
    for cartella, modo, chi in ((PROGRAMMA_DIR, 0o755, None), (CONFIG_DIR, 0o750, (0, gruppo)), (DATI_DIR, 0o700, proprietario),
                                (CERTIFICATI_DIR, 0o700, proprietario), (CODA_DIR, 0o700, proprietario),
                                (ESITI_DIR, 0o700, proprietario), (TMP_DIR, 0o700, proprietario),
                                (ASPETTO_DIR, 0o700, proprietario), (PAGINA_TLS_DIR, 0o700, proprietario)):
        os.makedirs(P(cartella), mode=modo, exist_ok=True)
        os.chmod(P(cartella), modo)
        if chi and not RADICE and chi[1] is not None:
            os.chown(P(cartella), chi[0], chi[1])
    blocco = P(BLOCCO_FILE)                  # lo apre anche il servizio: deve essere suo
    os.close(os.open(blocco, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600))
    if proprietario and not RADICE:
        os.chown(blocco, *proprietario)
        # i dati rimessi da una copia di sicurezza prima di questa installazione (lo stack li rimette con il modulo
        # spento, poi lo reinstalla) possono essere dell'amministratore: il servizio li deve poter leggere
        for cartella, _, file in os.walk(P(DATI_DIR)):
            for x in [cartella] + [os.path.join(cartella, f) for f in file]:
                with contextlib.suppress(OSError):
                    if not os.path.islink(x):
                        os.chown(x, *proprietario, follow_symlinks=False)


def copia_il_programma() -> bool:
    """Mette questo file al suo posto. Tiene la versione di prima per poter tornare indietro. True se e' cambiato."""
    with open(os.path.abspath(__file__), "rb") as f:
        nuovo = f.read()
    segnaposto = ("@@" + "VERSIONE" + "@@").encode()      # scritto a pezzi: la costruzione sostituisce quello intero
    if f'VERSIONE = "{VERSIONE}"'.encode() not in nuovo or segnaposto in nuovo:
        raise Errore("questo file non è un aprs2tak.py costruito: scaricarlo dalla release su GitHub")
    destinazione = P(PROGRAMMA)
    try:
        with open(destinazione, "rb") as f:
            vecchio = f.read()
    except OSError:
        vecchio = b""
    if vecchio == nuovo:
        riga("ok", f"programma {VERSIONE} già al suo posto ({PROGRAMMA})")
        return False
    if vecchio:
        scrivi_atomico(P(PRECEDENTE), vecchio, 0o644)
    scrivi_atomico(destinazione, nuovo, 0o644)
    riga("ok", f"programma {VERSIONE} in {PROGRAMMA}")
    return True


def copia_l_aspetto(radice: str) -> None:
    """Nello stack: colori, caratteri e figura della console, per una pagina coerente con il resto."""
    proprietario = utente_del_servizio()
    tema = leggi_json(P(radice + "/marca/tema.json"), 64 << 10)
    if not isinstance(tema, dict):
        riga("avviso", "aspetto della console non trovato: la pagina usa i colori di fabbrica")
        return
    scrivi_json(P(ASPETTO_DIR + "/tema.json"), tema, 0o600, proprietario)
    os.makedirs(P(ASPETTO_DIR + "/caratteri"), mode=0o700, exist_ok=True)
    if proprietario and not RADICE:
        os.chown(P(ASPETTO_DIR + "/caratteri"), *proprietario)
    copiati = 0
    for f in tema.get("caratteri") or []:
        file = str(f.get("file", "")) if isinstance(f, dict) else ""
        if re.match(r"^caratteri/[A-Za-z0-9._-]{1,80}\.woff2$", file) and os.path.isfile(P(radice + "/marca/" + file)):
            with open(P(radice + "/marca/" + file), "rb") as x:
                scrivi_atomico(P(ASPETTO_DIR + "/" + file), x.read(4 << 20), 0o600, proprietario)
            copiati += 1
    icona = P(radice + "/marca/icone/aprs.svg")
    if os.path.isfile(icona):
        with open(icona, "rb") as x:
            scrivi_atomico(P(ASPETTO_DIR + "/icona.svg"), x.read(256 << 10), 0o600, proprietario)
    riga("ok", f"aspetto della console copiato ({copiati} caratteri)")


def certificato_della_pagina() -> bool:
    """Da solo: un certificato del server stesso per la pagina in https. False se openssl manca."""
    crt, key = P(PAGINA_TLS_DIR + "/pagina.crt"), P(PAGINA_TLS_DIR + "/pagina.key")
    if os.path.isfile(crt) and os.path.isfile(key):
        riga("ok", "certificato della pagina presente")
        return True
    if not shutil.which("openssl"):
        riga("avviso", "openssl non presente: la pagina risponde solo su questo server (http://127.0.0.1)")
        return False
    nome = socket.gethostname() or "aprs2tak"
    nomi = [f"DNS:{nome}", "DNS:localhost", "IP:127.0.0.1"]
    if not re.match(r"^[A-Za-z0-9.-]{1,63}$", nome):
        nome, nomi = "aprs2tak", ["DNS:localhost", "IP:127.0.0.1"]
    codice, _, errore = openssl(["req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                                 "-keyout", key, "-out", crt, "-days", "3650", "-subj", f"/CN={nome}",
                                 "-addext", "subjectAltName=" + ",".join(nomi)])
    if codice != 0:
        riga("avviso", f"certificato della pagina non creato ({errore.strip()[-120:]}): la pagina risponde solo su 127.0.0.1")
        return False
    proprietario = utente_del_servizio()
    for f in (crt, key):
        os.chmod(f, 0o600)
        if proprietario and not RADICE:
            os.chown(f, *proprietario)
    riga("ok", "certificato della pagina creato (del server stesso: il browser lo segnala la prima volta)")
    return True


def chiedi_password(da_ingresso: bool) -> str:
    if da_ingresso:
        password = sys.stdin.readline().rstrip("\n")
    else:
        if not sys.stdin.isatty():
            raise Errore("serve la password della pagina: rilanciare il comando da un terminale, oppure con "
                         "--password-da-ingresso")
        print("\nPassword della pagina di aprs2tak: almeno 12 caratteri, non ovvia.")
        password = getpass.getpass("Password: ")
        if getpass.getpass("La stessa password, di nuovo: ") != password:
            raise Errore("le due password non coincidono: nessuna modifica")
    difetto = difetto_password(password)
    if difetto:
        raise Errore(difetto)
    return password


def imposta_password(password: str) -> None:
    with impostazioni_da_cambiare() as d:
        d.setdefault("accesso", {})["impronta"] = impronta_password(password)


def scrivi_le_unita() -> None:
    valori = {"sorgente": SORGENTE, "utente": UTENTE, "python": sys.executable or "/usr/bin/python3",
              "programma": PROGRAMMA, "dati": DATI_DIR}
    os.makedirs(P(UNITA_DIR), exist_ok=True)
    for nome, modello in UNITA.items():
        scrivi_atomico(P(f"{UNITA_DIR}/{nome}"), modello.format(**valori).encode(), 0o644)
    comando_di_sistema(["systemctl", "daemon-reload"])
    riga("ok", "servizi di sistema scritti (aprs2tak, aprs2tak-lavori)")


def indirizzo_di_controllo(piattaforma: dict) -> str:
    if nello_stack(piattaforma):
        return f"http://127.0.0.1:{piattaforma.get('porta', PORTA_PAGINA_STACK)}/api/salute"
    https = piattaforma.get("https") and os.path.isfile(P(PAGINA_TLS_DIR + "/pagina.crt"))
    return f"{'https' if https else 'http'}://127.0.0.1:{piattaforma.get('porta', PORTA_PAGINA_SOLO)}/api/salute"


def risponde_la_versione(piattaforma: dict, versione: str, attesa: float = 40) -> bool:
    contesto = ssl.create_default_context()
    contesto.check_hostname = False
    contesto.verify_mode = ssl.CERT_NONE           # e' il server stesso: si controlla solo che risponda
    fine = adesso() + attesa
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=contesto))
    while adesso() < fine:
        try:
            with apri.open(indirizzo_di_controllo(piattaforma), timeout=5) as r:
                if json.loads(r.read(4096).decode()).get("versione") == versione:
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(1)
    return False


def avvia_e_controlla(piattaforma: dict, cambiato: bool) -> None:
    if RADICE:
        return
    comando_di_sistema(["systemctl", "enable", LAVORI_PATH, SERVIZIO])
    comando_di_sistema(["systemctl", "start", LAVORI_PATH])
    comando_di_sistema(["systemctl", "restart", SERVIZIO])
    if risponde_la_versione(piattaforma, VERSIONE):
        riga("ok", f"servizio avviato: risponde la versione {VERSIONE}")
        return
    _, registro = comando_di_sistema(["journalctl", "-u", SERVIZIO, "-n", "8", "--no-pager", "-o", "cat"])
    if cambiato and os.path.isfile(P(PRECEDENTE)):
        shutil.copyfile(P(PRECEDENTE), P(PROGRAMMA))
        comando_di_sistema(["systemctl", "restart", SERVIZIO])
        raise Errore("la versione nuova non è partita ed è stata ripristinata la precedente. Ultime righe del registro:\n"
                     + registro[-800:])
    raise Errore("il servizio non risponde. Ultime righe del registro:\n" + registro[-800:])


def cmd_installa(a: argparse.Namespace) -> int:
    try:
        return _installa(a)
    except Errore as e:
        print(f"\n== In breve\nERRORE: {e}")
        return 1


def _installa(a: argparse.Namespace) -> int:
    if os.geteuid() != 0 and not RADICE:
        raise Errore("l'installazione la esegue l'amministratore del server: sudo python3 aprs2tak.py installa")
    if sys.version_info < (3, 10):
        raise Errore("serve Python 3.10 o successivo")
    if not RADICE and not shutil.which("systemctl"):
        raise Errore("serve un sistema con systemd (Debian, Ubuntu, Raspberry Pi OS)")
    prima = leggi_json(P(PIATTAFORMA))
    prima = prima if isinstance(prima, dict) and prima.get("modo") in (MODO_SOLO, MODO_STACK) else None
    if a.aggiorna:
        if not prima:
            raise Errore("aprs2tak non è installato su questo server: eseguire \"installa\" senza --aggiorna")
        piattaforma = dict(prima)
    elif a.takit_stack:
        if not (RE_DOMINIO.match(a.dominio or "") and "." in a.dominio):
            raise Errore("con --takit-stack serve --dominio (il dominio dello stack, per esempio takit.org)")
        for nome, valore in (("--takit-radice", a.takit_radice), ("--takit-impianto", a.takit_impianto)):
            if not RE_PERCORSO.match(valore or ""):
                raise Errore(f"con --takit-stack serve {nome} con un percorso completo")
        if not os.path.isfile(P(a.takit_radice + "/console/takit_console.py")) or not os.path.isfile(P(a.takit_impianto)):
            raise Errore("stack takit non trovato nei percorsi indicati")
        if prima and prima["modo"] != MODO_STACK:
            raise Errore("aprs2tak è già installato da solo su questo server: per portarlo nello stack prima "
                         "\"sudo python3 /opt/aprs2tak/aprs2tak.py disinstalla --si\" (organizzazioni ed elenchi restano)")
        piattaforma = {"modo": MODO_STACK, "porta": PORTA_PAGINA_STACK, "dominio": a.dominio, "radice": a.takit_radice,
                       "impianto": a.takit_impianto,
                       "tak": {"indirizzo": "127.0.0.1", "porta": PORTA_TAK, "nome": f"takserver.{a.dominio}"}}
    else:
        if prima and prima["modo"] != MODO_SOLO:
            raise Errore("aprs2tak su questo server è un modulo dello stack takit: si installa e si aggiorna dalla console")
        if a.solo_locale and a.da_rete:
            raise Errore("--solo-locale e --da-rete insieme: sceglierne uno")
        # reinstallando senza indicarlo, la pagina resta raggiungibile come prima
        locale = a.solo_locale or (bool(prima) and not a.da_rete and (prima or {}).get("indirizzo") == "127.0.0.1")
        piattaforma = {"modo": MODO_SOLO, "porta": a.porta or (prima or {}).get("porta") or PORTA_PAGINA_SOLO,
                       "indirizzo": "127.0.0.1" if locale else "0.0.0.0", "https": not locale}
    stack = piattaforma["modo"] == MODO_STACK
    print(f"== aprs2tak {VERSIONE}: " + ("aggiornamento" if a.aggiorna else "installazione")
          + (" nello stack takit" if stack else " da solo"), flush=True)
    password = ""
    if not stack and (not (carica_impostazioni().get("accesso") or {}).get("impronta") or a.cambia_password):
        password = chiedi_password(a.password_da_ingresso)
    crea_utente()
    prepara_cartelle()
    cambiato = copia_il_programma()
    if not os.path.isfile(P(IMPOSTAZIONI)):
        with impostazioni_da_cambiare():
            pass
    if password:
        imposta_password(password)
        riga("ok", "password della pagina impostata")
    if stack:
        copia_l_aspetto(piattaforma["radice"])
    elif piattaforma.get("https") and not certificato_della_pagina():
        piattaforma.update(https=False, indirizzo="127.0.0.1")
    piattaforma.update(versione=VERSIONE, installata=int(adesso()))
    gruppo = utente_del_servizio()
    scrivi_json(P(PIATTAFORMA), piattaforma, 0o640, (0, gruppo[1]) if gruppo else None)
    scrivi_le_unita()
    avvia_e_controlla(piattaforma, cambiato)
    print("\n== In breve")
    print(f"✔ aprs2tak {VERSIONE} " + ("aggiornato" if a.aggiorna else "installato")
          + (" nello stack takit: la pagina si apre dalla console, modulo APRS" if stack else ""))
    if not stack:
        protocollo = "https" if piattaforma.get("https") else "http"
        dove = "127.0.0.1" if piattaforma.get("indirizzo") == "127.0.0.1" else (socket.gethostname() or "<indirizzo del server>")
        print(f"  Pagina: {protocollo}://{dove}:{piattaforma['porta']}/")
        if not a.aggiorna:
            print("  Dalla pagina: aggiungere un'organizzazione, scrivere i nominativi, caricare il suo certificato.")
    return 0


def cmd_disinstalla(a: argparse.Namespace) -> int:
    if os.geteuid() != 0 and not RADICE:
        print("ERRORE: la disinstallazione la esegue l'amministratore del server (sudo).")
        return 1
    if not a.si:
        print("Per disinstallare aggiungere --si. Organizzazioni, elenchi e certificati restano in " + DATI_DIR
              + " (per cancellarli anche: --cancella-i-dati).")
        return 2
    print("== Disinstallazione di aprs2tak")
    comando_di_sistema(["systemctl", "disable", "--now", LAVORI_PATH, SERVIZIO])
    comando_di_sistema(["systemctl", "stop", LAVORI_SERVIZIO])
    for nome in UNITA:
        with contextlib.suppress(OSError):
            os.unlink(P(f"{UNITA_DIR}/{nome}"))
    comando_di_sistema(["systemctl", "daemon-reload"])
    riga("ok", "servizi fermati e rimossi")
    shutil.rmtree(P(PROGRAMMA_DIR), ignore_errors=True)
    shutil.rmtree(P(CONFIG_DIR), ignore_errors=True)
    riga("ok", "programma rimosso")
    if a.cancella_i_dati:
        shutil.rmtree(P(DATI_DIR), ignore_errors=True)
        comando_di_sistema(["userdel", UTENTE])
        riga("ok", "dati e utente di sistema rimossi")
    else:
        riga("ok", f"organizzazioni, elenchi e certificati conservati in {DATI_DIR}")
    print("\n== In breve\n✔ aprs2tak disinstallato.")
    return 0


DA_SALVARE = ("impostazioni.json", "certificati", "avvisi.json", "pagina-tls")


def cmd_esporta(a: argparse.Namespace) -> int:
    """Organizzazioni, elenchi, certificati e impostazioni in un archivio .tar (per i backup)."""
    base = P(DATI_DIR)
    if not os.path.isfile(os.path.join(base, "impostazioni.json")):
        print("ERRORE: impostazioni di aprs2tak non trovate: il programma è installato?")
        return 1
    # l'archivio contiene le chiavi dei certificati: leggibile solo dall'amministratore fin dal primo byte
    fd = os.open(a.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "wb") as f, tarfile.open(fileobj=f, mode="w") as t:
        for nome in DA_SALVARE:
            percorso = os.path.join(base, nome)
            if os.path.exists(percorso):
                t.add(percorso, arcname=nome, recursive=True)
    print(f"✔ impostazioni e certificati di aprs2tak salvati ({len(carica_impostazioni()['organizzazioni'])} organizzazioni)")
    return 0


def cmd_rimetti(a: argparse.Namespace) -> int:
    """Ripristina quello che "esporta" ha salvato. Se qualcosa non va, i dati restano come prima."""
    try:
        with tarfile.open(a.file, "r") as t:
            membri = t.getmembers()
            for m in membri:
                primo = m.name.split("/")[0]
                if (m.name.startswith("/") or ".." in m.name.split("/") or primo not in DA_SALVARE
                        or not (m.isfile() or m.isdir())):
                    print(f"ERRORE: l'archivio contiene un file inatteso ({m.name[:80]}): nessuna modifica")
                    return 1
            with tempfile.TemporaryDirectory(dir=P(DATI_DIR), prefix=".rimetti-") as tmp:
                for m in membri:
                    destinazione = os.path.join(tmp, m.name)
                    if m.isdir():
                        os.makedirs(destinazione, mode=0o700, exist_ok=True)
                        continue
                    os.makedirs(os.path.dirname(destinazione), mode=0o700, exist_ok=True)
                    sorgente = t.extractfile(m)
                    if sorgente is None:
                        continue
                    with open(os.open(destinazione, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                        shutil.copyfileobj(sorgente, f)
                proprietario = utente_del_servizio()
                for nome in DA_SALVARE:
                    nuovo, vecchio = os.path.join(tmp, nome), P(f"{DATI_DIR}/{nome}")
                    if not os.path.exists(nuovo):
                        continue
                    if os.path.isdir(vecchio):
                        shutil.rmtree(vecchio)
                    elif os.path.exists(vecchio):
                        os.unlink(vecchio)
                    os.rename(nuovo, vecchio)
                    if proprietario and not RADICE:
                        for cartella, cartelle, file in os.walk(vecchio):
                            os.chown(cartella, *proprietario)
                            for x in file:
                                os.chown(os.path.join(cartella, x), *proprietario)
                        if os.path.isfile(vecchio):
                            os.chown(vecchio, *proprietario)
    except (tarfile.TarError, OSError) as e:
        print(f"ERRORE: l'archivio non si legge ({type(e).__name__}): nessuna modifica")
        return 1
    print(f"✔ impostazioni e certificati di aprs2tak ripristinati ({len(carica_impostazioni()['organizzazioni'])} organizzazioni)")
    return 0


def cmd_password(a: argparse.Namespace) -> int:
    if nello_stack():
        print("ERRORE: nello stack takit la pagina usa il login dello stack: nessuna password da impostare.")
        return 1
    try:
        imposta_password(chiedi_password(a.password_da_ingresso))
    except Errore as e:
        print(f"ERRORE: {e}")
        return 1
    print("✔ Password della pagina cambiata: le sessioni aperte sono state chiuse.")
    return 0

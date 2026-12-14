
# ---------------------------------------------------------------------------------------------------------------------
# Collegamenti: APRS-IS (in arrivo) e TAK Server (in uscita, uno per organizzazione), e lo smistamento tra i due
# ---------------------------------------------------------------------------------------------------------------------

ATTESA_SILENZIO_APRSIS = 90          # APRS-IS manda una riga di servizio ogni 20 secondi: oltre, il collegamento e' perso
INTERVALLO_PING_TAK = 30
INTERVALLO_MINIMO_S = 5              # la stessa stazione, nella stessa posizione, non si manda piu' spesso di cosi'
DOPPIONI_S = 30
EVENTO_VECCHIO_S = 600
STAZIONI_TENUTE = 300
STAZIONI_DIMENTICATE_DOPO_S = 7 * 86400


def tieni_vivo(s: socket.socket) -> None:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for nome, valore in (("TCP_KEEPIDLE", 60), ("TCP_KEEPINTVL", 20), ("TCP_KEEPCNT", 3)):
        if hasattr(socket, nome):
            with contextlib.suppress(OSError):
                s.setsockopt(socket.IPPROTO_TCP, getattr(socket, nome), valore)


def spiega_errore_di_rete(e: BaseException) -> str:
    """Il motivo di un collegamento non riuscito, in chiaro e con il rimedio quando c'e'; chi lo mostra dice dove."""
    if isinstance(e, Errore):
        return str(e)
    if isinstance(e, socket.gaierror):
        return "indirizzo non trovato, verificare il nome e il collegamento a internet"
    if isinstance(e, ConnectionRefusedError):
        return "collegamento rifiutato, porta chiusa o servizio fermo"
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "nessuna risposta"
    if isinstance(e, ssl.SSLCertVerificationError):
        return "server non riconosciuto dall'autorità del certificato caricato: il certificato è di un altro TAK Server?"
    if isinstance(e, ssl.SSLError):
        testo = str(e).lower()
        if any(x in testo for x in ("certificate unknown", "bad certificate", "certificate revoked", "unknown ca",
                                    "certificate required", "access denied", "certificate expired")):
            return "certificato rifiutato dal server: non registrato, revocato o scaduto"
        return f"collegamento cifrato non riuscito ({e.reason or 'errore TLS'})"
    if isinstance(e, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, EOFError)):
        return "collegamento chiuso dal server"
    if isinstance(e, OSError):
        return f"collegamento non riuscito ({e.strerror or type(e).__name__})"
    return f"errore imprevisto nel collegamento ({type(e).__name__})"


class ClienteAprsIs(threading.Thread):
    """Un collegamento ad APRS-IS in sola lettura (password -1), con il suo filtro. Si ricollega da solo."""

    def __init__(self, indice: int, server: str, porta: int, login: str, filtro: str, consegna: Callable[[str], None]):
        super().__init__(daemon=True, name=f"aprsis-{indice}")
        self.server, self.porta, self.filtro, self.consegna = server, porta, filtro, consegna
        # i collegamenti in piu' (filtri lunghi) con SSID da 91 in su: nessuna stazione radio puo' averli
        self.login = login if indice == 0 else f"{login.split('-')[0]}-{90 + indice}"
        self.fermo = threading.Event()
        self.presa: Optional[socket.socket] = None
        self.stato: Dict[str, Any] = {"server": f"{server}:{porta}", "collegato": False, "da": None, "ultimo": None,
                                      "pacchetti": 0, "errore": "", "caduto_da": adesso(), "risponde": "",
                                      "nominativi": len(filtro[2:].split("/")) if filtro else 0}

    def ferma(self) -> None:
        self.fermo.set()
        presa = self.presa
        if presa is not None:
            with contextlib.suppress(OSError):
                presa.shutdown(socket.SHUT_RDWR)
            with contextlib.suppress(OSError):
                presa.close()

    def run(self) -> None:
        attesa = 5.0
        while not self.fermo.is_set():
            inizio = adesso()
            try:
                self._sessione()
            except Exception as e:  # noqa: BLE001 - qualunque guasto: si riprova
                if not self.fermo.is_set():
                    self.stato["errore"] = spiega_errore_di_rete(e)
                    registra(f"APRS-IS {self.server}: {self.stato['errore']}")
            if self.stato["collegato"]:
                self.stato["caduto_da"] = adesso()
            self.stato["collegato"] = False
            if adesso() - inizio > 300:
                attesa = 5.0
            self.fermo.wait(attesa)
            attesa = min(attesa * 2, 120.0)

    def _sessione(self) -> None:
        s = socket.create_connection((self.server, self.porta), timeout=20)
        self.presa = s
        try:
            tieni_vivo(s)
            s.settimeout(ATTESA_SILENZIO_APRSIS)
            f = s.makefile("rb")
            benvenuto = f.readline(1024)
            if not benvenuto.startswith(b"#"):
                raise Errore("risposta inattesa dal server")
            accesso = f"user {self.login} pass -1 vers aprs2tak {VERSIONE}" + (f" filter {self.filtro}" if self.filtro else "")
            s.sendall((accesso + "\r\n").encode("ascii"))
            while True:
                riga = f.readline(1024)
                if not riga:
                    raise ConnectionResetError()
                if riga.startswith(b"# logresp"):
                    testo = riga.decode("utf-8", "replace").strip()
                    if "unverified" not in testo and "verified" not in testo:
                        raise Errore(f"accesso rifiutato dal server ({testo[:120]})")
                    m = re.search(r"server (\S+)", testo)
                    self.stato["risponde"] = m.group(1) if m else ""
                    break
            self.stato.update(collegato=True, da=adesso(), errore="")
            registra(f"APRS-IS: collegato a {self.server} ({self.stato['risponde'] or 'server sconosciuto'}), "
                     f"{self.stato['nominativi']} nominativi nel filtro")
            while not self.fermo.is_set():
                riga = f.readline(1100)
                if not riga:
                    raise ConnectionResetError()
                self.stato["ultimo"] = adesso()
                if riga.startswith(b"#"):
                    continue
                self.stato["pacchetti"] += 1
                self.consegna(decodifica_riga(riga))
        finally:
            self.presa = None
            with contextlib.suppress(OSError):
                s.close()


def contesto_tak(certificato: str, chiave: str, autorita: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certificato, chiave)
    ctx.load_verify_locations(autorita)
    # L'autorita' e' quella privata del TAK Server: firma solo i suoi certificati, quindi riconoscerla basta. Il nome
    # scritto nel certificato del TAK Server spesso non e' quello pubblico (per esempio "takserver").
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED
    if hasattr(ssl, "VERIFY_X509_PARTIAL_CHAIN"):
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    return ctx


class ClienteTak(threading.Thread):
    """Il collegamento di un'organizzazione con il TAK Server, con il suo certificato. Manda gli eventi in coda;
    quello che il TAK Server manda indietro si legge e si scarta. Si ricollega da solo."""

    CODA_MAX = 1000

    def __init__(self, oid: str, host: str, porta: int, nome_server: str, file_cert: Tuple[str, str, str]):
        super().__init__(daemon=True, name=f"tak-{oid}")
        self.oid, self.host, self.porta, self.nome_server, self.file_cert = oid, host, porta, nome_server, file_cert
        self.coda: "queue.Queue[Tuple[float, bytes]]" = queue.Queue(self.CODA_MAX)
        self.fermo = threading.Event()
        self.presa: Optional[socket.socket] = None
        self.stato: Dict[str, Any] = {"collegato": False, "da": None, "errore": "", "inviati": 0, "ultimo_invio": None,
                                      "caduto_da": adesso(), "scartati": 0, "server": f"{nome_server or host}:{porta}"}

    def invia(self, evento: bytes) -> None:
        voce = (adesso(), evento)
        try:
            self.coda.put_nowait(voce)
        except queue.Full:
            with contextlib.suppress(queue.Empty):
                self.coda.get_nowait()
            self.stato["scartati"] += 1
            with contextlib.suppress(queue.Full):
                self.coda.put_nowait(voce)

    def ferma(self) -> None:
        self.fermo.set()
        presa = self.presa
        if presa is not None:
            with contextlib.suppress(OSError):
                presa.close()

    def run(self) -> None:
        attesa = 5.0
        while not self.fermo.is_set():
            inizio = adesso()
            try:
                self._sessione()
            except Exception as e:  # noqa: BLE001
                if not self.fermo.is_set():
                    self.stato["errore"] = spiega_errore_di_rete(e)
                    registra(f"TAK, {self.oid}: {self.nome_server or self.host}: {self.stato['errore']}")
            if self.stato["collegato"]:
                self.stato["caduto_da"] = adesso()
            self.stato["collegato"] = False
            if adesso() - inizio > 300:
                attesa = 5.0
            self.fermo.wait(attesa)
            attesa = min(attesa * 2, 120.0)

    def _sessione(self) -> None:
        ctx = contesto_tak(*self.file_cert)
        grezza = socket.create_connection((self.host, self.porta), timeout=15)
        tieni_vivo(grezza)
        try:
            s = ctx.wrap_socket(grezza, server_hostname=self.nome_server or self.host)
        except BaseException:
            grezza.close()
            raise
        self.presa = s
        try:
            s.settimeout(30)
            self.stato.update(collegato=True, da=adesso(), errore="")
            registra(f"TAK, {self.oid}: collegato a {self.stato['server']}")
            ultimo_ping = 0.0
            while not self.fermo.is_set():
                pronti, _, _ = select.select([s], [], [], 0.25)
                if pronti or s.pending():
                    # Senza attendere: "leggibile" puo' voler dire solo messaggi del protocollo TLS (i biglietti di
                    # sessione di TLS 1.3), senza dati; una lettura bloccante resterebbe ferma fino al timeout.
                    s.settimeout(0.0)
                    try:
                        while True:
                            dati = s.recv(65536)
                            if not dati:
                                raise ConnectionResetError()
                    except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError, socket.timeout):
                        pass
                    finally:
                        s.settimeout(30)
                for _ in range(200):
                    try:
                        quando, evento = self.coda.get_nowait()
                    except queue.Empty:
                        break
                    if adesso() - quando > EVENTO_VECCHIO_S:      # rimasto in coda mentre il TAK Server non c'era
                        self.stato["scartati"] += 1
                        continue
                    s.sendall(evento)
                    self.stato["inviati"] += 1
                    self.stato["ultimo_invio"] = adesso()
                if adesso() - ultimo_ping > INTERVALLO_PING_TAK:
                    s.sendall(evento_ping(f"aprs2tak-{self.oid}"))
                    ultimo_ping = adesso()
        finally:
            self.presa = None
            with contextlib.suppress(OSError):
                s.close()


class Smistatore:
    """Da ogni pacchetto APRS agli eventi delle organizzazioni che hanno quella stazione in elenco."""

    def __init__(self, invia: Callable[[str, bytes], bool]):
        self.invia = invia
        self.blocco = threading.Lock()
        self.rubrica = Rubrica([])
        self.organizzazioni: Dict[str, dict] = {}
        self.sentite: Dict[str, Dict[str, dict]] = {}
        self.ultimo_invio: Dict[Tuple[str, str], Tuple[float, float, float]] = {}
        self.visti: Dict[str, float] = {}
        self.conti = {"pacchetti": 0, "in_elenco": 0, "posizioni": 0, "inviate": 0, "doppioni": 0}

    def aggiorna(self, organizzazioni: List[dict]) -> None:
        with self.blocco:
            self.rubrica = Rubrica(organizzazioni)
            self.organizzazioni = {o["id"]: o for o in organizzazioni}
            for oid in list(self.sentite):
                if oid not in self.organizzazioni:
                    del self.sentite[oid]

    def riga(self, riga: str, quando: Optional[float] = None) -> None:
        quando = quando or adesso()
        p = leggi_riga(riga)
        if p is None:
            return
        chiave = riga.split(":", 1)[1] if ":" in riga else riga
        chiave = p.sorgente + ">" + chiave
        with self.blocco:
            self.conti["pacchetti"] += 1
            if quando - self.visti.get(chiave, 0) < DOPPIONI_S:
                self.conti["doppioni"] += 1
                return
            self.visti[chiave] = quando
            if len(self.visti) > 5000:
                self.visti = {k: v for k, v in self.visti.items() if quando - v < DOPPIONI_S}
            trovati = self.rubrica.cerca(p.sorgente)
            if not trovati:
                return
            self.conti["in_elenco"] += 1
            for oid, nome in trovati.items():
                o = self.organizzazioni.get(oid)
                if o is not None:
                    self._per_organizzazione(o, p, nome, quando)

    def _per_organizzazione(self, o: dict, p: Pacchetto, nome: str, quando: float) -> None:
        sentite = self.sentite.setdefault(o["id"], {})
        chiave = p.sorgente + ("/" + p.oggetto if p.tipo == "oggetto" else "")
        s = sentite.get(chiave) or {"nominativo": p.sorgente, "oggetto": p.oggetto if p.tipo == "oggetto" else "",
                                    "pacchetti": 0}
        s.update(nome=nome, quando=quando, pacchetti=s["pacchetti"] + 1)
        if p.tipo == "stato":
            s["stato"] = p.stato
            sentite[chiave] = s
            return
        if not p.ha_posizione():
            s.setdefault("lat", None)
            sentite[chiave] = s
            return
        s.update(lat=round(p.lat, 6), lon=round(p.lon, 6), altitudine=p.altitudine, corso=p.corso,
                 velocita_kmh=round(p.velocita * 1.852, 1) if p.velocita is not None else None,
                 commento=p.commento, formato=p.formato, emergenza=p.emergenza, approssimata=p.ambiguita > 0,
                 cancellato=not p.vivo, via=p.via, posizione_quando=quando)
        if p.stato:
            s["stato"] = p.stato
        self.conti["posizioni"] += 1
        zona = o.get("zona")
        s["fuori_zona"] = bool(zona) and distanza_km(zona["lat"], zona["lon"], p.lat, p.lon) > zona["raggio_km"]
        s["inviata"] = False
        sentite[chiave] = s
        if len(sentite) > STAZIONI_TENUTE:
            for vecchia in sorted(sentite, key=lambda k: sentite[k].get("quando", 0))[:len(sentite) - STAZIONI_TENUTE]:
                del sentite[vecchia]
        if s["fuori_zona"] or (p.tipo == "oggetto" and not o.get("oggetti", True)):
            return
        uid = uid_di(p)
        prima = self.ultimo_invio.get((o["id"], uid))
        if prima and quando - prima[0] < INTERVALLO_MINIMO_S and (prima[1], prima[2]) == (s["lat"], s["lon"]) and p.vivo:
            return
        evento = evento_cot(p, nome, o["nome"], o.get("tipo", "simbolo"),
                            int(o.get("durata_min", DURATA_PREDEFINITA_MIN)) * 60, quando)
        if self.invia(o["id"], evento):
            self.ultimo_invio[(o["id"], uid)] = (quando, s["lat"], s["lon"])
            s["inviata"] = True
            self.conti["inviate"] += 1

    def fotografia(self, per_organizzazione: int = 100) -> Dict[str, List[dict]]:
        """Le stazioni sentite di ogni organizzazione, dalla piu' recente: per la pagina e per lo stato."""
        ora = adesso()
        with self.blocco:
            r = {}
            for oid, sentite in self.sentite.items():
                for k in [k for k, v in sentite.items() if ora - v.get("quando", 0) > STAZIONI_DIMENTICATE_DOPO_S]:
                    del sentite[k]
                r[oid] = sorted((dict(v) for v in sentite.values()), key=lambda v: -v.get("quando", 0))[:per_organizzazione]
            return r

    def ricorda(self, sentite: Dict[str, List[dict]]) -> None:
        """Riprende le stazioni sentite prima di un riavvio (dallo stato salvato): la pagina non riparte vuota."""
        with self.blocco:
            for oid, elenco in (sentite or {}).items():
                if RE_ID.match(str(oid)) and isinstance(elenco, list):
                    d = self.sentite.setdefault(oid, {})
                    for s in elenco[:STAZIONI_TENUTE]:
                        if isinstance(s, dict) and nominativo_valido(str(s.get("nominativo", ""))):
                            d.setdefault(s["nominativo"] + ("/" + s["oggetto"] if s.get("oggetto") else ""), s)

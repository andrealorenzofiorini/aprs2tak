
# ---------------------------------------------------------------------------------------------------------------------
# La pagina web
# ---------------------------------------------------------------------------------------------------------------------
# Da solo: https sulla porta 8560 (certificato del server stesso, creato all'installazione), con una password scelta
# all'installazione. Nello stack: http su 127.0.0.1:19560, dietro all'ingresso e al login dello stack, che lasciano
# passare solo gli amministratori e dicono chi e' entrato (X-Authentik-Username).
# Ogni richiesta che cambia qualcosa deve portare l'intestazione X-Aprs2tak e un corpo JSON: un'altra pagina aperta nel
# browser non la puo' fabbricare.

CORPO_MAX = 512 << 10
COOKIE = "aprs2tak_sessione"
SESSIONE_INATTIVA_S = 12 * 3600
SESSIONE_MASSIMA_S = 7 * 86400
SESSIONI_MAX = 20
TENTATIVI_MAX = 5
PAUSA_TENTATIVI_S = 15 * 60
ITERAZIONI = 600000
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
TIPI_FILE = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
             ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".woff2": "font/woff2"}
PAROLE_OVVIE = ("password", "aprs2tak", "12345", "admin", "qwerty")


def impronta_password(password: str) -> str:
    sale = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), sale, ITERAZIONI)
    return f"pbkdf2_sha256${ITERAZIONI}${base64.b64encode(sale).decode()}${base64.b64encode(h).decode()}"


def password_giusta(password: str, impronta: str) -> bool:
    try:
        nome, giri, sale, h = impronta.split("$")
        if nome != "pbkdf2_sha256":
            return False
        prova = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(sale), int(giri))
        return hmac.compare_digest(prova, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


def difetto_password(password: str) -> str:
    if len(password) < 12:
        return "La password deve avere almeno 12 caratteri"
    if len(password) > 128 or not password.isprintable():
        return "La password può avere al massimo 128 caratteri visibili"
    if any(p in password.lower() for p in PAROLE_OVVIE) or len(set(password)) < 5:
        return "Password troppo facile da indovinare: sceglierne un'altra"
    return ""


def file_della_pagina(nome: str) -> Optional[bytes]:
    """I file della pagina: dentro il programma (dopo la costruzione) o, lanciato dal repository, dalla cartella.
    Nello stack l'icona e' quella della console (copiata all'installazione), cosi' segue il marchio dello stack."""
    if nome == "icona.svg":
        icona = P(ASPETTO_DIR + "/icona.svg")
        with contextlib.suppress(OSError):
            if os.path.getsize(icona) <= 256 << 10:
                with open(icona, "rb") as f:
                    return f.read()
    if nome in PAGINA_INCLUSA:
        return PAGINA_INCLUSA[nome].encode("utf-8")
    vicina = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pagina", nome)
    if not PAGINA_INCLUSA and re.match(r"^[a-z]+\.(html|css|js|svg)$", nome) and os.path.isfile(vicina):
        with open(vicina, "rb") as f:
            return f.read()
    return None


def aspetto_css() -> bytes:
    """I colori e i caratteri della console takit, se il programma e' nello stack (copiati all'installazione)."""
    tema = leggi_json(P(ASPETTO_DIR + "/tema.json"), 64 << 10)
    if not isinstance(tema, dict):
        return b"/* aspetto di fabbrica */\n"
    serie = tema.get(tema.get("predefinito")) if tema.get("predefinito") in ("scuro", "chiaro") else tema.get("scuro")
    righe = []
    for f in tema.get("caratteri") or []:
        if isinstance(f, dict) and re.match(r"^[A-Za-z0-9 ]{1,60}$", str(f.get("famiglia", ""))):
            file = os.path.basename(str(f.get("file", "")))
            if re.match(r"^[A-Za-z0-9._-]{1,80}\.woff2$", file) and os.path.isfile(P(f"{ASPETTO_DIR}/caratteri/{file}")):
                peso = str(f.get("peso", "400")) if re.match(r"^\d{3}( \d{3})?$", str(f.get("peso", ""))) else "400"
                righe.append(f'@font-face{{font-family:"{f["famiglia"]}";font-style:normal;font-weight:{peso};'
                             f'font-display:swap;src:url("/caratteri/{file}") format("woff2")}}')
    variabili = []
    if isinstance(serie, dict):
        for k, v in serie.items():
            if re.match(r"^[a-z]{1,12}$", str(k)) and re.match(r"^#[0-9a-fA-F]{6}$", str(v)):
                variabili.append(f"--{k}:{v}")
    for chiave, nome in (("carattere", "--carattere"), ("carattere_fisso", "--mono")):
        if re.match(r'^[A-Za-z0-9 ,"\'-]{1,300}$', str(tema.get(chiave, ""))):
            variabili.append(f"{nome}:{tema[chiave]}")
    if isinstance(tema.get("raggio"), int) and 0 <= tema["raggio"] <= 30:
        variabili.append(f"--raggio:{tema['raggio']}px")
    righe.append(":root{" + ";".join(variabili) + "}")
    if isinstance(tema.get("dimensione"), int) and 12 <= tema["dimensione"] <= 20:
        righe.append(f"body{{font-size:{tema['dimensione']}px}}")
    return ("\n".join(righe) + "\n").encode("utf-8")


class Sessioni:
    def __init__(self) -> None:
        self.blocco = threading.Lock()
        self.attive: Dict[str, dict] = {}
        self.errori: Dict[str, List[float]] = {}

    def nuova(self) -> str:
        gettone = secrets.token_urlsafe(32)
        with self.blocco:
            if len(self.attive) >= SESSIONI_MAX:
                piu_vecchia = min(self.attive, key=lambda k: self.attive[k]["vista"])
                del self.attive[piu_vecchia]
            ora = adesso()
            self.attive[hashlib.sha256(gettone.encode()).hexdigest()] = {"creata": ora, "vista": ora}
        return gettone

    def valida(self, gettone: str) -> bool:
        if not gettone or len(gettone) > 100:
            return False
        chiave = hashlib.sha256(gettone.encode()).hexdigest()
        ora = adesso()
        with self.blocco:
            s = self.attive.get(chiave)
            if not s:
                return False
            if ora - s["vista"] > SESSIONE_INATTIVA_S or ora - s["creata"] > SESSIONE_MASSIMA_S:
                del self.attive[chiave]
                return False
            s["vista"] = ora
            return True

    def chiudi(self, gettone: str) -> None:
        with self.blocco:
            self.attive.pop(hashlib.sha256((gettone or "").encode()).hexdigest(), None)

    def chiudi_tutte(self) -> None:
        with self.blocco:
            self.attive.clear()

    def in_pausa(self, indirizzo: str) -> int:
        """Secondi di attesa prima di poter riprovare la password da questo indirizzo (0: si puo')."""
        ora = adesso()
        with self.blocco:
            recenti = [t for t in self.errori.get(indirizzo, []) if ora - t < PAUSA_TENTATIVI_S]
            self.errori[indirizzo] = recenti
            if len(recenti) >= TENTATIVI_MAX:
                return int(PAUSA_TENTATIVI_S - (ora - recenti[0])) + 1
            return 0

    def sbagliata(self, indirizzo: str) -> None:
        with self.blocco:
            self.errori.setdefault(indirizzo, []).append(adesso())
            if len(self.errori) > 1000:
                self.errori = dict(list(self.errori.items())[-500:])


class ServerPagina(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, indirizzo: Tuple[str, int], contesto_tls: Optional[ssl.SSLContext], servizio: "Servizio"):
        self.address_family = socket.AF_INET6 if ":" in indirizzo[0] else socket.AF_INET
        self.contesto_tls, self.servizio, self.sessioni = contesto_tls, servizio, Sessioni()
        super().__init__(indirizzo, Pagina)

    def finish_request(self, request: socket.socket, client_address: Any) -> None:
        cifrata = None
        try:
            request.settimeout(20)
            if self.contesto_tls is not None:
                try:
                    cifrata = self.contesto_tls.wrap_socket(request, server_side=True)
                except (ssl.SSLError, OSError):
                    return
                cifrata.settimeout(60)
                self.RequestHandlerClass(cifrata, client_address, self)
            else:
                request.settimeout(60)
                self.RequestHandlerClass(request, client_address, self)
        except (OSError, ssl.SSLError):
            pass
        finally:
            if cifrata is not None:
                with contextlib.suppress(OSError):
                    cifrata.close()


class Pagina(http.server.BaseHTTPRequestHandler):
    server_version = "aprs2tak"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    server: ServerPagina

    def log_message(self, formato: str, *argomenti: Any) -> None:     # niente registro per ogni richiesta
        pass

    # ---- risposte
    def _invia(self, codice: int, corpo: bytes, tipo: str, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store" if not tipo.startswith(("font/", "image/")) else "max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if self.server.contesto_tls is not None:
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _json(self, codice: int, dati: Any, extra: Optional[Dict[str, str]] = None) -> None:
        self._invia(codice, json.dumps(dati, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", extra)

    # ---- chi e'
    def _gettone(self) -> str:
        for pezzo in (self.headers.get("Cookie") or "").split(";"):
            nome, _, valore = pezzo.strip().partition("=")
            if nome == COOKIE:
                return valore
        return ""

    def _utente(self) -> Optional[str]:
        if self.server.servizio.nello_stack:
            # dietro all'ingresso dello stack: solo da questo server, con il nome messo dal login
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                return None
            nome = (self.headers.get("X-Authentik-Username") or "").strip()
            return nome if RE_UTENTE_PAGINA.match(nome) else None
        return "amministratore" if self.server.sessioni.valida(self._gettone()) else None

    # ---- GET
    def do_GET(self) -> None:  # noqa: N802
        percorso = urllib.parse.urlsplit(self.path).path
        try:
            if percorso == "/api/salute":
                return self._json(200, {"ok": True, "versione": VERSIONE})
            if percorso == "/api/stato":
                utente = self._utente()
                if utente is None:
                    return self._json(401, {"errore": "Accesso richiesto", "accesso": not self.server.servizio.nello_stack})
                return self._json(200, self.server.servizio.stato_per_la_pagina(utente))
            if percorso == "/aspetto.css":
                return self._invia(200, aspetto_css() if self.server.servizio.nello_stack else b"", TIPI_FILE[".css"])
            if percorso.startswith("/caratteri/"):
                nome = percorso[len("/caratteri/"):]
                file = P(f"{ASPETTO_DIR}/caratteri/{nome}")
                if re.match(r"^[A-Za-z0-9._-]{1,80}\.woff2$", nome) and os.path.isfile(file):
                    with open(file, "rb") as f:
                        return self._invia(200, f.read(4 << 20), TIPI_FILE[".woff2"])
                return self._json(404, {"errore": "File non trovato"})
            nome = "pagina.html" if percorso in ("/", "/index.html") else percorso.lstrip("/")
            contenuto = file_della_pagina(nome) if re.match(r"^[a-z]+\.(html|css|js|svg)$", nome) else None
            if contenuto is None:
                return self._json(404, {"errore": "Pagina non trovata"})
            return self._invia(200, contenuto, TIPI_FILE[os.path.splitext(nome)[1]])
        except Exception as e:  # noqa: BLE001
            registra(f"pagina: errore imprevisto su GET {percorso}: {type(e).__name__}: {e}")
            with contextlib.suppress(Exception):
                self._json(500, {"errore": "Errore imprevisto: verificare il registro del servizio"})

    do_HEAD = do_GET

    # ---- POST
    def do_POST(self) -> None:  # noqa: N802
        percorso = urllib.parse.urlsplit(self.path).path
        try:
            self._post(percorso)
        except Errore as e:
            self._json(400, {"errore": str(e)})
        except Exception as e:  # noqa: BLE001
            registra(f"pagina: errore imprevisto su POST {percorso}: {type(e).__name__}: {e}")
            with contextlib.suppress(Exception):
                self._json(500, {"errore": "Errore imprevisto: verificare il registro del servizio"})

    def _corpo(self) -> dict:
        if self.headers.get("X-Aprs2tak") != "1" or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise Errore("Richiesta non valida")
        origine = self.headers.get("Origin")
        if origine and urllib.parse.urlsplit(origine).netloc != (self.headers.get("Host") or ""):
            raise Errore("Richiesta da un'altra pagina: rifiutata")
        try:
            lunghezza = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            lunghezza = -1
        if not 0 <= lunghezza <= CORPO_MAX:
            raise Errore("Richiesta troppo grande")
        try:
            dati = json.loads(self.rfile.read(lunghezza).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            raise Errore("Richiesta non valida")
        if not isinstance(dati, dict):
            raise Errore("Richiesta non valida")
        return dati

    def _post(self, percorso: str) -> None:
        servizio = self.server.servizio
        dati = self._corpo()
        if percorso == "/api/accesso" and not servizio.nello_stack:
            return self._accesso(dati)
        if percorso == "/api/esci":
            self.server.sessioni.chiudi(self._gettone())
            return self._json(200, {"ok": True}, {"Set-Cookie": self._cookie("", 0)})
        utente = self._utente()
        if utente is None:
            return self._json(401, {"errore": "Accesso richiesto", "accesso": not servizio.nello_stack})
        azioni: Dict[str, Callable[[dict, str], Any]] = {
            "/api/organizzazione": servizio.salva_organizzazione,
            "/api/organizzazione/rimuovi": servizio.togli_organizzazione,
            "/api/aprsis": servizio.salva_aprsis,
            "/api/aggiorna": servizio.chiedi_aggiornamento,
            "/api/canali": servizio.chiedi_canali,
            "/api/certificati": servizio.chiedi_certificati,
        }
        if not servizio.nello_stack:
            if percorso == "/api/password":
                return self._password(dati)
            azioni.update({"/api/certificato": servizio.carica_certificato, "/api/tak": servizio.salva_tak,
                           "/api/posta": servizio.salva_posta, "/api/posta/prova": servizio.prova_posta})
        if percorso not in azioni:
            return self._json(404, {"errore": "Operazione non trovata"})
        risposta = azioni[percorso](dati, utente)
        self._json(200, risposta if isinstance(risposta, dict) else {"ok": True})

    def _cookie(self, valore: str, durata: int) -> str:
        sicuro = "; Secure" if self.server.contesto_tls is not None else ""
        return f"{COOKIE}={valore}; Path=/; HttpOnly; SameSite=Strict; Max-Age={durata}{sicuro}"

    def _accesso(self, dati: dict) -> None:
        indirizzo = self.client_address[0]
        attesa = self.server.sessioni.in_pausa(indirizzo)
        if attesa:
            return self._json(429, {"errore": f"Troppi tentativi sbagliati: riprovare tra {durata_leggibile(attesa)}"})
        impronta = self.server.servizio.impostazioni.get("accesso", {}).get("impronta", "")
        password = str(dati.get("password") or "")
        if not impronta or not password_giusta(password, impronta):
            self.server.sessioni.sbagliata(indirizzo)
            time.sleep(0.5)
            if not impronta:
                return self._json(403, {"errore": "Password della pagina non impostata: sul server eseguire "
                                                  "\"sudo python3 /opt/aprs2tak/aprs2tak.py password\""})
            return self._json(403, {"errore": "Password non corretta"})
        gettone = self.server.sessioni.nuova()
        self._json(200, {"ok": True}, {"Set-Cookie": self._cookie(gettone, SESSIONE_MASSIMA_S)})

    def _password(self, dati: dict) -> None:
        servizio = self.server.servizio
        attuale = str(dati.get("attuale") or "")
        if not password_giusta(attuale, servizio.impostazioni.get("accesso", {}).get("impronta", "")):
            raise Errore("Password attuale non corretta")
        nuova = str(dati.get("nuova") or "")
        difetto = difetto_password(nuova)
        if difetto:
            raise Errore(difetto)
        servizio.cambia_password(nuova)
        self.server.sessioni.chiudi_tutte()
        gettone = self.server.sessioni.nuova()
        self._json(200, {"ok": True, "messaggio": "Password cambiata: le altre sessioni sono state chiuse"},
                   {"Set-Cookie": self._cookie(gettone, SESSIONE_MASSIMA_S)})

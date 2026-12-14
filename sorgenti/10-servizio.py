
# ---------------------------------------------------------------------------------------------------------------------
# Il servizio: collegamenti, pagina, stato
# ---------------------------------------------------------------------------------------------------------------------

INTERVALLO_STATO_S = 5
CERTIFICATO_IN_PREPARAZIONE_S = 30 * 60      # nello stack: dopo, un certificato che non arriva e' un problema
AVVISO_DOPO_S = 120
ERRORE_DOPO_S = 15 * 60
SCADENZA_VICINA_S = 30 * 86400


class Servizio:
    def __init__(self) -> None:
        self.piattaforma = leggi_piattaforma()
        self.nello_stack = nello_stack(self.piattaforma)
        self.blocco = threading.RLock()
        self.impostazioni = carica_impostazioni()
        self.firma_file = self._firma_file()
        self.smistatore = Smistatore(self._invia)
        self.aprsis: List[ClienteAprsIs] = []
        self.firma_aprsis: Optional[tuple] = None
        self.tak: Dict[str, ClienteTak] = {}
        self.firme_tak: Dict[str, tuple] = {}
        self.avvisi = Avvisi()
        self.novita: Dict[str, Any] = {"ultima": "", "note": "", "errore": "", "controllata": 0.0}
        self.fermo = threading.Event()
        self.partito = adesso()
        self.pagina: Optional[ServerPagina] = None
        prima = leggi_json(P(STATO), 16 << 20)
        if isinstance(prima, dict):
            self.smistatore.ricorda(prima.get("sentite") or {})
            if isinstance(prima.get("novita"), dict):
                self.novita.update({k: prima["novita"].get(k, v) for k, v in self.novita.items()})

    # ---- impostazioni e collegamenti
    def _firma_file(self) -> tuple:
        firma = []
        for percorso in [P(IMPOSTAZIONI)] + sorted(glob.glob(P(CERTIFICATI_DIR) + "/*/*.pem")):
            with contextlib.suppress(OSError):
                st = os.stat(percorso)
                firma.append((percorso, st.st_mtime_ns, st.st_size))
        return tuple(firma)

    def ricarica(self) -> None:
        with self.blocco:
            prima = (self.impostazioni.get("accesso") or {}).get("impronta")
            self.impostazioni = carica_impostazioni()
            self.firma_file = self._firma_file()
            if self.pagina is not None and (self.impostazioni.get("accesso") or {}).get("impronta") != prima:
                self.pagina.sessioni.chiudi_tutte()          # password cambiata (anche dal terminale)
            self.riallinea()

    def destinazione_tak(self) -> Tuple[str, int, str]:
        """(indirizzo, porta, nome del server) del TAK Server."""
        if self.nello_stack:
            t = self.piattaforma.get("tak") or {}
            return str(t.get("indirizzo") or "127.0.0.1"), int(t.get("porta") or PORTA_TAK), str(t.get("nome") or "")
        t = self.impostazioni.get("tak") or {}
        server = str(t.get("server") or "")
        return server, int(t.get("porta") or PORTA_TAK), server

    def organizzazioni_attive(self) -> List[dict]:
        return [o for o in self.impostazioni["organizzazioni"] if o.get("attiva", True)]

    def riallinea(self) -> None:
        with self.blocco:
            attive = self.organizzazioni_attive()
            self.smistatore.aggiorna(attive)
            a = self.impostazioni["aprsis"]
            filtri, _ = filtri_aprsis(attive)
            firma = (a.get("server"), a.get("porta"), a.get("nominativo"), tuple(filtri))
            if firma != self.firma_aprsis:
                for c in self.aprsis:
                    c.ferma()
                self.aprsis = []
                if filtri:
                    for i, filtro in enumerate(filtri):
                        c = ClienteAprsIs(i, str(a["server"]), int(a["porta"]), str(a["nominativo"]), filtro,
                                          self.smistatore.riga)
                        c.start()
                        self.aprsis.append(c)
                self.firma_aprsis = firma
            host, porta, nome = self.destinazione_tak()
            volute = {}
            for o in attive:
                file = file_del_certificato(o["id"])
                if file and host:
                    tempi = tuple(os.stat(f).st_mtime_ns for f in file)
                    # anche il canale: il TAK Server assegna i canali al collegamento, che va rifatto se cambiano
                    canale = str((o.get("certificato") or {}).get("canale") or "")
                    volute[o["id"]] = ((host, porta, nome, tempi, canale), file)
            for oid in list(self.tak):
                if oid not in volute or volute[oid][0] != self.firme_tak.get(oid):
                    self.tak.pop(oid).ferma()
                    self.firme_tak.pop(oid, None)
            for oid, (firma_tak, file) in volute.items():
                if oid not in self.tak:
                    c = ClienteTak(oid, host, porta, nome, file)
                    c.start()
                    self.tak[oid], self.firme_tak[oid] = c, firma_tak

    def _invia(self, oid: str, evento: bytes) -> bool:
        c = self.tak.get(oid)
        if c is None:
            return False
        c.invia(evento)
        return True

    # ---- come va
    def problemi(self) -> List[dict]:
        ora = adesso()
        r: List[dict] = []
        attive = self.organizzazioni_attive()
        if not attive:
            return r

        def aggiungi(chiave: str, tipo: str, testo: str) -> None:
            r.append({"chiave": chiave, "tipo": tipo, "testo": testo})

        for i, c in enumerate(list(self.aprsis)):
            if not c.stato["collegato"]:
                durata = ora - max(c.stato["caduto_da"], self.partito)
                if durata > AVVISO_DOPO_S:
                    aggiungi(f"aprsis-{i}", "errore" if durata > ERRORE_DOPO_S else "avviso",
                             f"APRS-IS ({c.server}) non collegato da {durata_leggibile(durata)}"
                             + (f": {c.stato['errore']}" if c.stato["errore"] else ""))
        _, fuori = filtri_aprsis(attive)
        if fuori:
            aggiungi("filtro", "errore", f"{len(fuori)} nominativi non entrano nel filtro di APRS-IS: raggrupparli con "
                                        "l'asterisco o indicare una zona per le organizzazioni che non l'hanno")
        host, _, nome_tak = self.destinazione_tak()
        nome_tak = nome_tak or host
        if not host:
            aggiungi("tak", "errore", "Indirizzo del TAK Server non impostato (Impostazioni, TAK Server)")
        for o in attive:
            nome, meta = o["nome"], o.get("certificato") or {}
            if not file_del_certificato(o["id"]):
                if self.nello_stack:
                    da = ora - max(float(o.get("modificata") or o.get("creata") or 0), self.partito)
                    aggiungi(f"cert-{o['id']}", "errore" if da > CERTIFICATO_IN_PREPARAZIONE_S else "avviso",
                             f"{nome}: certificato non ancora creato dalla console" if da > CERTIFICATO_IN_PREPARAZIONE_S
                             else f"{nome}: certificato in preparazione nella console")
                else:
                    aggiungi(f"cert-{o['id']}", "avviso", f"{nome}: certificato da caricare")
                continue
            scade = float(meta.get("scade") or 0)
            if scade and scade < ora:
                aggiungi(f"scade-{o['id']}", "errore", f"{nome}: certificato scaduto il {ora_leggibile(scade)}")
            elif scade and scade - ora < SCADENZA_VICINA_S:
                aggiungi(f"scade-{o['id']}", "avviso", f"{nome}: il certificato scade il {ora_leggibile(scade)}")
            if self.nello_stack and meta.get("canale") and meta["canale"] != o["canale"]:
                aggiungi(f"canale-{o['id']}", "avviso",
                         f"{nome}: certificato ancora registrato nel canale \"{meta['canale']}\", aggiornamento in corso")
            c = self.tak.get(o["id"])
            if c is not None and not c.stato["collegato"]:
                durata = ora - max(c.stato["caduto_da"], self.partito)
                if durata > AVVISO_DOPO_S:
                    aggiungi(f"tak-{o['id']}", "errore" if durata > ERRORE_DOPO_S else "avviso",
                             f"{nome}: TAK Server ({nome_tak}) non collegato da {durata_leggibile(durata)}"
                             + (f": {c.stato['errore']}" if c.stato["errore"] else ""))
        return r

    def generale(self, problemi: List[dict]) -> dict:
        if any(p["tipo"] == "errore" for p in problemi):
            return {"tipo": "errore", "testo": "Da verificare"}
        if any(p["tipo"] == "avviso" for p in problemi):
            return {"tipo": "avviso", "testo": "Funziona, con avvisi"}
        if not self.organizzazioni_attive():
            return {"tipo": "nessuno", "testo": "Nessuna organizzazione attiva"}
        return {"tipo": "ok", "testo": "Funziona"}

    def _organizzazione_per_lo_stato(self, o: dict, sentite: List[dict]) -> dict:
        meta = {k: v for k, v in (o.get("certificato") or {}).items() if k in
                ("nome", "scade", "impronta", "programma", "canale", "caricato", "server")}
        c = self.tak.get(o["id"])
        ora = adesso()
        return {"id": o["id"], "nome": o["nome"], "canale": o["canale"], "attiva": o.get("attiva", True),
                "oggetti": o.get("oggetti", True), "tipo": o.get("tipo", "simbolo"),
                "durata_min": o.get("durata_min", DURATA_PREDEFINITA_MIN), "zona": o.get("zona"),
                "nominativi": scrivi_elenco(o.get("stazioni") or []), "stazioni_in_elenco": len(o.get("stazioni") or []),
                "certificato": meta, "certificato_presente": file_del_certificato(o["id"]) is not None,
                "collegamento": dict(c.stato) if c else None,
                "sentite": sentite, "sentite_ultima_ora": len([s for s in sentite if ora - s.get("quando", 0) < 3600])}

    def scrivi_stato(self) -> None:
        fotografia = self.smistatore.fotografia()
        problemi = self.problemi()
        d = {"versione": VERSIONE, "modo": self.piattaforma.get("modo"), "quando": adesso(), "partito": self.partito,
             "generale": self.generale(problemi), "problemi": problemi,
             "aprsis": [dict(c.stato) for c in self.aprsis],
             "organizzazioni": [self._organizzazione_per_lo_stato(o, fotografia.get(o["id"], [])[:20])
                                for o in self.impostazioni["organizzazioni"]],
             "conti": dict(self.smistatore.conti), "sentite": fotografia,
             "novita": {k: v for k, v in self.novita.items()}}
        with contextlib.suppress(OSError):
            scrivi_json(P(STATO), d, 0o640)

    def stato_per_la_pagina(self, utente: str) -> dict:
        with self.blocco:
            fotografia = self.smistatore.fotografia()
            problemi = self.problemi()
            host, porta, nome = self.destinazione_tak()
            posta = self.impostazioni.get("posta") or {}
            d = {"versione": VERSIONE, "modo": self.piattaforma.get("modo"), "utente": utente, "sorgente": SORGENTE,
                 "generale": self.generale(problemi), "problemi": problemi, "partito": self.partito, "ora": adesso(),
                 "aprsis": {**{k: self.impostazioni["aprsis"].get(k) for k in ("server", "porta", "nominativo")},
                            "collegamenti": [dict(c.stato) for c in self.aprsis],
                            "nominativi": len(modelli_per_aprsis(self.organizzazioni_attive()))},
                 "tak": {"server": nome or host, "porta": porta, "modificabile": not self.nello_stack},
                 "organizzazioni": [self._organizzazione_per_lo_stato(o, fotografia.get(o["id"], []))
                                    for o in self.impostazioni["organizzazioni"]],
                 "tipi_mappa": TIPI_MAPPA, "conti": dict(self.smistatore.conti),
                 "novita": {k: self.novita[k] for k in ("ultima", "note", "errore")},
                 "lavori": esiti_recenti()}
            if self.nello_stack:
                canali = leggi_json(P(CANALI), 1 << 20)
                d["canali"] = canali.get("canali", []) if isinstance(canali, dict) and isinstance(canali.get("canali"), list) else []
                d["canali_quando"] = canali.get("quando", 0) if isinstance(canali, dict) else 0
                d["dominio"] = self.piattaforma.get("dominio", "")
            else:
                d["posta"] = {"impostata": bool(posta.get("server")), "errore": self.avvisi.ultimo_errore,
                              **{k: posta.get(k, "") for k in ("server", "porta", "sicurezza", "utente", "mittente")},
                              "destinatari": ", ".join(posta.get("destinatari") or [])}
            return d

    # ---- operazioni dalla pagina
    def salva_organizzazione(self, dati: dict, utente: str) -> dict:
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                oid = str(dati.get("id") or "")
                if oid:
                    prima = dict(trova_organizzazione(d, oid))
                    o = cambia_organizzazione(d, oid, dati)
                    nuova = False
                else:
                    prima, o, nuova = {}, aggiungi_organizzazione(d, dati), True
                o["modificata"] = int(adesso())
            self.ricarica()
        registra(f"pagina: {utente} ha {'aggiunto' if nuova else 'modificato'} l'organizzazione {o['id']}")
        messaggio = f"Organizzazione \"{o['nome']}\" " + ("aggiunta" if nuova else "salvata")
        if self.nello_stack and (nuova or prima.get("canale") != o["canale"] or not file_del_certificato(o["id"])):
            metti_in_coda({"azione": "certificati", "da": utente})
            messaggio += ": la console sta preparando il certificato per il canale \"" + o["canale"] + "\""
        elif not self.nello_stack and not file_del_certificato(o["id"]):
            messaggio += ": ora caricare il suo certificato"
        return {"ok": True, "id": o["id"], "messaggio": messaggio}

    def togli_organizzazione(self, dati: dict, utente: str) -> dict:
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                o = rimuovi_organizzazione(d, str(dati.get("id") or ""))
            rimuovi_certificato(o["id"])
            self.ricarica()
        registra(f"pagina: {utente} ha rimosso l'organizzazione {o['id']}")
        if self.nello_stack:
            metti_in_coda({"azione": "certificati", "da": utente})
            return {"ok": True, "messaggio": f"Organizzazione \"{o['nome']}\" rimossa: la console rimuove il suo "
                                             "accesso al TAK Server"}
        return {"ok": True, "messaggio": f"Organizzazione \"{o['nome']}\" rimossa"}

    def salva_aprsis(self, dati: dict, utente: str) -> dict:
        nuovo = aprsis_scritto(dati)
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                d["aprsis"] = nuovo
            self.ricarica()
        return {"ok": True, "messaggio": "Impostazioni di APRS-IS salvate"}

    def salva_tak(self, dati: dict, utente: str) -> dict:
        nuovo = tak_scritto(dati)
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                d["tak"] = nuovo
            self.ricarica()
        return {"ok": True, "messaggio": "Indirizzo del TAK Server salvato"}

    def carica_certificato(self, dati: dict, utente: str) -> dict:
        try:
            contenuto = base64.b64decode(str(dati.get("file") or ""), validate=True)
        except (ValueError, TypeError):
            raise Errore("File non valido: riprovare")
        if not contenuto:
            raise Errore("Scegliere il file del certificato")
        pacchetto = leggi_pacchetto(str(dati.get("nome_file") or ""), contenuto, str(dati.get("password") or ""))
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                o = trova_organizzazione(d, str(dati.get("id") or ""))
                salva_certificato(o["id"], pacchetto)
                o["certificato"] = metadati_certificato(pacchetto)
                if not d["tak"].get("server") and pacchetto.get("server"):
                    d["tak"] = {"server": pacchetto["server"], "porta": pacchetto.get("porta", PORTA_TAK)}
            self.ricarica()
        registra(f"pagina: {utente} ha caricato il certificato di {o['id']} ({pacchetto['nome']})")
        return {"ok": True, "messaggio": f"Certificato \"{pacchetto['nome']}\" caricato, valido fino al "
                                         f"{ora_leggibile(pacchetto['scade'])}"}

    def salva_posta(self, dati: dict, utente: str) -> dict:
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                d["posta"] = posta_scritta(dati, d.get("posta") or {})
            self.ricarica()
        return {"ok": True, "messaggio": "Posta salvata" if self.impostazioni["posta"] else "Posta rimossa"}

    def prova_posta(self, dati: dict, utente: str) -> dict:
        invia_email(self.impostazioni.get("posta") or {}, f"aprs2tak {socket.gethostname()}: email di prova",
                    "Email di prova di aprs2tak: gli avvisi arrivano a questo indirizzo.\n")
        return {"ok": True, "messaggio": "Email di prova inviata: verificare la casella"}

    def cambia_password(self, nuova: str) -> None:
        with self.blocco:
            with impostazioni_da_cambiare() as d:
                d.setdefault("accesso", {})["impronta"] = impronta_password(nuova)
            self.ricarica()

    def chiedi_aggiornamento(self, dati: dict, utente: str) -> dict:
        versione = str(self.novita.get("ultima") or "")
        if not (versione and piu_nuova(versione, VERSIONE)):
            raise Errore("Nessuna versione nuova da installare")
        lavoro = metti_in_coda({"azione": "aggiorna", "versione": versione, "da": utente})
        if self.nello_stack:
            return {"ok": True, "lavoro": lavoro, "messaggio": f"Aggiornamento alla {versione} richiesto alla console: "
                                                                "la pagina si riavvia tra qualche minuto"}
        return {"ok": True, "lavoro": lavoro, "messaggio": f"Aggiornamento alla {versione} in corso: la pagina si "
                                                            "riavvia tra un minuto"}

    def chiedi_canali(self, dati: dict, utente: str) -> dict:
        if self.nello_stack:
            metti_in_coda({"azione": "canali", "da": utente})
        return {"ok": True}

    def chiedi_certificati(self, dati: dict, utente: str) -> dict:
        if not self.nello_stack:
            raise Errore("Operazione disponibile solo nello stack takit")
        lavoro = metti_in_coda({"azione": "certificati", "da": utente})
        return {"ok": True, "lavoro": lavoro, "messaggio": "Richiesta inviata alla console"}

    # ---- il ciclo
    def _controlla_novita(self) -> None:
        versione, note, errore = ultima_versione()
        self.novita.update(ultima=versione or self.novita.get("ultima", ""), note=note or self.novita.get("note", ""),
                           errore=errore, controllata=adesso())

    def avvia_pagina(self) -> None:
        if self.nello_stack:
            indirizzo, porta, contesto = "127.0.0.1", int(self.piattaforma.get("porta") or PORTA_PAGINA_STACK), None
        else:
            indirizzo = str(self.piattaforma.get("indirizzo") or "0.0.0.0")
            porta = int(self.piattaforma.get("porta") or PORTA_PAGINA_SOLO)
            contesto = None
            crt, key = P(PAGINA_TLS_DIR + "/pagina.crt"), P(PAGINA_TLS_DIR + "/pagina.key")
            if self.piattaforma.get("https", True) and os.path.isfile(crt) and os.path.isfile(key):
                contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                contesto.minimum_version = ssl.TLSVersion.TLSv1_2
                contesto.load_cert_chain(crt, key)
            elif indirizzo not in ("127.0.0.1", "::1"):
                registra("pagina: certificato della pagina mancante, la pagina risponde solo su 127.0.0.1")
                indirizzo = "127.0.0.1"
        self.pagina = ServerPagina((indirizzo, porta), contesto, self)
        threading.Thread(target=self.pagina.serve_forever, name="pagina", daemon=True).start()
        registra(f"pagina: {'https' if contesto else 'http'}://{indirizzo}:{porta}/")

    def esegui(self) -> int:
        signal.signal(signal.SIGTERM, lambda *_: self.fermo.set())
        signal.signal(signal.SIGINT, lambda *_: self.fermo.set())
        registra(f"aprs2tak {VERSIONE} avviato ({'nello stack takit' if self.nello_stack else 'da solo'})")
        self.avvia_pagina()
        self.riallinea()
        ultimo_stato = ultimo_avviso = 0.0
        while not self.fermo.wait(1.0):
            ora = adesso()
            if self._firma_file() != self.firma_file:
                self.ricarica()
            if ora - ultimo_stato >= INTERVALLO_STATO_S:
                self.scrivi_stato()
                ultimo_stato = ora
            if not self.nello_stack and ora - ultimo_avviso >= 60:
                ultimo_avviso = ora
                self.avvisi.controlla(self.problemi(), self.impostazioni.get("posta") or {}, socket.gethostname())
            if ora - self.novita["controllata"] > INTERVALLO_NOVITA_S and ora - self.partito > 120:
                self.novita["controllata"] = ora
                threading.Thread(target=self._controlla_novita, name="novita", daemon=True).start()
        registra("aprs2tak: arresto")
        for c in list(self.aprsis) + list(self.tak.values()):
            c.ferma()
        if self.pagina is not None:
            self.pagina.shutdown()
        self.scrivi_stato()
        return 0

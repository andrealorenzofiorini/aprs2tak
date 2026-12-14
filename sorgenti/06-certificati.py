
# ---------------------------------------------------------------------------------------------------------------------
# Certificati delle organizzazioni
# ---------------------------------------------------------------------------------------------------------------------
# Ogni organizzazione parla con il TAK Server con un certificato suo: il TAK Server mette nei canali di quel certificato
# tutto quello che arriva da quel collegamento. Si accettano:
#   - il pacchetto .zip che crea lo stack takit (certificato, chiave senza password, autorita' in PEM);
#   - il pacchetto dati di un TAK Server (.zip con il .p12 del certificato e quello dell'autorita', "truststore");
#   - un .p12 / .pfx con dentro anche l'autorita';
#   - un .pem con certificato, chiave e autorita'.
# Per leggere i .p12 serve il comando openssl. L'autorita' serve sempre: senza, il programma non saprebbe se sta
# parlando con il TAK Server giusto.

FILE_NEL_PACCHETTO_MAX = 40
FILE_MAX = 1 << 20
RE_PEM = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----\r?\n.*?-----END \1-----", re.S)
TIPI_CHIAVE = ("PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "ENCRYPTED PRIVATE KEY")


def blocchi_pem(testo: str) -> List[Tuple[str, str]]:
    return [(m.group(1), m.group(0).strip() + "\n") for m in RE_PEM.finditer(testo)]


def openssl(argomenti: List[str], password: str = "", ingresso: bytes = b"") -> Tuple[int, bytes, str]:
    if not shutil.which("openssl"):
        raise Errore("Per leggere questo file serve il comando openssl, che sul server manca (su Debian e Ubuntu: "
                     "sudo apt install openssl). In alternativa caricare il pacchetto con i file .pem")
    ambiente = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C", "APRS2TAK_PASSWORD": password}
    r = subprocess.run(["openssl"] + argomenti, input=ingresso, capture_output=True, env=ambiente, timeout=30)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")


def dal_p12(dati: bytes, password: str) -> List[Tuple[str, str]]:
    """I blocchi PEM dentro un .p12 (chiave in chiaro e certificati). Errore se la password non apre il file."""
    with tempfile.TemporaryDirectory(prefix="aprs2tak-") as cartella:
        file = os.path.join(cartella, "pacchetto.p12")
        with open(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(dati)
        ultimo = ""
        for extra in ([], ["-legacy"]):
            codice, uscita, errore = openssl(["pkcs12", "-in", file, "-nodes", "-passin", "env:APRS2TAK_PASSWORD"] + extra,
                                             password)
            if codice == 0:
                return blocchi_pem(uscita.decode("utf-8", "replace"))
            ultimo = errore
        if "mac verify" in ultimo.lower() or "invalid password" in ultimo.lower():
            raise Errore("La password non apre il file .p12: verificarla e riprovare")
        raise Errore("Il file .p12 non si legge: forse è danneggiato o non è un certificato")


def chiave_in_chiaro(blocco: str, password: str) -> str:
    if "ENCRYPTED" not in blocco and "Proc-Type: 4,ENCRYPTED" not in blocco:
        return blocco
    codice, uscita, _ = openssl(["pkey", "-passin", "env:APRS2TAK_PASSWORD"], password, blocco.encode())
    if codice != 0:
        raise Errore("La password non apre la chiave del certificato: verificarla e riprovare")
    return blocchi_pem(uscita.decode("utf-8", "replace"))[0][1]


def dati_del_certificato(pem: str) -> dict:
    """Nome, scadenza e impronta (SHA-256 della forma DER) di un certificato PEM."""
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
        f.write(pem)
        nome_file = f.name
    try:
        decodificato = ssl._ssl._test_decode_cert(nome_file)       # noqa: SLF001 (lettura senza librerie esterne)
    except (ssl.SSLError, OSError, ValueError):
        raise Errore("Un certificato del file non si legge")
    finally:
        os.unlink(nome_file)
    soggetto = dict(x[0] for x in decodificato.get("subject", ()) if x)
    try:
        scade = ssl.cert_time_to_seconds(decodificato["notAfter"])
    except (KeyError, ValueError):
        scade = 0
    return {"nome": soggetto.get("commonName", ""), "scade": int(scade),
            "impronta": hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()}


def chiave_del_certificato(certificato: str, chiave: str) -> bool:
    """La chiave e' proprio quella del certificato? Lo dice il modulo ssl provando a caricarli insieme."""
    with tempfile.TemporaryDirectory(prefix="aprs2tak-") as cartella:
        c, k = os.path.join(cartella, "c.pem"), os.path.join(cartella, "k.pem")
        for percorso, testo in ((c, certificato), (k, chiave)):
            with open(os.open(percorso, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(testo)
        try:
            ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_cert_chain(c, k)
            return True
        except (ssl.SSLError, OSError, ValueError):
            return False


def leggi_pacchetto(nome_file: str, dati: bytes, password: str = "") -> dict:
    """Certificato, chiave e autorita' da un file caricato. Restituisce {"certificato", "chiave", "autorita",
    "server", "porta", "nome", "scade", "impronta"}; Errore se manca qualcosa."""
    if len(dati) > 4 * FILE_MAX:
        raise Errore("Il file è troppo grande per essere un certificato")
    nome_file = os.path.basename(nome_file or "").lower()
    contenuti: List[Tuple[str, bytes]] = []
    server, porta = "", PORTA_TAK
    if dati[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(dati)) as z:
                for voce in z.infolist()[:200]:
                    b = os.path.basename(voce.filename)
                    if voce.is_dir() or not b or b.startswith("._") or voce.file_size > FILE_MAX:
                        continue
                    if len(contenuti) >= FILE_NEL_PACCHETTO_MAX:
                        break
                    contenuti.append((b.lower(), z.read(voce)))
        except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
            raise Errore("Il file .zip non si apre")
    else:
        contenuti.append((nome_file or "certificato", dati))
    chiavi: List[str] = []
    certificati: List[str] = []
    for nome, contenuto in contenuti:
        if nome == "readme.txt" or nome.endswith(".pref"):
            testo = contenuto.decode("utf-8", "replace")
            m = re.search(r"^Server:\s*(\S+)", testo, re.M)
            if m and RE_HOST.match(m.group(1)):
                server = m.group(1).lower()
            m = re.search(r"^Port:\s*(\d{1,5})", testo, re.M)
            if m and 0 < int(m.group(1)) < 65536:
                porta = int(m.group(1))
            m = re.search(r'key="connectString0"[^>]*>([^<:]+):(\d{1,5}):ssl<', testo)
            if m and RE_HOST.match(m.group(1)) and not server:
                server, porta = m.group(1).lower(), int(m.group(2))
            continue
        if nome.endswith((".p12", ".pfx")) or (contenuto[:1] == b"\x30" and not nome.endswith((".pem", ".crt", ".cer", ".key"))):
            try:
                blocchi = dal_p12(contenuto, password)
            except Errore:
                if nome.startswith("truststore"):
                    blocchi = dal_p12(contenuto, password or "atakatak")
                else:
                    raise
        elif contenuto[:1] == b"\x30" and nome.endswith((".crt", ".cer")):
            blocchi = [("CERTIFICATE", ssl.DER_cert_to_PEM_cert(contenuto))]
        else:
            blocchi = blocchi_pem(contenuto.decode("utf-8", "replace"))
        for tipo, blocco in blocchi:
            if tipo in TIPI_CHIAVE:
                chiavi.append(chiave_in_chiaro(blocco, password))
            elif tipo == "CERTIFICATE":
                certificati.append(blocco)
    if not chiavi:
        raise Errore("Nel file non c'è la chiave privata del certificato: caricare il pacchetto completo")
    if len(chiavi) > 1:
        raise Errore("Nel file ci sono più chiavi private: caricare il pacchetto di un solo certificato")
    visti, unici = set(), []
    for c in certificati:
        impronta = hashlib.sha256(ssl.PEM_cert_to_DER_cert(c)).hexdigest()
        if impronta not in visti:
            visti.add(impronta)
            unici.append(c)
    foglia = next((c for c in unici if chiave_del_certificato(c, chiavi[0])), None)
    if foglia is None:
        raise Errore("Nel file non c'è il certificato che corrisponde alla chiave")
    autorita = [c for c in unici if c is not foglia]
    if not autorita:
        raise Errore("Nel file manca l'autorità del TAK Server (il certificato con cui riconoscerlo): caricare il "
                     "pacchetto completo (.zip) oppure un .pem che la contenga")
    d = dati_del_certificato(foglia)
    if d["scade"] and d["scade"] < adesso():
        raise Errore(f"Il certificato è scaduto il {ora_leggibile(d['scade'])}: crearne uno nuovo sul TAK Server")
    d.update(certificato=foglia, chiave=chiavi[0], autorita="".join(autorita), server=server, porta=porta)
    return d


def cartella_certificato(oid: str) -> str:
    return P(f"{CERTIFICATI_DIR}/{oid}")


def salva_certificato(oid: str, pacchetto: dict) -> None:
    """Scrive i file del certificato di un'organizzazione: leggibili solo dal servizio."""
    if not RE_ID.match(oid):
        raise Errore("organizzazione non valida")
    proprietario = utente_del_servizio() if os.geteuid() == 0 else None
    base = P(CERTIFICATI_DIR)
    os.makedirs(base, mode=0o700, exist_ok=True)
    cartella = cartella_certificato(oid)
    os.makedirs(cartella, mode=0o700, exist_ok=True)
    if proprietario and not RADICE:
        for c in (base, cartella):
            os.chown(c, *proprietario)
            os.chmod(c, 0o700)
    for nome, chiave in (("certificato.pem", "certificato"), ("chiave.pem", "chiave"), ("autorita.pem", "autorita")):
        scrivi_atomico(os.path.join(cartella, nome), pacchetto[chiave].encode(), 0o600, proprietario)


def rimuovi_certificato(oid: str) -> None:
    if RE_ID.match(oid):
        shutil.rmtree(cartella_certificato(oid), ignore_errors=True)


def file_del_certificato(oid: str) -> Optional[Tuple[str, str, str]]:
    cartella = cartella_certificato(oid)
    file = tuple(os.path.join(cartella, n) for n in ("certificato.pem", "chiave.pem", "autorita.pem"))
    return file if all(os.path.isfile(f) for f in file) else None   # type: ignore[return-value]


def metadati_certificato(pacchetto: dict, **altro: Any) -> dict:
    m = {k: pacchetto[k] for k in ("nome", "scade", "impronta")}
    m.update(caricato=int(adesso()), server=pacchetto.get("server", ""), porta=pacchetto.get("porta", PORTA_TAK))
    m.update({k: v for k, v in altro.items() if v})
    return m

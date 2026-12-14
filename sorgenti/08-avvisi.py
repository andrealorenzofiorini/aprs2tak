
# ---------------------------------------------------------------------------------------------------------------------
# Avvisi email (solo quando il programma lavora da solo) e versioni nuove
# ---------------------------------------------------------------------------------------------------------------------
# Nello stack gli avvisi li invia la sorveglianza della console, con la sua posta: il controllo del modulo chiama
# "aprs2tak.py controlla" e la console scrive quando qualcosa non va e quando torna a funzionare. Da solo, il programma
# li invia con la posta impostata nella pagina (facoltativa): una volta quando un problema dura da piu' di dieci
# minuti, di nuovo dopo un giorno se c'e' ancora, e una volta quando e' risolto.

AVVISI = DATI_DIR + "/avvisi.json"
RE_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}$")
RIPETI_AVVISO_S = 86400
INTERVALLO_NOVITA_S = 12 * 3600


def posta_scritta(dati: dict, attuale: dict) -> dict:
    server = str(dati.get("server", "")).strip().lower()
    if not server:
        return {}
    if not RE_HOST.match(server):
        raise Errore("Server della posta non valido (esempio: smtp.esempio.org)")
    porta = int(numero(dati.get("porta", 587), 1, 65535, "Porta del server della posta"))
    sicurezza = str(dati.get("sicurezza") or ("ssl" if porta == 465 else "starttls"))
    if sicurezza not in ("starttls", "ssl"):
        raise Errore("Sicurezza della posta non valida: starttls oppure ssl")
    utente = str(dati.get("utente", "")).strip()
    if len(utente) > 200 or not utente.isprintable():
        raise Errore("Nome utente della posta non valido")
    password = str(dati.get("password") or "") or (attuale.get("password", "") if attuale.get("server") == server else "")
    if len(password) > 300 or not password.isprintable():
        raise Errore("Password della posta non valida")
    mittente = str(dati.get("mittente", "")).strip()
    if not RE_EMAIL.match(mittente):
        raise Errore("Indirizzo del mittente non valido")
    destinatari = [x for x in re.split(r"[,;\s]+", str(dati.get("destinatari", ""))) if x]
    if not 1 <= len(destinatari) <= 10 or not all(RE_EMAIL.match(x) for x in destinatari):
        raise Errore("Destinatari non validi: da uno a dieci indirizzi email, separati da una virgola")
    return {"server": server, "porta": porta, "sicurezza": sicurezza, "utente": utente, "password": password,
            "mittente": mittente, "destinatari": destinatari}


def invia_email(posta: dict, oggetto: str, testo: str) -> None:
    """Invia un'email con la posta impostata. Errore con il motivo se non parte."""
    if not posta.get("server"):
        raise Errore("Posta non impostata")
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = posta["mittente"], ", ".join(posta["destinatari"]), oggetto[:200]
    m["Date"], m["Message-ID"] = formatdate(localtime=True), make_msgid(domain=posta["mittente"].split("@")[-1])
    m.set_content(testo)
    contesto = ssl.create_default_context()
    try:
        if posta["sicurezza"] == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(posta["server"], posta["porta"], timeout=30, context=contesto)
        else:
            client = smtplib.SMTP(posta["server"], posta["porta"], timeout=30)
        with client:
            if posta["sicurezza"] == "starttls":
                client.starttls(context=contesto)
            if posta.get("utente"):
                client.login(posta["utente"], posta.get("password", ""))
            client.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise Errore("Il server della posta rifiuta nome utente o password")
    except (smtplib.SMTPException, OSError, ssl.SSLError) as e:
        raise Errore(f"Invio non riuscito: {spiega_errore_di_rete(e, posta['server'])}")


class Avvisi:
    """Ricorda quali problemi sono gia' stati segnalati, anche dopo un riavvio del servizio."""

    def __init__(self) -> None:
        d = leggi_json(P(AVVISI))
        self.segnalati: Dict[str, dict] = d if isinstance(d, dict) else {}
        self.ultimo_errore = ""

    def controlla(self, problemi: List[dict], posta: dict, dove: str) -> None:
        if not posta.get("server"):
            return
        ora = adesso()
        gravi = {p["chiave"]: p for p in problemi if p["tipo"] == "errore"}
        nuovi = [p for k, p in gravi.items() if k not in self.segnalati
                 or ora - self.segnalati[k].get("inviato", 0) > RIPETI_AVVISO_S]
        risolti = [k for k in self.segnalati if k not in gravi]
        if not nuovi and not risolti:
            return
        righe = [f"DA VERIFICARE: {p['testo']}" for p in nuovi]
        righe += [f"Risolto: {self.segnalati[k].get('testo', k)}" for k in risolti]
        altri = [p for k, p in gravi.items() if p not in nuovi]
        if altri:
            righe.append("Ancora da verificare: " + "; ".join(p["testo"] for p in altri))
        oggetto = (f"aprs2tak {dove}: da verificare" if nuovi else f"aprs2tak {dove}: risolto")
        testo = "\n".join(righe) + f"\n\nControllato alle {time.strftime('%H:%M del %d/%m/%Y', time.localtime(ora))}.\n"
        try:
            invia_email(posta, oggetto, testo)
            self.ultimo_errore = ""
        except Errore as e:
            self.ultimo_errore = str(e)
            registra(f"avviso email non inviato: {e}")
            return
        for p in nuovi:
            self.segnalati[p["chiave"]] = {"inviato": ora, "testo": p["testo"]}
        for k in risolti:
            del self.segnalati[k]
        with contextlib.suppress(OSError):
            scrivi_json(P(AVVISI), self.segnalati)


def ultima_versione() -> Tuple[str, str, str]:
    """(versione, novita', errore) dell'ultima release pubblicata su GitHub."""
    richiesta = urllib.request.Request(f"{GITHUB_API}/repos/{PROGETTO}/releases/latest",
                                       headers={"User-Agent": f"aprs2tak/{VERSIONE}", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(richiesta, timeout=20) as r:
            d = json.loads(r.read(1 << 20).decode("utf-8"))
    except urllib.error.HTTPError as e:
        return "", "", f"GitHub risponde {e.code}"
    except (OSError, ValueError):
        return "", "", "GitHub non risponde"
    etichetta = str(d.get("tag_name") or "") if isinstance(d, dict) else ""
    versione = etichetta[1:] if etichetta.startswith("v") else etichetta
    if not RE_VERSIONE.match(versione):
        return "", "", "nell'ultima release non c'è un numero di versione"
    return versione, str(d.get("body") or "")[:3000], ""


def piu_nuova(a: str, b: str) -> bool:
    try:
        return tuple(int(x) for x in a.split(".")) > tuple(int(x) for x in b.split("."))
    except ValueError:
        return False

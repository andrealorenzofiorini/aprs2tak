
# ---------------------------------------------------------------------------------------------------------------------
# Lettura dei pacchetti APRS (APRS Protocol Reference 1.0.1, con le aggiunte di uso comune)
# ---------------------------------------------------------------------------------------------------------------------
# Formati di posizione letti: non compressa (con o senza ora), compressa, Mic-E (le radio Kenwood e Yaesu), oggetti e
# elementi, frasi NMEA ($GPRMC, $GPGGA) dei localizzatori semplici, pacchetti di terzi ("}", una volta sola). Nel
# commento: altitudine ("/A=") e precisione in piu' ("!DAO!"). Lo stato ">" non ha posizione: si ricorda per la stazione.
# L'ora scritta nel pacchetto non si usa: conta quando e' arrivato.

class Pacchetto:
    __slots__ = ("sorgente", "destinazione", "percorso", "via", "tipo", "formato", "lat", "lon", "ambiguita",
                 "tabella", "simbolo", "corso", "velocita", "altitudine", "commento", "oggetto", "vivo", "stato",
                 "emergenza")

    def __init__(self, sorgente: str, destinazione: str, percorso: List[str]):
        self.sorgente, self.destinazione, self.percorso = sorgente, destinazione, percorso
        self.via = ""                     # per un pacchetto di terzi: chi l'ha portato su APRS-IS
        self.tipo = ""                    # "posizione", "oggetto", "stato", oppure "" (altro: messaggi, meteo, ...)
        self.formato = ""                 # come era scritta la posizione
        self.lat: Optional[float] = None
        self.lon: Optional[float] = None
        self.ambiguita = 0                # 0-4: quante cifre la stazione ha nascosto (posizione approssimata)
        self.tabella = "/"
        self.simbolo = ""
        self.corso: Optional[int] = None          # gradi
        self.velocita: Optional[float] = None     # nodi
        self.altitudine: Optional[float] = None   # metri
        self.commento = ""
        self.oggetto = ""                 # per oggetti ed elementi: il loro nome
        self.vivo = True                  # un oggetto cancellato da chi l'aveva messo: False
        self.stato = ""                   # Mic-E: il messaggio scelto sulla radio; ">": il testo di stato
        self.emergenza = False

    def ha_posizione(self) -> bool:
        return self.lat is not None and self.lon is not None


DTI_MICE = "`'\x1c\x1d"
RE_POS_NON_COMPRESSA = re.compile(r"^(\d{2})([0-9 ]{2})\.([0-9 ]{2})([NnSs])(.)(\d{3})([0-9 ]{2})\.([0-9 ]{2})([EeWw])(.)")
RE_ORA = re.compile(r"^\d{6}[zh/]")
RE_ALTITUDINE = re.compile(r"/A=(-\d{5}|\d{6})")
RE_DAO = re.compile(r"!([\x21-\x7b])([\x20-\x7b]{2})!")
TABELLE = set("/\\ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
MEZZO_INTERVALLO = {0: 0.0, 1: 0.05, 2: 0.5, 3: 5.0, 4: 30.0}       # in primi: meta' di quanto e' nascosto
# Mic-E: il messaggio scelto sulla radio (tre bit, dai primi tre caratteri della destinazione)
MESSAGGI_MICE = {(1, 1, 1): "fuori servizio", (1, 1, 0): "in viaggio", (1, 0, 1): "in servizio",
                 (1, 0, 0): "di rientro", (0, 1, 1): "impegnato", (0, 1, 0): "speciale", (0, 0, 1): "priorità",
                 (0, 0, 0): "EMERGENZA"}


def base91(testo: str) -> int:
    v = 0
    for c in testo:
        o = ord(c) - 33
        if not 0 <= o <= 90:
            raise ValueError("carattere fuori dalla base 91")
        v = v * 91 + o
    return v


def testo_pulito(testo: str, massimo: int = 200) -> str:
    testo = "".join(c if c.isprintable() else " " for c in testo)
    return " ".join(testo.split())[:massimo]


def decodifica_riga(grezza: bytes) -> str:
    """Una riga di APRS-IS come testo: UTF-8 se lo e' (commenti con lettere accentate), altrimenti byte per byte."""
    grezza = grezza.rstrip(b"\r\n")
    try:
        return grezza.decode("utf-8")
    except UnicodeDecodeError:
        return grezza.decode("latin-1")


def leggi_riga(riga: str, _dentro: bool = False) -> Optional[Pacchetto]:
    """Un pacchetto da una riga di APRS-IS ("SORGENTE>DESTINAZIONE,PERCORSO:INFORMAZIONE"), oppure None se la riga non
    e' un pacchetto (le righe che iniziano con # sono del server). Un pacchetto che non si capisce ha tipo ""."""
    if not riga or riga[0] == "#" or len(riga) > 1000:
        return None
    testa, sep, info = riga.partition(":")
    if not sep or not info:
        return None
    sorgente, sep, resto = testa.partition(">")
    sorgente = sorgente.strip().upper()
    if not sep or not nominativo_valido(sorgente):
        return None
    campi = resto.split(",")
    p = Pacchetto(sorgente, campi[0].strip().upper(), [c.strip() for c in campi[1:]])
    if info[0] == "}" and not _dentro:           # di terzi: dentro c'e' un altro pacchetto intero
        interno = leggi_riga(info[1:], _dentro=True)
        if interno is not None:
            interno.via = sorgente
        return interno
    try:
        _decodifica(p, info)
    except (ValueError, IndexError, OverflowError, ZeroDivisionError):
        for campo in ("lat", "lon", "corso", "velocita", "altitudine"):
            setattr(p, campo, None)
        p.tipo, p.formato = "", ""
    return p


def _decodifica(p: Pacchetto, info: str) -> None:
    c = info[0]
    if c in "!=":
        if info.startswith("!!"):                 # stazione meteo Ultimeter: niente posizione
            return
        _posizione(p, info[1:])
    elif c in "/@":
        if not RE_ORA.match(info[1:8]):
            raise ValueError("ora")
        _posizione(p, info[8:])
    elif c in DTI_MICE:
        _mic_e(p, info)
    elif c == ";":
        _oggetto(p, info)
    elif c == ")":
        _elemento(p, info)
    elif c == "$":
        _nmea(p, info)
    elif c == "}":                                # di terzi dentro un pacchetto di terzi: non si apre
        return
    elif c == ">":
        testo = info[1:]
        if re.match(r"^\d{6}z", testo):
            testo = testo[7:]
        p.tipo, p.stato = "stato", testo_pulito(testo, 120)
    else:
        # Alcuni vecchi apparati mettono la posizione dopo un "!" entro i primi 40 caratteri
        i = info.find("!", 1, 41)
        if i > 0:
            _posizione(p, info[i + 1:])


def _posizione(p: Pacchetto, s: str) -> None:
    if not s:
        raise ValueError("vuota")
    if s[0].isdigit():
        _non_compressa(p, s)
    else:
        _compressa(p, s)
    if p.tipo != "oggetto":
        p.tipo = "posizione"


def _cifre_nascoste(cifre: str) -> int:
    """Quante cifre a destra sono spazi (posizione approssimata); errore se c'e' uno spazio prima di una cifra."""
    n = len(cifre) - len(cifre.rstrip(" "))
    if " " in cifre.rstrip(" "):
        raise ValueError("ambiguita'")
    return n


def _non_compressa(p: Pacchetto, s: str) -> None:
    m = RE_POS_NON_COMPRESSA.match(s)
    if not m:
        raise ValueError("posizione")
    lat_g, lat_m, lat_c, ns, tabella, lon_g, lon_m, lon_c, ew, simbolo = m.groups()
    livello = _cifre_nascoste(lat_m + lat_c)
    if tabella not in TABELLE or not simbolo.isprintable() or simbolo == " ":
        raise ValueError("simbolo")
    primi_lat = float((lat_m + "." + lat_c).replace(" ", "0"))
    primi_lon = float((lon_m + "." + lon_c).replace(" ", "0"))
    if primi_lat >= 60 or primi_lon >= 60:
        raise ValueError("primi")
    mezzo = MEZZO_INTERVALLO[livello]
    lat = int(lat_g) + min(primi_lat + mezzo, 59.999) / 60.0
    lon = int(lon_g) + min(primi_lon + mezzo, 59.999) / 60.0
    if lat > 90 or lon > 180:
        raise ValueError("fuori dal mondo")
    p.lat = -lat if ns in "Ss" else lat
    p.lon = -lon if ew in "Ww" else lon
    p.ambiguita, p.tabella, p.simbolo = livello, tabella, simbolo
    p.formato = p.formato or "non compressa"
    _estensioni(p, s[19:])


def _estensioni(p: Pacchetto, resto: str) -> None:
    m = re.match(r"^(\d{3}|\.{3}| {3})/(\d{3}|\.{3}| {3})", resto)
    if m:
        corso, velocita = m.groups()
        if corso.isdigit() and 1 <= int(corso) <= 360:
            p.corso = int(corso) % 360
        if velocita.isdigit():
            p.velocita = float(velocita)
        resto = resto[7:]
        if re.match(r"^/\d{3}/\d{3}", resto):          # rilevamento radiogoniometrico: non serve
            resto = resto[8:]
    elif re.match(r"^(PHG\d{4}|RNG\d{4}|DFS\d{4}|T\d{2}/C\d{2})", resto):
        resto = resto[7:]
    _commento(p, resto)


def _commento(p: Pacchetto, testo: str) -> None:
    m = RE_ALTITUDINE.search(testo)
    if m:
        p.altitudine = round(int(m.group(1)) * 0.3048, 1)
        testo = testo[:m.start()] + testo[m.end():]
    m = RE_DAO.search(testo)
    if m and p.ha_posizione():
        datum, dao = m.group(1), m.group(2)
        extra_lat = extra_lon = 0.0
        if datum == "W" and dao.isdigit():
            extra_lat, extra_lon = int(dao[0]) * 0.001 / 60, int(dao[1]) * 0.001 / 60
        elif datum == "w" and " " not in dao:
            extra_lat, extra_lon = (base91(dao[0]) / 91.0) * 0.01 / 60, (base91(dao[1]) / 91.0) * 0.01 / 60
        if (extra_lat or extra_lon) and p.ambiguita == 0:
            p.lat = p.lat + extra_lat if p.lat >= 0 else p.lat - extra_lat
            p.lon = p.lon + extra_lon if p.lon >= 0 else p.lon - extra_lon
        testo = testo[:m.start()] + testo[m.end():]
    p.commento = testo_pulito(testo)


def _compressa(p: Pacchetto, s: str) -> None:
    if len(s) < 13:
        raise ValueError("corta")
    tabella, y, x, simbolo, c, v, t = s[0], s[1:5], s[5:9], s[9], s[10], s[11], s[12]
    if "a" <= tabella <= "j":                     # sovrapposizione numerica: a=0 ... j=9
        tabella = chr(ord(tabella) - ord("a") + ord("0"))
    if tabella not in TABELLE or not simbolo.isprintable() or simbolo == " ":
        raise ValueError("simbolo")
    lat = 90.0 - base91(y) / 380926.0
    lon = -180.0 + base91(x) / 190463.0
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("fuori dal mondo")
    p.lat, p.lon, p.tabella, p.simbolo, p.formato = lat, lon, tabella, simbolo, "compressa"
    if c != " ":
        cv, vv, tv = ord(c) - 33, ord(v) - 33, ord(t) - 33
        if 0 <= tv <= 90 and (tv & 0x18) == 0x10 and 0 <= cv <= 90 and 0 <= vv <= 90:
            p.altitudine = round((1.002 ** (cv * 91 + vv)) * 0.3048, 1)        # piedi, dal GPS (frase GGA)
        elif 0 <= cv <= 89 and 0 <= vv <= 90:
            p.corso = cv * 4 if cv else None
            p.velocita = round(1.08 ** vv - 1, 1)
    _commento(p, s[13:])


def _cifra_mice(c: str) -> Tuple[str, int, bool]:
    """Un carattere della destinazione Mic-E: (cifra o spazio, bit del messaggio, messaggio personalizzato)."""
    if "0" <= c <= "9":
        return c, 0, False
    if "A" <= c <= "J":
        return chr(ord(c) - 17), 1, True
    if "P" <= c <= "Y":
        return chr(ord(c) - 32), 1, False
    if c == "K":
        return " ", 1, True
    if c == "L":
        return " ", 0, False
    if c == "Z":
        return " ", 1, False
    raise ValueError("destinazione Mic-E")


def _mic_e(p: Pacchetto, info: str) -> None:
    dest = p.destinazione.split("-")[0]
    if len(dest) != 6 or len(info) < 9:
        raise ValueError("Mic-E")
    cifre, bit, personalizzato = [], [], False
    for i, c in enumerate(dest):
        cifra, b, pers = _cifra_mice(c)
        if i >= 3 and pers:
            raise ValueError("destinazione Mic-E")
        cifre.append(cifra)
        if i < 3:
            bit.append(b)
            personalizzato = personalizzato or pers
    testo_lat = "".join(cifre)
    if " " in testo_lat[:2]:
        raise ValueError("gradi")
    livello = _cifre_nascoste(testo_lat[2:])
    nord = dest[3] >= "P"
    piu_cento = dest[4] >= "P"
    ovest = dest[5] >= "P"
    primi_lat = float((testo_lat[2:4] + "." + testo_lat[4:6]).replace(" ", "0"))
    if primi_lat >= 60:
        raise ValueError("primi")
    mezzo = MEZZO_INTERVALLO[livello]
    lat = int(testo_lat[:2]) + min(primi_lat + mezzo, 59.999) / 60.0
    gradi = ord(info[1]) - 28 + (100 if piu_cento else 0)
    if 180 <= gradi <= 189:
        gradi -= 80
    elif 190 <= gradi <= 199:
        gradi -= 190
    primi = ord(info[2]) - 28
    if primi >= 60:
        primi -= 60
    centesimi = ord(info[3]) - 28
    if not (0 <= gradi <= 179 and 0 <= primi < 60 and 0 <= centesimi < 100) or lat > 90:
        raise ValueError("longitudine Mic-E")
    lon = gradi + min(primi + centesimi / 100.0 + mezzo, 59.999) / 60.0
    sp, dc, se = ord(info[4]) - 28, ord(info[5]) - 28, ord(info[6]) - 28
    if not (0 <= sp <= 99 and 0 <= dc <= 99 and 0 <= se <= 99):
        raise ValueError("velocita' Mic-E")
    velocita = sp * 10 + dc // 10
    if velocita >= 800:
        velocita -= 800
    corso = (dc % 10) * 100 + se
    if corso >= 400:
        corso -= 400
    simbolo, tabella = info[7], info[8]
    if tabella not in TABELLE or not simbolo.isprintable() or simbolo == " ":
        raise ValueError("simbolo")
    p.lat = lat if nord else -lat
    p.lon = -lon if ovest else lon
    p.ambiguita, p.simbolo, p.tabella, p.formato, p.tipo = livello, simbolo, tabella, "Mic-E", "posizione"
    p.velocita = float(velocita)
    p.corso = corso % 360 if 0 < corso <= 360 else None
    chiave = tuple(bit)
    if chiave == (0, 0, 0):
        p.stato, p.emergenza = MESSAGGI_MICE[chiave], True
    elif personalizzato:
        p.stato = f"messaggio personalizzato {7 - (bit[0] * 4 + bit[1] * 2 + bit[2])}"
    else:
        p.stato = MESSAGGI_MICE[chiave]
    resto = info[9:]
    m = re.search(r"([\x21-\x7b]{3})\}", resto[:6])
    if m:
        p.altitudine = float(base91(m.group(1)) - 10000)
        resto = resto[:m.start()] + resto[m.end():]
    if resto[:1] in (">", "]", "`", "'"):                  # tipo di radio (Kenwood, Yaesu): non serve
        resto = resto[1:]
    resto = re.sub(r"(_[\x20-\x7e]|[=^])$", "", resto)
    _commento(p, resto)


def _oggetto(p: Pacchetto, info: str) -> None:
    if len(info) < 31 or info[10] not in "*_" or not RE_ORA.match(info[11:18]):
        raise ValueError("oggetto")
    nome = testo_pulito(info[1:10], 9)
    if not nome:
        raise ValueError("nome dell'oggetto")
    p.tipo, p.oggetto, p.vivo = "oggetto", nome, info[10] == "*"
    _posizione(p, info[18:])


def _elemento(p: Pacchetto, info: str) -> None:
    for i in range(4, min(len(info), 11)):
        if info[i] in "!_":
            nome = testo_pulito(info[1:i], 9)
            if not nome:
                break
            p.tipo, p.oggetto, p.vivo = "oggetto", nome, info[i] == "!"
            _posizione(p, info[i + 1:])
            return
    raise ValueError("elemento")


def _gradi_nmea(valore: str, emisfero: str, cifre_gradi: int) -> float:
    if not re.match(r"^\d{%d}\d{2}(\.\d+)?$" % cifre_gradi, valore) or emisfero not in "NSEW" or not emisfero:
        raise ValueError("NMEA")
    gradi = int(valore[:cifre_gradi]) + float(valore[cifre_gradi:]) / 60.0
    return -gradi if emisfero in "SW" else gradi


def _nmea(p: Pacchetto, info: str) -> None:
    frase = info.split("*")[0]
    campi = frase.split(",")
    nome = campi[0][3:] if len(campi[0]) == 6 else ""
    if nome == "RMC" and len(campi) >= 9 and campi[2] == "A":
        p.lat, p.lon = _gradi_nmea(campi[3], campi[4], 2), _gradi_nmea(campi[5], campi[6], 3)
        if campi[7]:
            p.velocita = float(campi[7])
        if campi[8]:
            p.corso = int(float(campi[8])) % 360 or None
    elif nome == "GGA" and len(campi) >= 10 and campi[6] not in ("", "0"):
        p.lat, p.lon = _gradi_nmea(campi[2], campi[3], 2), _gradi_nmea(campi[4], campi[5], 3)
        if campi[9]:
            p.altitudine = float(campi[9])
    else:
        return
    if abs(p.lat) > 90 or abs(p.lon) > 180:
        raise ValueError("fuori dal mondo")
    p.tipo, p.formato, p.simbolo = "posizione", "NMEA", ""


def distanza_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distanza sulla superficie terrestre (formula dell'emisenoverso, raggio medio)."""
    r = 6371.0088
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))

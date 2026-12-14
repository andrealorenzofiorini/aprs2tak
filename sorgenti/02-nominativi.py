
# ---------------------------------------------------------------------------------------------------------------------
# Nominativi ed elenchi
# ---------------------------------------------------------------------------------------------------------------------
# Un elenco e' fatto di righe "NOMINATIVO [nome da mostrare]". Il nominativo e' scritto come lo trasmette la radio,
# con l'SSID se c'e' (IZ2ABC-9). Come nel filtro di APRS-IS, "IZ2ABC" vale solo per la stazione senza SSID; con un
# asterisco in fondo ("IZ2ABC*") vale per tutte le stazioni che cominciano cosi' (IZ2ABC, IZ2ABC-7, IZ2ABC-9...).
# Prima dell'asterisco servono almeno quattro caratteri: "IZ2*" porterebbe sulla mappa ogni stazione di una regione.

RE_NOMINATIVO = re.compile(r"^[A-Z0-9]{1,9}(?:-[A-Z0-9]{1,2})?$")
RE_MODELLO = re.compile(r"^(?=.{1,12}$)[A-Z0-9]{1,9}(?:-[A-Z0-9]{0,2})?\*?$")
CARATTERI_PRIMA_DELL_ASTERISCO = 4
NOME_MAX = 40
STAZIONI_PER_ORGANIZZAZIONE = 200


def nominativo_valido(n: str) -> bool:
    return bool(RE_NOMINATIVO.match(n or "")) and len(n) <= 12


def difetto_del_modello(m: str) -> str:
    """Perche' un nominativo scritto in un elenco non va bene, oppure ""."""
    if not RE_MODELLO.match(m):
        return (f"\"{m}\" non è un nominativo: lettere senza accento e cifre, poi eventualmente un trattino e l'SSID "
                "(esempio: IZ2ABC-9), oppure un asterisco in fondo per tutte le stazioni del nominativo (IZ2ABC*)")
    if m.endswith("*"):
        if len(m) - 1 < CARATTERI_PRIMA_DELL_ASTERISCO:
            return (f"\"{m}\": prima dell'asterisco servono almeno {CARATTERI_PRIMA_DELL_ASTERISCO} caratteri, "
                    "altrimenti arriverebbero tutte le stazioni di una zona intera")
    elif m.endswith("-"):
        return f"\"{m}\": dopo il trattino va scritto l'SSID (esempio: IZ2ABC-9)"
    return ""


def nome_pulito(testo: str) -> str:
    """Il nome da mostrare accanto a un nominativo: una riga, caratteri visibili, al massimo NOME_MAX."""
    testo = " ".join(str(testo or "").split())
    testo = "".join(c for c in testo if c.isprintable())
    return testo[:NOME_MAX].strip()


def leggi_elenco(testo: str) -> Tuple[List[dict], List[str]]:
    """Dal testo scritto nella pagina (o nel terminale) all'elenco delle stazioni. Una riga per stazione:
    "IZ2ABC-9 Mario Rossi"; le righe vuote e quelle che iniziano con # non contano. Anche "IZ2ABC-9,IU2XYZ*" su una
    riga sola (come arriva da un campo della console). Restituisce (stazioni, difetti)."""
    stazioni: List[dict] = []
    difetti: List[str] = []
    visti: Set[str] = set()
    for riga in str(testo or "").replace("\r", "\n").split("\n"):
        riga = riga.strip()
        if not riga or riga.startswith("#"):
            continue
        pezzi = [riga]
        primo = (riga.split()[0] if riga.split() else "").rstrip(",;")
        if "," in primo:                      # "IZ2ABC-9,IU2XYZ*": piu' nominativi senza nome
            pezzi = [x for x in primo.split(",") if x.strip()]
        for pezzo in pezzi:
            parole = pezzo.split(None, 1)
            modello = parole[0].strip().rstrip(",;:").upper()
            nome = nome_pulito(re.sub(r"^[\s,;:=-]+", "", parole[1])) if len(parole) > 1 else ""
            difetto = difetto_del_modello(modello)
            if difetto:
                difetti.append(difetto)
                continue
            if modello in visti:
                difetti.append(f"\"{modello}\" è scritto due volte")
                continue
            visti.add(modello)
            stazioni.append({"nominativo": modello, "nome": nome})
    if len(stazioni) > STAZIONI_PER_ORGANIZZAZIONE:
        difetti.append(f"l'elenco ha {len(stazioni)} nominativi: al massimo {STAZIONI_PER_ORGANIZZAZIONE} per organizzazione")
    return stazioni, difetti


def scrivi_elenco(stazioni: Iterable[dict]) -> str:
    """L'elenco come testo, una stazione per riga: lo stesso formato che leggi_elenco accetta."""
    return "\n".join((s["nominativo"] + (" " + s["nome"] if s.get("nome") else "")) for s in stazioni)


def corrisponde(modello: str, nominativo: str) -> bool:
    if modello.endswith("*"):
        return nominativo.startswith(modello[:-1])
    return nominativo == modello


class Rubrica:
    """Chi cercare in quale organizzazione: per ogni nominativo sentito, le organizzazioni che lo hanno in elenco e il
    nome da mostrare. Si rifa' quando cambiano le impostazioni."""

    def __init__(self, organizzazioni: List[dict]):
        self.esatti: Dict[str, List[Tuple[str, str]]] = {}
        self.prefissi: List[Tuple[str, str, str]] = []
        for o in organizzazioni:
            if not o.get("attiva", True):
                continue
            for s in o.get("stazioni") or []:
                m = s["nominativo"]
                if m.endswith("*"):
                    self.prefissi.append((m[:-1], o["id"], s.get("nome") or ""))
                else:
                    self.esatti.setdefault(m, []).append((o["id"], s.get("nome") or ""))
        self.prefissi.sort(key=lambda x: -len(x[0]))

    def cerca(self, nominativo: str) -> Dict[str, str]:
        """{id organizzazione: nome da mostrare} per un nominativo. Un nome scritto per la stazione esatta vale piu' di
        quello scritto per un asterisco."""
        trovati: Dict[str, str] = {}
        for oid, nome in self.esatti.get(nominativo, []):
            trovati[oid] = nome
        for prefisso, oid, nome in self.prefissi:
            if nominativo.startswith(prefisso) and oid not in trovati:
                trovati[oid] = nome
        return trovati

    def vuota(self) -> bool:
        return not self.esatti and not self.prefissi

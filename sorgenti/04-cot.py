
# ---------------------------------------------------------------------------------------------------------------------
# Eventi per il TAK Server (Cursor on Target)
# ---------------------------------------------------------------------------------------------------------------------
# Una stazione e' un punto "amico" (a-f-...), con il nominativo (o il nome scritto nell'elenco) come nome sulla mappa,
# rotta e velocita' se le dice, e nelle note il commento APRS, lo stato e l'organizzazione. L'identificativo e'
# "APRS.<nominativo>": se la stessa stazione e' in due elenchi, chi vede tutti e due i canali la vede una volta sola.

TIPI_MAPPA = {
    "simbolo": "Dal simbolo APRS",
    "persona": "Persona a piedi",
    "veicolo": "Veicolo",
    "fissa": "Stazione fissa",
    "generico": "Punto generico",
}
COT_DEI_TIPI = {"persona": "a-f-G-U-C-I", "veicolo": "a-f-G-E-V-C", "fissa": "a-f-G-I", "generico": "a-f-G"}
# Dalla tabella primaria dei simboli APRS ("/") al tipo CoT piu' vicino. Il resto: unita' di terra generica.
COT_DEI_SIMBOLI = {
    ">": "a-f-G-E-V-C", "k": "a-f-G-E-V-C", "v": "a-f-G-E-V-C", "j": "a-f-G-E-V-C", "u": "a-f-G-E-V-C",
    "a": "a-f-G-E-V-C", "f": "a-f-G-E-V-C", "U": "a-f-G-E-V-C", "R": "a-f-G-E-V-C", "<": "a-f-G-E-V-C",
    "b": "a-f-G-E-V-C", "!": "a-f-G-E-V-C",
    "[": "a-f-G-U-C-I", "e": "a-f-G-U-C-I", "p": "a-f-G-U-C-I",
    "X": "a-f-A-C-H", "^": "a-f-A-C-F", "'": "a-f-A-C-F", "O": "a-f-A-C-L", "g": "a-f-A-C-F",
    "s": "a-f-S-C", "Y": "a-f-S-C", "C": "a-f-S-C",
    "-": "a-f-G-I", "#": "a-f-G-I", "&": "a-f-G-I", "_": "a-f-G-I", "r": "a-f-G-I", "y": "a-f-G-I", "n": "a-f-G-I",
    "h": "a-f-G-I", "H": "a-f-G-I", "+": "a-f-G-I", "o": "a-f-G-I", "d": "a-f-G-I", "`": "a-f-G-I",
}
COT_SECONDARI = {">": "a-f-G-E-V-C", "^": "a-f-A-C-F", "-": "a-f-G-I", "#": "a-f-G-I", "&": "a-f-G-I",
                 "_": "a-f-G-I", "n": "a-f-G-I", "j": "a-f-G-E-V-C", "k": "a-f-G-E-V-C", "u": "a-f-G-E-V-C",
                 "s": "a-f-S-C", "a": "a-f-G-E-V-C"}
NODI_IN_MS = 0.514444
IGNOTO = 9999999.0
# Quanto e' larga la zona in cui sta davvero una stazione che nasconde cifre della posizione (metri, raggio)
INCERTEZZA_AMBIGUITA = {1: 100.0, 2: 1000.0, 3: 10000.0, 4: 60000.0}


def ora_cot(quando: float) -> str:
    ms = int(round((quando - int(quando)) * 1000)) % 1000
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(int(quando))) + f".{ms:03d}Z"


def tipo_cot(p: "Pacchetto", scelto: str) -> str:
    if scelto in COT_DEI_TIPI:
        return COT_DEI_TIPI[scelto]
    if p.tabella == "/":
        return COT_DEI_SIMBOLI.get(p.simbolo, "a-f-G-U-C")
    if p.simbolo:
        return COT_SECONDARI.get(p.simbolo, "a-f-G")
    return "a-f-G-U-C"


def uid_di(p: "Pacchetto") -> str:
    if p.tipo == "oggetto":
        nome = re.sub(r"[^A-Za-z0-9._-]", "_", p.oggetto)[:20]
        return f"APRS.{p.sorgente}.{nome}"
    return f"APRS.{p.sorgente}"


def nome_sulla_mappa(p: "Pacchetto", nome: str) -> str:
    if p.tipo == "oggetto":
        return f"{p.oggetto} ({p.sorgente})"
    return f"{nome} ({p.sorgente})" if nome else p.sorgente


def note_di(p: "Pacchetto", organizzazione: str) -> str:
    pezzi = []
    if p.emergenza:
        pezzi.append("EMERGENZA (messaggio della radio)")
    if p.commento:
        pezzi.append(p.commento)
    if p.stato and not p.emergenza:
        pezzi.append(f"Stato: {p.stato}")
    if p.ambiguita:
        pezzi.append("Posizione approssimata dalla stazione")
    if p.via:
        pezzi.append(f"Ricevuto tramite {p.via}")
    pezzi.append(f"APRS, {organizzazione}")
    return " · ".join(pezzi)[:500]


def evento_cot(p: "Pacchetto", nome: str, organizzazione: str, scelto: str, durata_s: int,
               quando: Optional[float] = None) -> bytes:
    """L'evento CoT di una posizione APRS. Un oggetto cancellato da chi l'aveva messo scade subito."""
    quando = quando or adesso()
    scade = quando + (durata_s if p.vivo else 0)
    ce = INCERTEZZA_AMBIGUITA.get(p.ambiguita, IGNOTO)
    hae = p.altitudine if p.altitudine is not None and -500 < p.altitudine < 20000 else IGNOTO
    r = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
         f'<event version="2.0" uid={xml_attributo(uid_di(p))} type={xml_attributo(tipo_cot(p, scelto))} how="m-g" '
         f'time="{ora_cot(quando)}" start="{ora_cot(quando)}" stale="{ora_cot(scade)}">',
         f'<point lat="{p.lat:.6f}" lon="{p.lon:.6f}" hae="{hae:.1f}" ce="{ce:.1f}" le="{IGNOTO:.1f}"/>',
         "<detail>",
         f"<contact callsign={xml_attributo(nome_sulla_mappa(p, nome))}/>"]
    if p.velocita is not None or p.corso is not None:
        r.append(f'<track course="{float(p.corso or 0):.1f}" speed="{(p.velocita or 0.0) * NODI_IN_MS:.2f}"/>')
    if hae != IGNOTO:
        r.append('<precisionlocation altsrc="GPS" geopointsrc="GPS"/>')
    r.append(f"<remarks>{xml_testo(note_di(p, organizzazione))}</remarks>")
    r.append("</detail></event>")
    return "".join(r).encode("utf-8")


def evento_ping(uid: str, quando: Optional[float] = None) -> bytes:
    """Il "ci sono" dei client TAK: tiene vivo il collegamento quando non arriva nulla da portare."""
    quando = quando or adesso()
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<event version="2.0" uid={xml_attributo(uid + "-ping")} type="t-x-c-t" how="h-g-i-g-o" '
            f'time="{ora_cot(quando)}" start="{ora_cot(quando)}" stale="{ora_cot(quando + 20)}">'
            '<point lat="0.0" lon="0.0" hae="0.0" ce="9999999.0" le="9999999.0"/><detail/></event>').encode("utf-8")

#!/usr/bin/env python3
"""Costruisce il file da distribuire: dist/aprs2tak.py (i pezzi di sorgenti/ uno dopo l'altro, con dentro la versione
e i file della pagina) e dist/SHA256SUMS. Il risultato e' identico byte per byte a ogni costruzione: l'impronta della
release si puo' rifare da chiunque a partire dal sorgente.

    python3 strumenti/costruisci.py [CARTELLA]      (predefinita: dist)
"""
import hashlib
import os
import re
import sys

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE_DELLA_PAGINA = ("pagina.html", "pagina.css", "pagina.js", "icona.svg")


def versione() -> str:
    with open(os.path.join(RADICE, "VERSIONE"), encoding="utf-8") as f:
        v = f.read().strip()
    if not re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$", v):
        raise SystemExit(f"VERSIONE non valida: {v!r}")
    return v


def testo_del_programma() -> str:
    cartella = os.path.join(RADICE, "sorgenti")
    pezzi = sorted(n for n in os.listdir(cartella) if re.match(r"^\d{2}-[a-z-]+\.py$", n))
    testo = ""
    for n in pezzi:
        with open(os.path.join(cartella, n), encoding="utf-8") as f:
            testo += f.read().rstrip("\n") + "\n\n"
    pagina = []
    for n in FILE_DELLA_PAGINA:
        with open(os.path.join(RADICE, "pagina", n), encoding="utf-8") as f:
            pagina.append(f"    {n!r}: {f.read()!r},")
    riga = "PAGINA_INCLUSA: Dict[str, str] = {}  # @@PAGINA@@ (la costruzione mette qui i file della pagina)"
    if testo.count(riga) != 1:
        raise SystemExit("segnaposto della pagina non trovato in sorgenti/")
    testo = testo.replace(riga, "PAGINA_INCLUSA: Dict[str, str] = {\n" + "\n".join(pagina) + "\n}")
    testo = testo.replace("@@VERSIONE@@", versione())
    return testo.rstrip("\n") + "\n"


def costruisci(cartella: str) -> str:
    os.makedirs(cartella, exist_ok=True)
    testo = testo_del_programma().encode("utf-8")
    compile(testo, "aprs2tak.py", "exec")
    file = os.path.join(cartella, "aprs2tak.py")
    with open(file, "wb") as f:
        f.write(testo)
    os.chmod(file, 0o755)
    with open(os.path.join(cartella, "SHA256SUMS"), "w", encoding="utf-8") as f:
        f.write(f"{hashlib.sha256(testo).hexdigest()}  aprs2tak.py\n")
    return file


if __name__ == "__main__":
    print(costruisci(sys.argv[1] if len(sys.argv) > 1 else os.path.join(RADICE, "dist")))

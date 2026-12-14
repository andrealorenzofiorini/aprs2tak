#!/usr/bin/env python3
# aprs2tak @@VERSIONE@@ - posizioni APRS sulla mappa TAK, una organizzazione per canale.
# Copyright (C) 2026 Andrea Lorenzo Fiorini. Licenza AGPL-3.0-or-later: https://www.gnu.org/licenses/agpl-3.0.html
# Sorgente: https://github.com/andrealorenzofiorini/aprs2tak
"""aprs2tak: posizioni APRS sulla mappa TAK.

Riceve da APRS-IS (la rete internet dell'APRS, in sola lettura) i pacchetti delle stazioni scritte negli elenchi delle
organizzazioni, e porta le loro posizioni al TAK Server: ogni organizzazione con un certificato suo, quindi nel suo
canale. Non trasmette nulla verso l'APRS.

Due modi d'uso, con lo stesso programma:
  - da solo, su qualsiasi Linux con systemd: pagina web propria con password, certificati caricati dalla pagina;
  - dentro lo stack takit (modulo "APRS" della console): pagina dietro al login dello stack, certificati creati dalla
    console, aggiornamenti dalla console.

Solo libreria standard di Python (3.9 o successivo). openssl serve per leggere i file .p12 e per il certificato della
pagina quando il programma lavora da solo.

    sudo python3 aprs2tak.py installa          installa o aggiorna (da solo: chiede la password della pagina)
    sudo python3 aprs2tak.py stato             stato dei collegamenti e delle organizzazioni
    sudo python3 aprs2tak.py elenco            organizzazioni e nominativi
    sudo python3 aprs2tak.py --help            tutti i comandi
"""
import argparse
import base64
import contextlib
import datetime
import fcntl
import getpass
import glob
import hashlib
import hmac
import html
import http.server
import io
import ipaddress
import json
import math
import os
import pwd
import grp
import queue
import re
import secrets
import select
import shutil
import signal
import smtplib
import socket
import socketserver
import ssl
import string
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple
from xml.sax.saxutils import escape as xml_testo, quoteattr as xml_attributo

VERSIONE = "@@VERSIONE@@"
PROGETTO = "andrealorenzofiorini/aprs2tak"
SORGENTE = f"https://github.com/{PROGETTO}"

# Solo le prove cambiano questi valori: un "server" finto dentro una cartella, GitHub finto, programmi finti.
RADICE = os.environ.get("APRS2TAK_RADICE_DI_PROVA", "").rstrip("/")
GITHUB = os.environ.get("APRS2TAK_GITHUB_DI_PROVA", "https://github.com").rstrip("/")
GITHUB_API = os.environ.get("APRS2TAK_GITHUB_DI_PROVA", "https://api.github.com").rstrip("/")


def P(percorso: str) -> str:
    """Un percorso del server: con le prove, dentro la loro cartella."""
    return RADICE + percorso


PROGRAMMA_DIR = "/opt/aprs2tak"
PROGRAMMA = PROGRAMMA_DIR + "/aprs2tak.py"
PRECEDENTE = PROGRAMMA_DIR + "/precedente.py"
CONFIG_DIR = "/etc/aprs2tak"
PIATTAFORMA = CONFIG_DIR + "/piattaforma.json"        # da solo o nello stack: lo scrive solo l'installazione (root)
DATI_DIR = "/var/lib/aprs2tak"
IMPOSTAZIONI = DATI_DIR + "/impostazioni.json"         # organizzazioni, elenchi, collegamenti
CERTIFICATI_DIR = DATI_DIR + "/certificati"            # <id>/{certificato,chiave,autorita}.pem
STATO = DATI_DIR + "/stato.json"                        # lo scrive il servizio ogni pochi secondi
CODA_DIR = DATI_DIR + "/coda"                           # richieste del servizio per l'amministratore del server
ESITI_DIR = DATI_DIR + "/esiti"                         # come sono andate
CANALI = DATI_DIR + "/canali.json"                      # nello stack: i canali che esistono, copiati dalla console
ASPETTO_DIR = DATI_DIR + "/aspetto"                     # nello stack: colori e caratteri della console
PAGINA_TLS_DIR = DATI_DIR + "/pagina-tls"               # da solo: il certificato della pagina
BLOCCO_FILE = DATI_DIR + "/.blocco"
UNITA_DIR = "/etc/systemd/system"
SERVIZIO = "aprs2tak.service"
LAVORI_PATH = "aprs2tak-lavori.path"
LAVORI_SERVIZIO = "aprs2tak-lavori.service"
UTENTE = "aprs2tak"

MODO_SOLO = "solo"
MODO_STACK = "takit-stack"
PORTA_PAGINA_SOLO = 8560
PORTA_PAGINA_STACK = 19560          # la stessa della scheda del modulo nello stack
PORTA_TAK = 8089

RE_VERSIONE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")
RE_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*$")
RE_DOMINIO = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")
RE_PERCORSO = re.compile(r"^/[A-Za-z0-9._/-]{1,200}$")
RE_ID = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?$")     # organizzazione: entra nel nome del certificato
RE_LAVORO = re.compile(r"^[0-9a-f]{16}$")
RE_UTENTE_PAGINA = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")
SEGNI = {"ok": "✔ ", "avviso": "! ", "errore": "ERRORE: "}


class Errore(Exception):
    """Un errore da mostrare a chi usa il programma: il messaggio dice che cosa e' successo e che cosa fare."""


def adesso() -> float:
    return time.time()


def ora_leggibile(quando: Optional[float]) -> str:
    if not quando:
        return "mai"
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(quando))


def durata_leggibile(secondi: float) -> str:
    secondi = int(max(0, secondi))
    if secondi < 90:
        return f"{secondi} secondi"
    if secondi < 5400:
        return f"{round(secondi / 60)} minuti"
    if secondi < 2 * 86400:
        return f"{round(secondi / 3600)} ore"
    return f"{round(secondi / 86400)} giorni"


def registra(testo: str) -> None:
    """Una riga per il registro del servizio (journalctl -u aprs2tak). Mai chiavi o password."""
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + testo, file=sys.stderr, flush=True)


def leggi_json(percorso: str, massimo: int = 4 << 20) -> Any:
    """Il contenuto di un file JSON, oppure None se manca o non si legge. Non segue i collegamenti simbolici."""
    try:
        fd = os.open(percorso, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if (st.st_mode & 0o170000) != 0o100000 or st.st_size > massimo:
            return None
        with os.fdopen(fd, "rb") as f:
            fd = -1
            return json.loads(f.read(massimo + 1).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    finally:
        if fd >= 0:
            os.close(fd)


def scrivi_atomico(percorso: str, dati: bytes, modo: int = 0o600, proprietario: Optional[Tuple[int, int]] = None) -> None:
    """Scrive un file per intero o non lo scrive: un file temporaneo nella stessa cartella, poi lo scambio. Il file
    temporaneo nasce nuovo (O_EXCL) e non segue i collegamenti: sicuro anche in una cartella di un altro utente."""
    cartella = os.path.dirname(percorso) or "."
    tmp = os.path.join(cartella, f".{os.path.basename(percorso)}.{secrets.token_hex(6)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, modo)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(dati)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, modo)
        if proprietario is not None and not RADICE:
            os.chown(tmp, *proprietario)
        os.replace(tmp, percorso)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def scrivi_json(percorso: str, dati: Any, modo: int = 0o600, proprietario: Optional[Tuple[int, int]] = None) -> None:
    scrivi_atomico(percorso, (json.dumps(dati, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"),
                   modo, proprietario)


class Blocco:
    """Un blocco tra processi (servizio, comandi da terminale): chi scrive le impostazioni le scrive da solo."""

    def __init__(self, percorso: Optional[str] = None):
        self.percorso = percorso or P(BLOCCO_FILE)
        self.fd = -1

    def __enter__(self) -> "Blocco":
        self.fd = os.open(self.percorso, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_: Any) -> None:
        with contextlib.suppress(OSError):
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
        self.fd = -1


def utente_del_servizio() -> Optional[Tuple[int, int]]:
    """uid e gid dell'utente del servizio, se esiste (con le prove: nessuno, i file restano di chi lancia)."""
    if RADICE:
        return None
    try:
        p = pwd.getpwnam(UTENTE)
        return p.pw_uid, p.pw_gid
    except KeyError:
        return None


def leggi_piattaforma() -> dict:
    """Come e' installato il programma: da solo o nello stack. Senza il file: da solo, con i valori di fabbrica."""
    d = leggi_json(P(PIATTAFORMA))
    if not isinstance(d, dict) or d.get("modo") not in (MODO_SOLO, MODO_STACK):
        return {"modo": MODO_SOLO, "porta": PORTA_PAGINA_SOLO, "indirizzo": "0.0.0.0", "https": True}
    return d


def nello_stack(piattaforma: Optional[dict] = None) -> bool:
    return (piattaforma or leggi_piattaforma()).get("modo") == MODO_STACK

"""Attrezzi comuni delle prove: il programma costruito, autorita' e certificati di prova, APRS-IS e TAK Server finti."""
import importlib.util
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

QUI = os.path.dirname(os.path.abspath(__file__))
RADICE_REPO = os.path.dirname(QUI)
sys.path.insert(0, os.path.join(RADICE_REPO, "strumenti"))
import costruisci  # noqa: E402

_COSTRUITO = {}


def programma() -> str:
    """Il percorso di aprs2tak.py costruito (una volta per tutte le prove)."""
    if "file" not in _COSTRUITO:
        cartella = tempfile.mkdtemp(prefix="aprs2tak-dist-")
        _COSTRUITO["file"] = costruisci.costruisci(cartella)
    return _COSTRUITO["file"]


def modulo(radice: str = ""):
    """Il programma costruito, caricato come modulo Python. Con una radice di prova i percorsi stanno li' dentro."""
    if "modulo" not in _COSTRUITO:
        spec = importlib.util.spec_from_file_location("aprs2tak_prova", programma())
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _COSTRUITO["modulo"] = m
    m = _COSTRUITO["modulo"]
    m.RADICE = radice.rstrip("/")
    return m


def radice_di_prova(caso) -> str:
    """Una cartella che fa da server: /etc, /var/lib, /opt dentro. Si cancella alla fine della prova."""
    r = tempfile.mkdtemp(prefix="aprs2tak-radice-")
    caso.addCleanup(shutil.rmtree, r, True)
    for c in ("/etc/aprs2tak", "/var/lib/aprs2tak/coda", "/var/lib/aprs2tak/esiti", "/var/lib/aprs2tak/.tmp",
              "/var/lib/aprs2tak/certificati", "/opt/aprs2tak", "/etc/systemd/system"):
        os.makedirs(r + c, exist_ok=True)
    return r


def porta_libera() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def attendi(condizione, secondi: float = 10.0, passo: float = 0.05) -> bool:
    fine = time.time() + secondi
    while time.time() < fine:
        if condizione():
            return True
        time.sleep(passo)
    return condizione()


# ---- certificati di prova (openssl vero) ------------------------------------------------------------------------

def openssl(*argomenti, ingresso=None):
    r = subprocess.run(["openssl", *argomenti], input=ingresso, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode())
    return r.stdout


class Autorita:
    """Un'autorita' di prova (come quella di un TAK Server), il certificato del server e quelli dei client."""

    def __init__(self, cartella: str, nome: str = "takit-prova"):
        self.cartella = cartella
        os.makedirs(cartella, exist_ok=True)
        self.ca_key, self.ca_crt = self.p("ca.key"), self.p("ca.pem")
        openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", self.ca_key, "-out", self.ca_crt,
                "-days", "800", "-subj", f"/CN={nome}-ca", "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        self.server_crt, self.server_key = self.firma("takserver.prova.test", server=True)

    def p(self, nome: str) -> str:
        return os.path.join(self.cartella, nome)

    def firma(self, nome: str, server: bool = False, giorni: int = 400):
        key, csr, crt = self.p(nome + ".key"), self.p(nome + ".csr"), self.p(nome + ".pem")
        openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", csr, "-subj", f"/CN={nome}")
        ext = self.p(nome + ".ext")
        with open(ext, "w") as f:
            f.write("basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n")
            f.write(("extendedKeyUsage=serverAuth\nsubjectAltName=DNS:" + nome + "\n") if server else "extendedKeyUsage=clientAuth\n")
        argomenti = ["x509", "-req", "-in", csr, "-CA", self.ca_crt, "-CAkey", self.ca_key, "-CAcreateserial",
                     "-out", crt, "-days", str(giorni), "-extfile", ext]
        openssl(*argomenti)
        return crt, key

    def p12(self, nome: str, password: str, con_autorita: bool = True, legacy: bool = False) -> bytes:
        crt, key = self.p(nome + ".pem"), self.p(nome + ".key")
        argomenti = ["pkcs12", "-export", "-in", crt, "-inkey", key, "-passout", f"pass:{password}", "-name", nome]
        if con_autorita:
            argomenti += ["-certfile", self.ca_crt]
        if legacy:
            argomenti += ["-legacy"]
        return openssl(*argomenti)

    def pacchetto_dello_stack(self, nome: str, server: str = "takserver.prova.test") -> bytes:
        """Come lo prepara la console takit: certificato, chiave senza password, autorita' e un README."""
        import io
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.write(self.p(nome + ".pem"), nome + ".pem")
            z.write(self.p(nome + ".key"), nome + ".key")
            z.write(self.ca_crt, "ca.pem")
            z.writestr("README.txt", f"Server: {server}\nPort: 8089\n")
        return b.getvalue()

    def pacchetto_dati(self, nome: str, password: str, server: str = "tak.prova.test") -> bytes:
        """Come il pacchetto dati di un client del TAK Server: il .p12 del client e quello dell'autorita'."""
        import io
        truststore = openssl("pkcs12", "-export", "-nokeys", "-in", self.ca_crt, "-passout", f"pass:{password}")
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr(f"certs/{nome}.p12", self.p12(nome, password, con_autorita=False))
            z.writestr("certs/truststore-root.p12", truststore)
            z.writestr("certs/config.pref", '<?xml version="1.0"?><preferences><preference version="1" '
                       'name="cot_streams"><entry key="connectString0" class="class java.lang.String">'
                       f'{server}:8089:ssl</entry></preference></preferences>')
            z.writestr("MANIFEST/manifest.xml", "<MissionPackageManifest/>")
        return b.getvalue()


# ---- APRS-IS finto ----------------------------------------------------------------------------------------------

class AprsIsFinto:
    """Accetta i client, registra la riga di accesso e manda loro le righe che la prova vuole."""

    def __init__(self):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.porta = self.server.getsockname()[1]
        self.client = []
        self.accessi = []
        self.blocco = threading.Lock()
        self.fermo = False
        threading.Thread(target=self._accetta, daemon=True).start()

    def _accetta(self):
        while not self.fermo:
            try:
                c, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._parla, args=(c,), daemon=True).start()

    def _parla(self, c):
        try:
            c.sendall(b"# aprsc 2.1.19-prova\r\n")
            f = c.makefile("rb")
            riga = f.readline().decode().strip()
            with self.blocco:
                self.accessi.append(riga)
            login = riga.split()[1] if len(riga.split()) > 1 else "?"
            c.sendall(f"# logresp {login} unverified, server T2PROVA\r\n".encode())
            with self.blocco:
                self.client.append(c)
            while not self.fermo:
                if not f.readline():
                    break
        except OSError:
            pass

    def manda(self, *righe: str):
        dati = b"".join(r.encode("latin-1") + b"\r\n" for r in righe)
        with self.blocco:
            for c in list(self.client):
                try:
                    c.sendall(dati)
                except OSError:
                    self.client.remove(c)

    def ferma(self):
        self.fermo = True
        with self.blocco:
            for c in self.client:
                try:
                    c.close()
                except OSError:
                    pass
        self.server.close()


# ---- TAK Server finto -------------------------------------------------------------------------------------------

class TakFinto:
    """Un TAK Server finto in TLS che vuole il certificato del client: per ogni client (nome nel certificato) tiene gli
    eventi ricevuti."""

    def __init__(self, autorita: Autorita, revocati=()):
        self.contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.contesto.load_cert_chain(autorita.server_crt, autorita.server_key)
        self.contesto.load_verify_locations(autorita.ca_crt)
        self.contesto.verify_mode = ssl.CERT_REQUIRED
        self.server = socket.create_server(("127.0.0.1", 0))
        self.porta = self.server.getsockname()[1]
        self.eventi = {}
        self.collegati = []
        self.revocati = set(revocati)
        self.blocco = threading.Lock()
        threading.Thread(target=self._accetta, daemon=True).start()

    def _accetta(self):
        while True:
            try:
                c, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._parla, args=(c,), daemon=True).start()

    def _parla(self, c):
        try:
            s = self.contesto.wrap_socket(c, server_side=True)
        except (ssl.SSLError, OSError):
            c.close()
            return
        nome = dict(x[0] for x in s.getpeercert()["subject"])["commonName"]
        if nome in self.revocati:
            s.close()
            return
        with self.blocco:
            self.collegati.append(nome)
        resto = b""
        try:
            while True:
                dati = s.recv(65536)
                if not dati:
                    break
                resto += dati
                while b"</event>" in resto:
                    evento, resto = resto.split(b"</event>", 1)
                    evento = evento + b"</event>"
                    if b't-x-c-t' in evento:
                        continue
                    with self.blocco:
                        self.eventi.setdefault(nome, []).append(evento.decode("utf-8"))
        except (OSError, ssl.SSLError):
            pass
        finally:
            with self.blocco:
                if nome in self.collegati:
                    self.collegati.remove(nome)

    def di(self, nome: str):
        with self.blocco:
            return list(self.eventi.get(nome, []))

    def ferma(self):
        self.server.close()


def scrivi_json(percorso: str, dati) -> None:
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    with open(percorso, "w") as f:
        json.dump(dati, f)


def leggi_json(percorso: str):
    with open(percorso) as f:
        return json.load(f)

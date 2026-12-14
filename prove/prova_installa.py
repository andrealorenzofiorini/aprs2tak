"""Installazione da solo, servizi di sistema, disinstallazione, aggiornamento dalla release su GitHub (finto)."""
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import unittest

import comune

PASSWORD = "Una-Chiave-Lunga-Di-Prova-9"


class GitHubFinto:
    def __init__(self):
        self.file = {}
        g = self

        class G(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                corpo = g.file.get(self.path)
                self.send_response(200 if corpo is not None else 404)
                self.send_header("Content-Length", str(len(corpo or b"")))
                self.end_headers()
                self.wfile.write(corpo or b"")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), G)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def pubblica(self, versione, programma, somma=None):
        base = f"/andrealorenzofiorini/aprs2tak/releases/download/v{versione}"
        self.file[f"{base}/aprs2tak.py"] = programma
        self.file[f"{base}/SHA256SUMS"] = f"{somma or hashlib.sha256(programma).hexdigest()}  aprs2tak.py\n".encode()
        self.file["/repos/andrealorenzofiorini/aprs2tak/releases/latest"] = json.dumps(
            {"tag_name": f"v{versione}", "body": "Novità di prova"}).encode()

    def ferma(self):
        self.server.shutdown()
        self.server.server_close()


def versione_nuova(versione):
    with open(comune.programma(), "rb") as f:
        testo = f.read()
    return testo.replace(b'VERSIONE = "1.0.0"', f'VERSIONE = "{versione}"'.encode()).replace(
        b"# aprs2tak 1.0.0 -", f"# aprs2tak {versione} -".encode())


class Installazione(unittest.TestCase):
    def setUp(self):
        self.radice = comune.radice_di_prova(self)
        self.github = GitHubFinto()
        self.addCleanup(self.github.ferma)
        self.ambiente = dict(os.environ, APRS2TAK_RADICE_DI_PROVA=self.radice, APRS2TAK_GITHUB_DI_PROVA=self.github.url)

    def lancia(self, *argomenti, programma=None, ingresso=None):
        r = subprocess.run([sys.executable, "-I", programma or comune.programma(), *argomenti], input=ingresso,
                           capture_output=True, text=True, env=self.ambiente, timeout=300)
        return r.returncode, r.stdout + r.stderr

    def test_installa_reinstalla_disinstalla(self):
        codice, testo = self.lancia("installa", "--password-da-ingresso", ingresso=PASSWORD + "\n")
        self.assertEqual(codice, 0, testo)
        self.assertIn("password della pagina impostata", testo)
        self.assertIn("certificato della pagina creato", testo)
        self.assertIn("Pagina: https://", testo)
        unita = open(self.radice + "/etc/systemd/system/aprs2tak.service").read()
        for riga in ("User=aprs2tak", "ExecStart=", "/opt/aprs2tak/aprs2tak.py servizio", "NoNewPrivileges=yes",
                     "ProtectSystem=strict", "ReadWritePaths=/var/lib/aprs2tak", "CapabilityBoundingSet=\n"):
            self.assertIn(riga, unita)
        self.assertIn("DirectoryNotEmpty=/var/lib/aprs2tak/coda",
                      open(self.radice + "/etc/systemd/system/aprs2tak-lavori.path").read())
        d = comune.leggi_json(self.radice + "/var/lib/aprs2tak/impostazioni.json")
        self.assertTrue(d["accesso"]["impronta"].startswith("pbkdf2_sha256$600000$"))
        self.assertNotIn(PASSWORD, json.dumps(d))
        # di nuovo: niente da chiedere, il programma e' gia' al suo posto
        codice, testo = self.lancia("installa")
        self.assertEqual(codice, 0, testo)
        self.assertIn("già al suo posto", testo)
        self.assertNotIn("password della pagina impostata", testo)
        # password troppo facile
        codice, testo = self.lancia("installa", "--cambia-password", "--password-da-ingresso", ingresso="corta\n")
        self.assertEqual(codice, 1)
        self.assertIn("almeno 12 caratteri", testo)
        # disinstallare chiede conferma; i dati restano
        self.assertEqual(self.lancia("disinstalla", programma=self.radice + "/opt/aprs2tak/aprs2tak.py")[0], 2)
        codice, testo = self.lancia("disinstalla", "--si", programma=self.radice + "/opt/aprs2tak/aprs2tak.py")
        self.assertEqual(codice, 0, testo)
        self.assertFalse(os.path.exists(self.radice + "/opt/aprs2tak"))
        self.assertFalse(os.path.exists(self.radice + "/etc/systemd/system/aprs2tak.service"))
        self.assertTrue(os.path.isfile(self.radice + "/var/lib/aprs2tak/impostazioni.json"))

    def test_solo_su_questo_server(self):
        codice, testo = self.lancia("installa", "--solo-locale", "--porta", "8600", "--password-da-ingresso",
                                    ingresso=PASSWORD + "\n")
        self.assertEqual(codice, 0, testo)
        p = comune.leggi_json(self.radice + "/etc/aprs2tak/piattaforma.json")
        self.assertEqual((p["indirizzo"], p["https"], p["porta"]), ("127.0.0.1", False, 8600))
        self.assertIn("Pagina: http://127.0.0.1:8600/", testo)
        # reinstallando senza dirlo resta solo su questo server; con --da-rete torna raggiungibile
        self.assertEqual(self.lancia("installa")[0], 0)
        p = comune.leggi_json(self.radice + "/etc/aprs2tak/piattaforma.json")
        self.assertEqual((p["indirizzo"], p["porta"]), ("127.0.0.1", 8600))
        codice, testo = self.lancia("installa", "--da-rete")
        self.assertEqual(codice, 0, testo)
        p = comune.leggi_json(self.radice + "/etc/aprs2tak/piattaforma.json")
        self.assertEqual((p["indirizzo"], p["https"]), ("0.0.0.0", True))
        self.assertEqual(self.lancia("installa", "--da-rete", "--solo-locale")[0], 1)

    def test_aggiornamento_dalla_release(self):
        self.assertEqual(self.lancia("installa", "--password-da-ingresso", ingresso=PASSWORD + "\n")[0], 0)
        installato = self.radice + "/opt/aprs2tak/aprs2tak.py"
        nuovo = versione_nuova("1.0.1")
        self.github.pubblica("1.0.1", nuovo)
        # la versione nuova si vede (la pagina la chiede a GitHub)
        m = comune.modulo(self.radice)
        self.addCleanup(comune.modulo, "")
        vecchi = (m.GITHUB, m.GITHUB_API)
        m.GITHUB = m.GITHUB_API = self.github.url
        self.addCleanup(lambda: (setattr(m, "GITHUB", vecchi[0]), setattr(m, "GITHUB_API", vecchi[1])))
        self.assertEqual(m.ultima_versione(), ("1.0.1", "Novità di prova", ""))
        # la richiesta della pagina, eseguita dall'amministratore del server
        numero = m.metti_in_coda({"azione": "aggiorna", "versione": "1.0.1", "da": "amministratore"})
        codice, testo = self.lancia("lavora", programma=installato)
        self.assertEqual(codice, 0, testo)
        esito = comune.leggi_json(f"{self.radice}/var/lib/aprs2tak/esiti/{numero}.json")
        self.assertEqual((esito["esito"], esito["messaggio"]), ("ok", "Aggiornato alla versione 1.0.1"), esito)
        with open(installato, "rb") as f:
            self.assertEqual(f.read(), nuovo)
        with open(self.radice + "/opt/aprs2tak/precedente.py", "rb") as f:
            self.assertIn(b'VERSIONE = "1.0.0"', f.read())
        self.assertFalse(os.path.exists(self.radice + "/opt/aprs2tak/nuovo.py"))
        self.assertEqual(comune.leggi_json(self.radice + "/etc/aprs2tak/piattaforma.json")["versione"], "1.0.1")

    def test_release_cambiata_non_si_installa(self):
        self.assertEqual(self.lancia("installa", "--password-da-ingresso", ingresso=PASSWORD + "\n")[0], 0)
        installato = self.radice + "/opt/aprs2tak/aprs2tak.py"
        self.github.pubblica("1.0.2", versione_nuova("1.0.2"), somma="a" * 64)
        m = comune.modulo(self.radice)
        self.addCleanup(comune.modulo, "")
        numero = m.metti_in_coda({"azione": "aggiorna", "versione": "1.0.2", "da": "amministratore"})
        self.assertEqual(self.lancia("lavora", programma=installato)[0], 0)
        esito = comune.leggi_json(f"{self.radice}/var/lib/aprs2tak/esiti/{numero}.json")
        self.assertEqual(esito["esito"], "errore")
        self.assertIn("impronta diversa", esito["messaggio"])
        with open(installato, "rb") as f:
            self.assertIn(b'VERSIONE = "1.0.0"', f.read())
        # e un file che dice un'altra versione
        self.github.pubblica("1.0.3", versione_nuova("1.0.4"))
        numero = m.metti_in_coda({"azione": "aggiorna", "versione": "1.0.3", "da": "amministratore"})
        self.lancia("lavora", programma=installato)
        self.assertIn("non c'è scritta la versione 1.0.3",
                      comune.leggi_json(f"{self.radice}/var/lib/aprs2tak/esiti/{numero}.json")["messaggio"])

    def test_un_file_non_costruito_non_si_installa(self):
        with open(comune.programma()) as f:
            testo = f.read().replace('VERSIONE = "1.0.0"', 'VERSIONE = "@@" "VERSIONE@@"', 1)
        finto = os.path.join(self.radice, "non-costruito.py")
        with open(finto, "w") as f:
            f.write(testo)
        codice, testo = self.lancia("installa", "--password-da-ingresso", programma=finto, ingresso=PASSWORD + "\n")
        self.assertEqual(codice, 1)
        self.assertIn("non è un aprs2tak.py costruito", testo)
        self.assertFalse(os.path.exists(self.radice + "/opt/aprs2tak/aprs2tak.py"))


if __name__ == "__main__":
    unittest.main()

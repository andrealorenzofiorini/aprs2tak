"""Il programma dentro lo stack takit: installazione con le opzioni dello stack, aspetto della console, pagina dietro
al login dello stack, richieste alla console (certificati, canali, aggiornamenti) attraverso le richieste per
l'amministratore del server."""
import http.client
import json
import os
import signal
import subprocess
import sys
import time
import unittest
import xml.etree.ElementTree as ET

import comune

CONSOLE_FINTA = r'''#!/usr/bin/env python3
# La console takit finta: annota le richieste e, per "aprs certificati", fa quello che fa azioni/certificati.sh del
# modulo vero: un certificato per ogni organizzazione, passato ad aprs2tak con il suo comando.
import json, os, secrets, subprocess, sys, time
RADICE = @RADICE@
CA = @CA@
a = sys.argv[1:]
d = dict(zip(a[1::2], a[2::2])) if a and a[0] == "chiedi" else {}
with open(RADICE + "/chiesti.txt", "a") as f:
    f.write(json.dumps(a) + "\n")
numero = secrets.token_hex(8)
codice, uscita = 0, "== In breve\n✔ Operazione eseguita"
if (d.get("--modulo"), d.get("--azione")) == ("aprs", "certificati"):
    ambiente = dict(os.environ, APRS2TAK_RADICE_DI_PROVA=RADICE)
    programma = RADICE + "/opt/aprs2tak/aprs2tak.py"
    elenco = subprocess.run([sys.executable, "-I", programma, "elenco", "--per-i-certificati"], capture_output=True,
                            text=True, env=ambiente).stdout
    fatti = 0
    for riga in elenco.splitlines():
        oid, canale = riga.split("\t")[:2]
        subprocess.run([sys.executable, "-I", programma, "certificato", oid, "--pacchetto", f"{CA}/aprs-{oid}.zip",
                        "--programma", "aprs-" + oid, "--canale", canale], env=ambiente, check=True,
                       capture_output=True)
        fatti += 1
    uscita = f"== In breve\n✔ Certificati delle organizzazioni pronti: {fatti}"
cartella = RADICE + "/var/lib/takit-stack/console/pubblico/esiti"
os.makedirs(cartella, exist_ok=True)
with open(f"{cartella}/{int(time.time() * 1000):015d}-{numero}.json", "w") as f:
    json.dump({"id": numero, "codice": codice, "uscita": uscita}, f)
print(numero)
'''


class NelloStack(unittest.TestCase):
    def setUp(self):
        self.radice = r = comune.radice_di_prova(self)
        self.ambiente = dict(os.environ, APRS2TAK_RADICE_DI_PROVA=r, APRS2TAK_GITHUB_DI_PROVA="http://127.0.0.1:9")
        self.ca = comune.Autorita(os.path.join(r, "ca"))
        # lo stack finto: console, aspetto, impianto con la cartella di lavoro e i canali che il login conosce
        os.makedirs(r + "/opt/takit-stack/console")
        with open(r + "/opt/takit-stack/console/takit_console.py", "w") as f:
            f.write(CONSOLE_FINTA.replace("@RADICE@", repr(r)).replace("@CA@", repr(self.ca.cartella)))
        os.makedirs(r + "/opt/takit-stack/marca/caratteri")
        os.makedirs(r + "/opt/takit-stack/marca/icone")
        comune.scrivi_json(r + "/opt/takit-stack/marca/tema.json", {
            "formato": 1, "predefinito": "scuro", "carattere": "\"Atkinson Hyperlegible Next\",system-ui,sans-serif",
            "carattere_fisso": "ui-monospace,monospace", "dimensione": 15, "raggio": 12,
            "caratteri": [{"famiglia": "Atkinson Hyperlegible Next", "file": "caratteri/Prova-wght.woff2", "peso": "200 800"}],
            "scuro": {"fondo": "#14181d", "carta": "#1e242b", "bordo": "#2e3640", "testo": "#f2f4f6", "tenue": "#a9b4c0",
                      "accento": "#ff7a1a", "bene": "#3ecf8e", "avviso": "#ffc02e", "male": "#ff6b5e"}})
        with open(r + "/opt/takit-stack/marca/caratteri/Prova-wght.woff2", "wb") as f:
            f.write(b"wOF2-finto")
        with open(r + "/opt/takit-stack/marca/icone/aprs.svg", "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg"/>')
        comune.scrivi_json(r + "/etc/takit-stack/impianto.json", {"formato": 1, "dominio": "prova.test",
                                                                   "lavoro": "/var/lib/takit-stack/console"})
        comune.scrivi_json(r + "/var/lib/takit-stack/console/canali.json",
                           {"quando": time.time(), "canali": ["APRS ARI", "Squadra", "nome non valido!"]})
        self.tak = comune.TakFinto(self.ca)
        self.addCleanup(self.tak.ferma)

    def lancia(self, *argomenti):
        r = subprocess.run([sys.executable, "-I", self.radice + "/opt/aprs2tak/aprs2tak.py", *argomenti],
                           capture_output=True, text=True, env=self.ambiente, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def installa(self, *extra):
        return subprocess.run([sys.executable, "-I", comune.programma(), "installa", *extra], capture_output=True,
                              text=True, env=self.ambiente, timeout=120, stdin=subprocess.DEVNULL)

    def chiedi(self, metodo, percorso, dati=None, utente="akadmin", intestazioni=None):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=20)
        h = {"X-Authentik-Username": utente} if utente else {}
        if dati is not None:
            h.update({"Content-Type": "application/json", "X-Aprs2tak": "1"})
        h.update(intestazioni or {})
        c.request(metodo, percorso, body=json.dumps(dati).encode() if dati is not None else None, headers=h)
        r = c.getresponse()
        corpo = r.read()
        c.close()
        return r.status, (json.loads(corpo) if corpo[:1] == b"{" else corpo)

    def test_nello_stack(self):
        r = self.installa("--takit-stack", "--dominio", "prova.test", "--takit-radice", "/opt/takit-stack",
                          "--takit-impianto", "/etc/takit-stack/impianto.json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nello stack takit", r.stdout)
        self.assertIn("aspetto della console copiato (1 caratteri)", r.stdout)
        piattaforma = comune.leggi_json(self.radice + "/etc/aprs2tak/piattaforma.json")
        self.assertEqual((piattaforma["modo"], piattaforma["porta"], piattaforma["tak"]["nome"]),
                         ("takit-stack", 19560, "takserver.prova.test"))
        # niente password della pagina nello stack, e da solo non ci si reinstalla sopra
        self.assertNotIn("impronta", json.dumps(comune.leggi_json(self.radice + "/var/lib/aprs2tak/impostazioni.json")))
        r = self.installa("--password-da-ingresso")
        self.assertEqual(r.returncode, 1)
        self.assertIn("si installa e si aggiorna dalla console", r.stdout)
        # per la prova: pagina e TAK Server finto su porte libere
        self.porta = comune.porta_libera()
        piattaforma.update(porta=self.porta, tak={"indirizzo": "127.0.0.1", "porta": self.tak.porta,
                                                  "nome": "takserver.prova.test"})
        comune.scrivi_json(self.radice + "/etc/aprs2tak/piattaforma.json", piattaforma)
        servizio = subprocess.Popen([sys.executable, "-I", self.radice + "/opt/aprs2tak/aprs2tak.py", "servizio"],
                                    env=self.ambiente, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: servizio.poll() is None and (servizio.send_signal(signal.SIGTERM), servizio.wait(10)))
        self.assertTrue(comune.attendi(lambda: self._risponde(), 15))

        # il login dello stack dice chi e' entrato; senza, niente
        codice, corpo = self.chiedi("GET", "/api/stato", utente="")
        self.assertEqual((codice, corpo["accesso"]), (401, False))
        self.assertEqual(self.chiedi("POST", "/api/accesso", {"password": "x"}, utente="")[0], 401)
        codice, d = self.chiedi("GET", "/api/stato")
        self.assertEqual((codice, d["utente"], d["modo"]), (200, "akadmin", "takit-stack"))
        self.assertEqual(d["tak"], {"server": "takserver.prova.test", "porta": self.tak.porta, "modificabile": False})
        # da solo ci sono; nello stack no: certificati, TAK Server, posta e password le gestisce lo stack
        for percorso in ("/api/certificato", "/api/tak", "/api/posta", "/api/password"):
            self.assertEqual(self.chiedi("POST", percorso, {})[0], 404, percorso)
        # l'aspetto della console
        codice, css = self.chiedi("GET", "/aspetto.css")
        self.assertIn(b"--accento:#ff7a1a", css)
        self.assertIn(b'src:url("/caratteri/Prova-wght.woff2")', css)
        self.assertEqual(self.chiedi("GET", "/caratteri/Prova-wght.woff2")[1], b"wOF2-finto")
        self.assertEqual(self.chiedi("GET", "/icona.svg")[1], b'<svg xmlns="http://www.w3.org/2000/svg"/>')

        # i canali li copia l'amministratore del server dalla console, quando la pagina li chiede
        self.assertEqual(self.chiedi("POST", "/api/canali", {})[0], 200)
        self.assertEqual(self.lancia("lavora")[0], 0)
        self.assertEqual(self.chiedi("GET", "/api/stato")[1]["canali"], ["APRS ARI", "Squadra"])

        # un'organizzazione nuova: la pagina chiede il certificato alla console, che lo crea e lo passa al programma
        codice, r = self.chiedi("POST", "/api/organizzazione", {"nome": "ARI RE", "canale": "APRS ARI",
                                                                 "nominativi": "IZ2ABC-9"})
        self.assertEqual(codice, 200, r)
        self.assertIn("la console sta preparando il certificato", r["messaggio"])
        self.ca.firma("aprs-ari-re")
        with open(self.ca.p("aprs-ari-re.zip"), "wb") as f:
            f.write(self.ca.pacchetto_dello_stack("aprs-ari-re"))
        d = self.chiedi("GET", "/api/stato")[1]
        self.assertEqual(d["lavori"][0]["esito"], "in_coda")
        self.assertIn("in preparazione nella console", json.dumps(d["problemi"]))
        codice, testo = self.lancia("lavora")
        self.assertEqual(codice, 0, testo)
        with open(self.radice + "/chiesti.txt") as f:
            chiesti = [json.loads(x) for x in f]
        self.assertEqual(chiesti[-1], ["chiedi", "--impianto", self.radice + "/etc/takit-stack/impianto.json",
                                       "--modulo", "aprs", "--azione", "certificati", "--utente", "akadmin"])
        d = self.chiedi("GET", "/api/stato")[1]
        self.assertEqual((d["lavori"][0]["esito"], d["lavori"][0]["messaggio"]),
                         ("ok", "Certificati delle organizzazioni pronti: 1"))
        self.assertTrue(comune.attendi(lambda: self.tak.collegati == ["aprs-ari-re"], 15), self.tak.collegati)
        o = self.chiedi("GET", "/api/stato")[1]["organizzazioni"][0]
        self.assertEqual((o["certificato"]["programma"], o["certificato"]["canale"]), ("aprs-ari-re", "APRS ARI"))

        # aggiornamento nello stack: lo esegue la console
        with open(self.radice + "/var/lib/aprs2tak/coda/0123456789abcdef.json", "w") as f:
            json.dump({"id": "0123456789abcdef", "azione": "aggiorna", "versione": "9.9.9", "da": "akadmin"}, f)
        with open(self.radice + "/var/lib/aprs2tak/coda/rovinato.json", "w") as f:
            f.write("{non json")
        self.assertEqual(self.lancia("lavora")[0], 0)
        with open(self.radice + "/chiesti.txt") as f:
            chiesti = [json.loads(x) for x in f][-2:]
        self.assertEqual([c[4] for c in chiesti], ["sistema", "aprs"])
        self.assertEqual([c[6] for c in chiesti], ["aggiornamenti", "sistema-aggiorna"])
        self.assertEqual(os.listdir(self.radice + "/var/lib/aprs2tak/coda"), [], "anche il file rovinato e' tolto")
        servizio.send_signal(signal.SIGTERM)
        self.assertEqual(servizio.wait(15), 0)

    def _risponde(self):
        try:
            return self.chiedi("GET", "/api/salute")[0] == 200
        except OSError:
            return False

    def test_stack_non_trovato(self):
        r = self.installa("--takit-stack", "--dominio", "prova.test", "--takit-radice", "/opt/altro",
                          "--takit-impianto", "/etc/takit-stack/impianto.json")
        self.assertEqual(r.returncode, 1)
        self.assertIn("stack takit non trovato", r.stdout)
        r = self.installa("--takit-stack", "--dominio", "senza-punto", "--takit-radice", "/opt/takit-stack",
                          "--takit-impianto", "/etc/takit-stack/impianto.json")
        self.assertIn("serve --dominio", r.stdout)


if __name__ == "__main__":
    unittest.main()

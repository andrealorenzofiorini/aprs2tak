"""Il programma da solo, da capo a fondo: installazione in una radice di prova, pagina in https con la password,
organizzazioni e certificati dalla pagina, APRS-IS e TAK Server finti, smistamento per organizzazione e zona."""
import base64
import http.client
import json
import os
import signal
import ssl
import subprocess
import sys
import time
import unittest
import xml.etree.ElementTree as ET

import comune

PASSWORD = "Prova-Lunga-Abbastanza-42"


class Pagina:
    """Un browser minimo: tiene il cookie e manda le intestazioni che vuole la pagina."""

    def __init__(self, porta):
        self.porta, self.cookie = porta, ""
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def chiedi(self, metodo, percorso, dati=None, intestazioni=None, json_valido=True):
        c = http.client.HTTPSConnection("127.0.0.1", self.porta, context=self.ctx, timeout=20)
        h = {"Host": f"127.0.0.1:{self.porta}"}
        if self.cookie:
            h["Cookie"] = self.cookie
        corpo = None
        if dati is not None:
            corpo = json.dumps(dati).encode()
            h.update({"Content-Type": "application/json", "X-Aprs2tak": "1"})
        h.update(intestazioni or {})
        c.request(metodo, percorso, body=corpo, headers=h)
        r = c.getresponse()
        testo = r.read()
        nuovo = r.getheader("Set-Cookie") or ""
        if nuovo.startswith("aprs2tak_sessione="):
            self.cookie = nuovo.split(";")[0]
        intest = dict(r.getheaders())
        c.close()
        return r.status, (json.loads(testo) if json_valido and testo[:1] in (b"{", b"[") else testo), intest


class DaSolo(unittest.TestCase):
    def setUp(self):
        self.radice = comune.radice_di_prova(self)
        self.ambiente = dict(os.environ, APRS2TAK_RADICE_DI_PROVA=self.radice,
                             APRS2TAK_GITHUB_DI_PROVA="http://127.0.0.1:9")
        self.ca = comune.Autorita(os.path.join(self.radice, "ca"))
        self.ca.firma("aprs-ari")
        self.ca.firma("aprs-pc")
        self.aprsis = comune.AprsIsFinto()
        self.addCleanup(self.aprsis.ferma)
        self.tak = comune.TakFinto(self.ca)
        self.addCleanup(self.tak.ferma)
        self.porta = comune.porta_libera()

    def lancia(self, *argomenti, ingresso=None):
        r = subprocess.run([sys.executable, "-I", self.radice + "/opt/aprs2tak/aprs2tak.py", *argomenti], input=ingresso,
                           capture_output=True, text=True, env=self.ambiente, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def installa(self):
        r = subprocess.run([sys.executable, "-I", comune.programma(), "installa", "--porta", str(self.porta),
                            "--password-da-ingresso"], input=PASSWORD + "\n", capture_output=True, text=True,
                           env=self.ambiente, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def avvia(self):
        self.servizio = subprocess.Popen([sys.executable, "-I", self.radice + "/opt/aprs2tak/aprs2tak.py", "servizio"],
                                         env=self.ambiente, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        def ferma():
            if self.servizio.poll() is None:
                self.servizio.send_signal(signal.SIGTERM)
                try:
                    self.servizio.wait(10)
                except subprocess.TimeoutExpired:
                    self.servizio.kill()
        self.addCleanup(ferma)
        pagina = Pagina(self.porta)

        def risponde():
            try:
                return pagina.chiedi("GET", "/api/salute")[0] == 200
            except OSError:
                return False
        self.assertTrue(comune.attendi(risponde, 15), "la pagina non risponde")
        return pagina

    def test_da_capo_a_fondo(self):
        uscita = self.installa()
        self.assertIn("✔ aprs2tak", uscita)
        self.assertIn(f":{self.porta}/", uscita)
        piattaforma = json.load(open(self.radice + "/etc/aprs2tak/piattaforma.json"))
        self.assertEqual((piattaforma["modo"], piattaforma["https"], piattaforma["porta"]), ("solo", True, self.porta))
        for unita in ("aprs2tak.service", "aprs2tak-lavori.path", "aprs2tak-lavori.service"):
            self.assertTrue(os.path.isfile(self.radice + "/etc/systemd/system/" + unita))
        p = self.avvia()

        # senza accesso: niente stato; la pagina e i suoi file si', con le regole di sicurezza
        codice, corpo, intest = p.chiedi("GET", "/api/stato")
        self.assertEqual((codice, corpo.get("accesso")), (401, True))
        codice, html, intest = p.chiedi("GET", "/", json_valido=False)
        self.assertEqual(codice, 200)
        self.assertIn(b"<title>APRS</title>", html)
        self.assertIn("default-src 'none'", intest["Content-Security-Policy"])
        self.assertIn("max-age", intest["Strict-Transport-Security"])
        self.assertEqual(p.chiedi("GET", "/pagina.js", json_valido=False)[0], 200)
        self.assertEqual(p.chiedi("GET", "/../etc/passwd", json_valido=False)[0], 404)

        # accesso: password sbagliata, poi giusta; il cookie e' protetto
        self.assertEqual(p.chiedi("POST", "/api/accesso", {"password": "sbagliata"})[0], 403)
        codice, _, intest = p.chiedi("POST", "/api/accesso", {"password": PASSWORD})
        self.assertEqual(codice, 200)
        self.assertIn("HttpOnly", intest["Set-Cookie"])
        self.assertIn("SameSite=Strict", intest["Set-Cookie"])
        self.assertIn("Secure", intest["Set-Cookie"])

        # una richiesta senza l'intestazione della pagina, o da un'altra pagina, non passa
        self.assertEqual(p.chiedi("POST", "/api/aprsis", {"server": "x"}, {"X-Aprs2tak": "0"})[0], 400)
        self.assertEqual(p.chiedi("POST", "/api/aprsis", {"server": "x"}, {"Origin": "https://altro.example"})[0], 400)

        self.assertEqual(p.chiedi("POST", "/api/aprsis", {"server": "127.0.0.1", "porta": self.aprsis.porta,
                                                          "nominativo": "PROVA"})[0], 200)
        self.assertEqual(p.chiedi("POST", "/api/tak", {"server": "127.0.0.1", "porta": self.tak.porta})[0], 200)
        codice, r, _ = p.chiedi("POST", "/api/organizzazione", {"nome": "ARI RE Varese", "canale": "APRS ARI",
                                                                  "nominativi": "IZ2ABC-9 Rossi\nIZ2XYZ*"})
        self.assertEqual(codice, 200, r)
        self.assertIn("caricare il suo certificato", r["messaggio"])
        codice, r, _ = p.chiedi("POST", "/api/organizzazione", {"nome": "Protezione civile", "canale": "APRS PC",
                                                                  "nominativi": "IZ2ABC-9\nIU2PCV-1",
                                                                  "zona": {"lat": 45.82, "lon": 8.83, "raggio_km": 30}})
        self.assertEqual(codice, 200, r)
        codice, r, _ = p.chiedi("POST", "/api/organizzazione", {"nome": "Errata", "canale": "A", "nominativi": "IZ2*"})
        self.assertEqual(codice, 400)
        self.assertIn("almeno 4 caratteri", r["errore"])

        # certificati dalla pagina: un pacchetto dello stack e un .p12
        codice, r, _ = p.chiedi("POST", "/api/certificato", {"id": "ari-re-varese", "nome_file": "aprs-ari.zip",
                                                               "file": base64.b64encode(self.ca.pacchetto_dello_stack("aprs-ari")).decode()})
        self.assertEqual(codice, 200, r)
        self.assertIn("aprs-ari", r["messaggio"])
        codice, r, _ = p.chiedi("POST", "/api/certificato", {"id": "protezione-civile", "nome_file": "pc.p12",
                                                               "file": base64.b64encode(self.ca.p12("aprs-pc", "segreta")).decode(),
                                                               "password": "segreta"})
        self.assertEqual(codice, 200, r)

        # APRS-IS: accesso in sola lettura con il filtro dei nominativi; TAK: un collegamento per organizzazione
        self.assertTrue(comune.attendi(lambda: any("filter" in a for a in self.aprsis.accessi), 15), self.aprsis.accessi)
        accesso = [a for a in self.aprsis.accessi if "filter" in a][-1]
        self.assertEqual(accesso, "user PROVA pass -1 vers aprs2tak 1.0.0 filter b/IU2PCV-1/IZ2ABC-9/IZ2XYZ*")
        self.assertTrue(comune.attendi(lambda: sorted(self.tak.collegati) == ["aprs-ari", "aprs-pc"], 15), self.tak.collegati)
        time.sleep(0.3)

        self.aprsis.manda(
            "IZ2ABC-9>APRS,TCPIP*,qAC,T2PROVA:!4549.24N/00849.51E>088/036 in zona",       # tutte e due
            "IZ2XYZ-5>APRS,TCPIP*:=4549.30N/00849.60E[",                                  # solo ARI (asterisco)
            "IU2PCV-1>APRS,TCPIP*:!4612.00N/00912.00E-fuori zona",                          # PC, ma fuori zona
            "IZ9NON-1>APRS,TCPIP*:!4549.24N/00849.51E-non in elenco",                        # nessuno
            "IZ2ABC-9>APRS,TCPIP*,qAC,T2PROVA:!4549.24N/00849.51E>088/036 in zona",       # doppione: nessuno
        )
        self.assertTrue(comune.attendi(lambda: len(self.tak.di("aprs-ari")) >= 2 and len(self.tak.di("aprs-pc")) >= 1, 10))
        time.sleep(0.5)
        ari = [ET.fromstring(e) for e in self.tak.di("aprs-ari")]
        pc = [ET.fromstring(e) for e in self.tak.di("aprs-pc")]
        self.assertEqual(sorted(e.get("uid") for e in ari), ["APRS.IZ2ABC-9", "APRS.IZ2XYZ-5"])
        self.assertEqual([e.get("uid") for e in pc], ["APRS.IZ2ABC-9"])
        rossi = next(e for e in ari if e.get("uid") == "APRS.IZ2ABC-9")
        self.assertEqual(rossi.find("detail/contact").get("callsign"), "Rossi (IZ2ABC-9)")
        self.assertIn("APRS, ARI RE Varese", rossi.find("detail/remarks").text)
        self.assertEqual(pc[0].find("detail/contact").get("callsign"), "IZ2ABC-9")

        # lo stato, nella pagina e dal terminale
        def stato():
            return p.chiedi("GET", "/api/stato")[1]
        self.assertTrue(comune.attendi(lambda: stato()["generale"]["tipo"] == "ok", 10), stato()["problemi"])
        d = stato()
        organizzazioni = {o["id"]: o for o in d["organizzazioni"]}
        sentite_pc = {s["nominativo"]: s for s in organizzazioni["protezione-civile"]["sentite"]}
        self.assertTrue(sentite_pc["IU2PCV-1"]["fuori_zona"])
        self.assertFalse(sentite_pc["IU2PCV-1"]["inviata"])
        self.assertTrue(sentite_pc["IZ2ABC-9"]["inviata"])
        self.assertEqual(organizzazioni["ari-re-varese"]["collegamento"]["inviati"], 2)
        self.assertNotIn("posta", json.dumps(d["organizzazioni"]))
        self.assertTrue(comune.attendi(lambda: os.path.isfile(self.radice + "/var/lib/aprs2tak/stato.json"), 10))
        time.sleep(5.5)
        codice, testo = self.lancia("stato")
        self.assertEqual(codice, 0, testo)
        self.assertIn("ARI RE Varese (canale \"APRS ARI\")", testo)
        self.assertIn("✔ Funziona: 2 organizzazioni", testo)
        self.assertEqual(self.lancia("controlla")[0], 0)

        # rimuovere un'organizzazione chiude il suo collegamento e cancella il certificato
        codice, r, _ = p.chiedi("POST", "/api/organizzazione/rimuovi", {"id": "protezione-civile"})
        self.assertEqual(codice, 200, r)
        self.assertTrue(comune.attendi(lambda: self.tak.collegati == ["aprs-ari"], 10), self.tak.collegati)
        self.assertFalse(os.path.exists(self.radice + "/var/lib/aprs2tak/certificati/protezione-civile"))
        self.assertTrue(comune.attendi(lambda: any(a.endswith("filter b/IZ2ABC-9/IZ2XYZ*") for a in self.aprsis.accessi), 15))

        # troppi tentativi sbagliati: pausa
        p2 = Pagina(self.porta)
        for _ in range(5):
            p2.chiedi("POST", "/api/accesso", {"password": "no"})
        self.assertEqual(p2.chiedi("POST", "/api/accesso", {"password": PASSWORD})[0], 429)

        # cambio della password: le altre sessioni si chiudono
        codice, r, _ = p.chiedi("POST", "/api/password", {"attuale": PASSWORD, "nuova": "Nuova-Chiave-Di-Prova-7"})
        self.assertEqual(codice, 200, r)
        self.assertEqual(p.chiedi("GET", "/api/stato")[0], 200)

        self.servizio.send_signal(signal.SIGTERM)
        self.assertEqual(self.servizio.wait(15), 0)

    def test_il_terminale_e_il_servizio_si_parlano(self):
        self.installa()
        codice, testo = self.lancia("organizzazione", "aggiungi", "--nome", "Squadra", "--canale", "APRS Squadra",
                                    "--nominativi", "IZ2ABC-9,IU2XYZ*")
        self.assertEqual(codice, 0, testo)
        self.assertIn("aggiunta (codice squadra): 2 nominativi", testo)
        pacchetto = os.path.join(self.radice, "pacchetto.zip")
        with open(pacchetto, "wb") as f:
            f.write(self.ca.pacchetto_dello_stack("aprs-ari", server="127.0.0.1"))
        codice, testo = self.lancia("certificato", "squadra", "--pacchetto", pacchetto)
        self.assertEqual(codice, 0, testo)
        with open(self.radice + "/var/lib/aprs2tak/impostazioni.json") as f:
            d = json.load(f)
        d["aprsis"].update(server="127.0.0.1", porta=self.aprsis.porta)
        d["tak"] = {"server": "127.0.0.1", "porta": self.tak.porta}
        with open(self.radice + "/var/lib/aprs2tak/impostazioni.json", "w") as f:
            json.dump(d, f)
        self.avvia()
        self.assertTrue(comune.attendi(lambda: self.tak.collegati == ["aprs-ari"], 15))
        # un'organizzazione cambiata dal terminale, a servizio acceso: il servizio se ne accorge
        codice, testo = self.lancia("organizzazione", "cambia", "squadra", "--nominativi", "IK2AAA-1")
        self.assertEqual(codice, 0, testo)
        self.assertTrue(comune.attendi(lambda: any(a.endswith("filter b/IK2AAA-1") for a in self.aprsis.accessi), 15),
                        self.aprsis.accessi)
        codice, testo = self.lancia("elenco")
        self.assertIn("IK2AAA-1", testo)
        codice, testo = self.lancia("elenco", "--per-i-certificati")
        self.assertEqual(testo.split("\t")[:2], ["squadra", "APRS Squadra"])
        # esporta e rimetti
        archivio = os.path.join(self.radice, "copia.tar")
        self.assertEqual(self.lancia("esporta", archivio)[0], 0)
        self.assertEqual(self.lancia("organizzazione", "rimuovi", "squadra")[0], 0)
        codice, testo = self.lancia("rimetti", archivio)
        self.assertEqual(codice, 0, testo)
        self.assertIn("1 organizzazioni", testo)
        self.assertTrue(os.path.isfile(self.radice + "/var/lib/aprs2tak/certificati/squadra/chiave.pem"))


if __name__ == "__main__":
    unittest.main()

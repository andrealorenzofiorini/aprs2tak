"""La pagina in un browser vero (Chrome con Playwright), se c'e': accesso, organizzazione aggiunta dalla finestra,
certificato caricato, nessun errore nella console del browser, niente che esce dallo schermo di un telefono.
Senza Playwright o senza Chrome la prova si salta (su GitHub gira con quello che c'e')."""
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest

import comune

try:
    from playwright.sync_api import sync_playwright
except ImportError:          # pragma: no cover
    sync_playwright = None

CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
PASSWORD = "Prova-Browser-Lunga-31"
FOTO = os.environ.get("APRS2TAK_FOTO", "")      # una cartella: ci finiscono le immagini della pagina, per guardarle


@unittest.skipUnless(sync_playwright and CHROME, "Playwright o Chrome non disponibili")
class NelBrowser(unittest.TestCase):
    def setUp(self):
        self.radice = comune.radice_di_prova(self)
        self.ambiente = dict(os.environ, APRS2TAK_RADICE_DI_PROVA=self.radice, APRS2TAK_GITHUB_DI_PROVA="http://127.0.0.1:9")
        self.ca = comune.Autorita(os.path.join(self.radice, "ca"))
        self.ca.firma("aprs-squadra")
        self.porta = comune.porta_libera()
        r = subprocess.run([sys.executable, "-I", comune.programma(), "installa", "--porta", str(self.porta),
                            "--password-da-ingresso"], input=PASSWORD + "\n", capture_output=True, text=True,
                           env=self.ambiente, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.aprsis = comune.AprsIsFinto()
        self.addCleanup(self.aprsis.ferma)
        d = comune.leggi_json(self.radice + "/var/lib/aprs2tak/impostazioni.json")
        d["aprsis"].update(server="127.0.0.1", porta=self.aprsis.porta)
        comune.scrivi_json(self.radice + "/var/lib/aprs2tak/impostazioni.json", d)
        self.servizio = subprocess.Popen([sys.executable, "-I", self.radice + "/opt/aprs2tak/aprs2tak.py", "servizio"],
                                         env=self.ambiente, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: self.servizio.poll() is None and (self.servizio.send_signal(signal.SIGTERM), self.servizio.wait(10)))
        time.sleep(1.0)

    def foto(self, pagina, nome):
        if FOTO:
            os.makedirs(FOTO, exist_ok=True)
            pagina.screenshot(path=os.path.join(FOTO, nome), full_page=True)

    def test_da_solo_nel_browser(self):
        errori = []
        pacchetto = os.path.join(self.radice, "aprs-squadra.zip")
        with open(pacchetto, "wb") as f:
            f.write(self.ca.pacchetto_dello_stack("aprs-squadra", server="tak.prova.test"))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            contesto = browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 900})
            p = contesto.new_page()
            # le risposte 4xx previste (password sbagliata, elenco non valido) il browser le scrive comunque
            p.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource")
                 and errori.append(m.text))
            p.on("pageerror", lambda e: errori.append(str(e)))
            p.goto(f"https://127.0.0.1:{self.porta}/")
            p.wait_for_selector("#accesso:not([hidden])")
            self.foto(p, "1-accesso.png")
            p.fill("#password-accesso", "sbagliata-ma-lunga")
            p.click("#modulo-accesso button[type=submit]")
            p.wait_for_selector("#errore-accesso:has-text('Password non corretta')")
            p.fill("#password-accesso", PASSWORD)
            p.click("#modulo-accesso button[type=submit]")
            p.wait_for_selector("#principale:not([hidden])")
            p.wait_for_selector(".vuoto")
            self.foto(p, "2-vuota.png")

            p.click("#aggiungi")
            p.wait_for_selector("#finestra-organizzazione[open]")
            p.fill("#modulo-organizzazione input[name=nome]", "ARI RE Varese")
            p.fill("#canale-scritto", "APRS ARI")
            p.fill("#nominativi", "IZ2ABC-9 Mario Rossi\nIZ2XYZ*")
            p.fill("input[name=zona_lat]", "45.82")
            p.fill("input[name=zona_lon]", "8.83")
            p.fill("input[name=zona_raggio]", "60")
            self.foto(p, "3-finestra.png")
            p.click("#modulo-organizzazione button[type=submit]")
            p.wait_for_selector("#finestra-organizzazione", state="hidden")
            p.wait_for_selector(".organizzazione h3:has-text('ARI RE Varese')")
            self.assertIn("Da caricare", p.inner_text(".organizzazione"))

            # un elenco sbagliato: l'errore resta nella finestra
            p.click("#aggiungi")
            p.fill("#modulo-organizzazione input[name=nome]", "Altra")
            p.fill("#canale-scritto", "A")
            p.fill("#nominativi", "IZ2*")
            p.click("#modulo-organizzazione button[type=submit]")
            p.wait_for_selector("#errore-organizzazione:has-text('almeno 4 caratteri')")
            p.click("#finestra-organizzazione .annulla")

            p.click(".organizzazione button:has-text('Carica il certificato')")
            p.wait_for_selector("#finestra-certificato[open]")
            p.set_input_files("#modulo-certificato input[type=file]", pacchetto)
            p.click("#modulo-certificato button[type=submit]")
            p.wait_for_selector("#finestra-certificato", state="hidden")
            p.wait_for_selector(".organizzazione:has-text('aprs-squadra')")
            p.wait_for_selector("#messaggio:has-text('caricato')")
            self.foto(p, "4-organizzazione.png")
            # il TAK Server del pacchetto e' diventato quello delle impostazioni
            p.click("summary:has-text('TAK Server')")
            self.assertEqual(p.input_value("#modulo-tak input[name=server]"), "tak.prova.test")

            # sul telefono niente esce dallo schermo
            telefono = browser.new_context(ignore_https_errors=True, viewport={"width": 390, "height": 844},
                                           is_mobile=True, has_touch=True)
            t = telefono.new_page()
            t.on("pageerror", lambda e: errori.append(str(e)))
            t.goto(f"https://127.0.0.1:{self.porta}/")
            t.fill("#password-accesso", PASSWORD)
            t.click("#modulo-accesso button[type=submit]")
            t.wait_for_selector(".organizzazione h3")
            larghezza = t.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(larghezza, 390)
            self.foto(t, "5-telefono.png")
            browser.close()
        self.assertEqual(errori, [])


if __name__ == "__main__":
    unittest.main()

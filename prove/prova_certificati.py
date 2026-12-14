"""Certificati delle organizzazioni: i pacchetti accettati, i controlli, dove finiscono i file."""
import os
import shutil
import tempfile
import unittest
import zipfile
import io

import comune

m = comune.modulo()


class Pacchetti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.mkdtemp(prefix="aprs2tak-ca-")
        cls.ca = comune.Autorita(cls.cartella)
        cls.ca.firma("aprs-ari")
        cls.altra = comune.Autorita(os.path.join(cls.cartella, "altra"), "altra")
        cls.altra.firma("estraneo")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cartella, ignore_errors=True)

    def controlla(self, p, server=""):
        self.assertEqual(p["nome"], "aprs-ari")
        self.assertIn("BEGIN CERTIFICATE", p["certificato"])
        self.assertIn("PRIVATE KEY", p["chiave"])
        self.assertNotIn("ENCRYPTED", p["chiave"])
        self.assertIn("BEGIN CERTIFICATE", p["autorita"])
        self.assertGreater(p["scade"], m.adesso())
        self.assertRegex(p["impronta"], r"^[0-9a-f]{64}$")
        self.assertEqual(p["server"], server)

    def test_pacchetto_dello_stack(self):
        self.controlla(m.leggi_pacchetto("aprs.zip", self.ca.pacchetto_dello_stack("aprs-ari")), "takserver.prova.test")

    def test_p12_moderno_e_vecchio(self):
        self.controlla(m.leggi_pacchetto("c.p12", self.ca.p12("aprs-ari", "segreta1"), "segreta1"))
        self.controlla(m.leggi_pacchetto("c.p12", self.ca.p12("aprs-ari", "atakatak", legacy=True), "atakatak"))

    def test_pacchetto_dati_del_tak_server(self):
        self.controlla(m.leggi_pacchetto("prova.zip", self.ca.pacchetto_dati("aprs-ari", "atakatak"), "atakatak"),
                       "tak.prova.test")

    def test_pem_unico(self):
        with open(self.ca.p("aprs-ari.pem")) as c, open(self.ca.p("aprs-ari.key")) as k, open(self.ca.ca_crt) as a:
            tutto = (c.read() + k.read() + a.read()).encode()
        self.controlla(m.leggi_pacchetto("tutto.pem", tutto))

    def test_errori(self):
        with self.assertRaisesRegex(m.Errore, "password non apre"):
            m.leggi_pacchetto("c.p12", self.ca.p12("aprs-ari", "giusta"), "sbagliata")
        with self.assertRaisesRegex(m.Errore, "manca l'autorità"):
            m.leggi_pacchetto("c.p12", self.ca.p12("aprs-ari", "x", con_autorita=False), "x")
        with open(self.ca.p("aprs-ari.pem")) as c, open(self.altra.p("estraneo.key")) as k, open(self.ca.ca_crt) as a:
            sbagliato = (c.read() + k.read() + a.read()).encode()
        with self.assertRaisesRegex(m.Errore, "non c'è il certificato che corrisponde"):
            m.leggi_pacchetto("x.pem", sbagliato)
        with self.assertRaisesRegex(m.Errore, "non c'è la chiave"):
            with open(self.ca.ca_crt, "rb") as f:
                m.leggi_pacchetto("ca.pem", f.read())
        with self.assertRaisesRegex(m.Errore, "non si apre"):
            m.leggi_pacchetto("x.zip", b"PK\x03\x04rovinato")
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for nome, chiave in (("a.key", self.ca.p("aprs-ari.key")), ("b.key", self.altra.p("estraneo.key"))):
                with open(chiave) as f:
                    z.writestr(nome, f.read())
        with self.assertRaisesRegex(m.Errore, "più chiavi"):
            m.leggi_pacchetto("x.zip", b.getvalue())

    def test_scaduto(self):
        vero = m.adesso
        m.adesso = lambda: vero() + 3650 * 86400        # tra dieci anni il certificato di prova e' scaduto
        self.addCleanup(setattr, m, "adesso", vero)
        with self.assertRaisesRegex(m.Errore, "scaduto"):
            m.leggi_pacchetto("aprs.zip", self.ca.pacchetto_dello_stack("aprs-ari"))

    def test_salvati_dove_li_legge_il_servizio(self):
        r = comune.radice_di_prova(self)
        mm = comune.modulo(r)
        self.addCleanup(comune.modulo, "")
        p = mm.leggi_pacchetto("aprs.zip", self.ca.pacchetto_dello_stack("aprs-ari"))
        mm.salva_certificato("ari", p)
        file = mm.file_del_certificato("ari")
        self.assertIsNotNone(file)
        for f in file:
            self.assertEqual(oct(os.stat(f).st_mode & 0o777), "0o600")
        ctx = mm.contesto_tak(*file)
        self.assertIsNotNone(ctx)
        mm.rimuovi_certificato("ari")
        self.assertIsNone(mm.file_del_certificato("ari"))
        with self.assertRaises(mm.Errore):
            mm.salva_certificato("../fuori", p)


if __name__ == "__main__":
    unittest.main()

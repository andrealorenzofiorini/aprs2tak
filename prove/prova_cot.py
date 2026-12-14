"""Gli eventi per il TAK Server."""
import unittest
import xml.etree.ElementTree as ET

import comune

m = comune.modulo()


def evento(riga, nome="", tipo="simbolo", durata=900, quando=1765600000.0, org="ARI RE Varese"):
    p = m.leggi_riga(riga)
    return ET.fromstring(m.evento_cot(p, nome, org, tipo, durata, quando)), p


class Eventi(unittest.TestCase):
    def test_posizione(self):
        e, _ = evento("IZ2ABC-9>APRS:!4549.24N/00849.51E>088/036/A=001234 in viaggio", nome="Rossi")
        self.assertEqual(e.get("uid"), "APRS.IZ2ABC-9")
        self.assertEqual(e.get("type"), "a-f-G-E-V-C")
        self.assertEqual(e.get("how"), "m-g")
        self.assertEqual(e.get("time"), "2025-12-13T04:26:40.000Z")
        self.assertEqual(e.get("stale"), "2025-12-13T04:41:40.000Z")
        pt = e.find("point")
        self.assertAlmostEqual(float(pt.get("lat")), 45.820667, places=5)
        self.assertAlmostEqual(float(pt.get("hae")), 376.1, places=1)
        self.assertEqual(e.find("detail/contact").get("callsign"), "Rossi (IZ2ABC-9)")
        t = e.find("detail/track")
        self.assertEqual(t.get("course"), "88.0")
        self.assertAlmostEqual(float(t.get("speed")), 36 * 0.514444, places=2)
        self.assertEqual(e.find("detail/remarks").text, "in viaggio · APRS, ARI RE Varese")

    def test_tipi(self):
        self.assertEqual(evento("A>APRS:!4549.24N/00849.51E[")[0].get("type"), "a-f-G-U-C-I")
        self.assertEqual(evento("A>APRS:!4549.24N/00849.51E-")[0].get("type"), "a-f-G-I")
        self.assertEqual(evento("A>APRS:!4549.24N/00849.51EX")[0].get("type"), "a-f-A-C-H")
        self.assertEqual(evento("A>APRS:!4549.24N/00849.51E?")[0].get("type"), "a-f-G-U-C")
        self.assertEqual(evento("A>APRS:!4549.24N\\00849.51E>")[0].get("type"), "a-f-G-E-V-C")
        self.assertEqual(evento("A>APRS:!4549.24N/00849.51E>", tipo="persona")[0].get("type"), "a-f-G-U-C-I")
        self.assertEqual(evento("A>APRS:!4549.24N/00849.51E>", tipo="generico")[0].get("type"), "a-f-G")

    def test_senza_altitudine_ne_velocita(self):
        e, _ = evento("A>APRS:!4549.24N/00849.51E-casa")
        self.assertEqual(e.find("point").get("hae"), "9999999.0")
        self.assertIsNone(e.find("detail/track"))
        self.assertEqual(e.find("detail/contact").get("callsign"), "A")

    def test_oggetto_cancellato_scade_subito(self):
        e, _ = evento("IZ2ABC>APRS:;PCA      _092345z4549.24N/00849.51E;")
        self.assertEqual(e.get("uid"), "APRS.IZ2ABC.PCA")
        self.assertEqual(e.get("time"), e.get("stale"))
        self.assertEqual(e.find("detail/contact").get("callsign"), "PCA (IZ2ABC)")

    def test_emergenza_e_testo_sicuro(self):
        e, _ = evento('N0CALL>332UVT:`(_fn"Oj/<b>&"x"')
        self.assertTrue(e.find("detail/remarks").text.startswith("EMERGENZA"))
        self.assertIn('<b>&"x"', e.find("detail/remarks").text)

    def test_posizione_approssimata(self):
        e, _ = evento("A>APRS:!4549.  N/00849.  E-")
        self.assertEqual(e.find("point").get("ce"), "1000.0")

    def test_ping(self):
        e = ET.fromstring(m.evento_ping("aprs2tak-ari", 1765600000.0))
        self.assertEqual(e.get("type"), "t-x-c-t")


if __name__ == "__main__":
    unittest.main()

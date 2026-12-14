"""Lettura dei pacchetti APRS: i formati di posizione, con esempi del documento ufficiale (APRS 1.0.1) e casi limite."""
import unittest

import comune

m = comune.modulo()


def leggi(riga):
    return m.leggi_riga(riga)


class PosizioniNonCompresse(unittest.TestCase):
    def test_esempio_del_documento(self):
        p = leggi("IZ2ABC-9>APRS,TCPIP*,qAC,T2ITALY:!4903.50N/07201.75W-Test 001234")
        self.assertEqual((p.tipo, p.formato, p.tabella, p.simbolo), ("posizione", "non compressa", "/", "-"))
        self.assertAlmostEqual(p.lat, 49.058333, places=5)
        self.assertAlmostEqual(p.lon, -72.029167, places=5)
        self.assertEqual(p.commento, "Test 001234")
        self.assertEqual(p.sorgente, "IZ2ABC-9")

    def test_rotta_velocita_e_altitudine(self):
        p = leggi("IZ2ABC-9>APRS:!4903.50N/07201.75W>088/036/A=001234 in viaggio")
        self.assertEqual((p.corso, p.velocita), (88, 36.0))
        self.assertAlmostEqual(p.altitudine, 376.1, places=1)
        self.assertEqual(p.commento, "in viaggio")

    def test_con_l_ora_e_sud_est(self):
        p = leggi("IZ2ABC-9>APRS:@092345z3352.05S/15112.20E>")
        self.assertAlmostEqual(p.lat, -33.8675, places=4)
        self.assertAlmostEqual(p.lon, 151.2033, places=4)
        p = leggi("IZ2ABC-9>APRS:/092345h4903.50N\\07201.75W#")
        self.assertEqual((p.tabella, p.simbolo), ("\\", "#"))

    def test_posizione_approssimata(self):
        p = leggi("IZ2ABC>APRS:!4903.5 N/07201.7 W-ambiguo")
        self.assertEqual(p.ambiguita, 1)
        self.assertAlmostEqual(p.lat, 49 + 3.55 / 60, places=5)
        p = leggi("IZ2ABC>APRS:!49  .  N/072  .  W-")
        self.assertEqual(p.ambiguita, 4)
        self.assertAlmostEqual(p.lat, 49.5, places=5)
        # uno spazio prima di una cifra non e' una posizione approssimata: e' un pacchetto rovinato
        self.assertEqual(leggi("IZ2ABC>APRS:!49 3.50N/07201.75W-").tipo, "")

    def test_dao_aggiunge_precisione(self):
        p = leggi("IZ2ABC>APRS:!4903.50N/07201.75W-prova !W12!")
        self.assertAlmostEqual(p.lat, 49 + 3.50 / 60 + 0.001 / 60, places=9)
        self.assertAlmostEqual(p.lon, -(72 + 1.75 / 60 + 0.002 / 60), places=9)
        self.assertEqual(p.commento, "prova")

    def test_fuori_dal_mondo_e_rovinati(self):
        for riga in ("X>APRS:!9903.50N/07201.75W-", "X>APRS:!4963.50N/07201.75W-", "X>APRS:!4903.50N/18101.75W-",
                     "X>APRS:!4903.50N 07201.75W-", "X>APRS:@0923454903.50N/07201.75W-"):
            p = leggi(riga)
            self.assertEqual(p.tipo, "", riga)
            self.assertIsNone(p.lat, riga)


class PosizioniCompresse(unittest.TestCase):
    def test_esempio_del_documento(self):
        p = leggi("IZ2ABC>APRS:=/5L!!<*e7>7P[ commento")
        self.assertEqual(p.formato, "compressa")
        self.assertAlmostEqual(p.lat, 49.5, places=4)
        self.assertAlmostEqual(p.lon, -72.75, places=4)
        self.assertEqual((p.corso, p.velocita), (88, 36.2))
        self.assertEqual(p.commento, "commento")

    def test_altitudine_dal_gps(self):
        # T = "Q": dati dalla frase GGA, quindi cs e' l'altitudine: 1.002^(cs) piedi
        p = leggi("IZ2ABC>APRS:!/5L!!<*e7OS]Q")
        self.assertIsNone(p.corso)
        self.assertAlmostEqual(p.altitudine, round(1.002 ** ((ord("S") - 33) * 91 + ord("]") - 33) * 0.3048, 1), places=1)

    def test_sovrapposizione_numerica(self):
        p = leggi("IZ2ABC>APRS:!a5L!!<*e7#  T")
        self.assertEqual(p.tabella, "0")


class MicE(unittest.TestCase):
    def test_esempio_del_documento(self):
        # 33 25.64 N, 112 07.74 W, 20 nodi, rotta 251, jeep
        p = leggi('N0CALL>S32UVT:`(_fn"Oj/')
        self.assertEqual((p.formato, p.tabella, p.simbolo), ("Mic-E", "/", "j"))
        self.assertAlmostEqual(p.lat, 33 + 25.64 / 60, places=5)
        self.assertAlmostEqual(p.lon, -(112 + 7.74 / 60), places=5)
        self.assertEqual((p.velocita, p.corso), (20.0, 251))
        self.assertFalse(p.emergenza)

    def test_messaggio_di_emergenza(self):
        # tre cifre nei primi tre caratteri: messaggio 000, emergenza
        p = leggi('N0CALL>332UVT:`(_fn"Oj/')
        self.assertTrue(p.emergenza)
        self.assertEqual(p.stato, "EMERGENZA")

    def test_longitudine_sotto_i_dieci_gradi_e_altitudine(self):
        # 8 gradi: offset +100 (quinto carattere P-Z), byte 118+8 = 126
        info = "`" + chr(126) + chr(28 + 49) + chr(28 + 80) + chr(28 + 0) + chr(28 + 0) + chr(28 + 0) + ">/" + '"4T}Mobile'
        p = leggi("IZ2ABC-9>T5TQP1,WIDE1-1:" + info)
        self.assertAlmostEqual(p.lon, 8 + 49.80 / 60, places=5)
        self.assertAlmostEqual(p.lat, 45 + 41.01 / 60, places=5)
        self.assertEqual(p.altitudine, float(m.base91('"4T') - 10000))
        self.assertEqual(p.commento, "Mobile")

    def test_destinazione_non_valida(self):
        self.assertEqual(leggi('N0CALL>S32UV:`(_fn"Oj/').tipo, "")
        self.assertEqual(leggi('N0CALL>S32UAT:`(_fn"Oj/').tipo, "")


class AltriFormati(unittest.TestCase):
    def test_oggetto_vivo_e_cancellato(self):
        p = leggi("IZ2ABC>APRS:;LEADER   *092345z4903.50N/07201.75W>088/036")
        self.assertEqual((p.tipo, p.oggetto, p.vivo), ("oggetto", "LEADER", True))
        self.assertFalse(leggi("IZ2ABC>APRS:;LEADER   _092345z4903.50N/07201.75W>088/036").vivo)

    def test_elemento(self):
        p = leggi("IZ2ABC>APRS:)AID #2!4903.50N/07201.75WA")
        self.assertEqual((p.tipo, p.oggetto, p.vivo), ("oggetto", "AID #2", True))
        self.assertFalse(leggi("IZ2ABC>APRS:)AID #2_4903.50N/07201.75WA").vivo)

    def test_nmea(self):
        p = leggi("IZ2ABC>APRS:$GPRMC,063909,A,3349.4302,N,11700.3721,W,43.022,89.3,291099,13.6,E*52")
        self.assertAlmostEqual(p.lat, 33.823837, places=5)
        self.assertAlmostEqual(p.lon, -117.006202, places=5)
        self.assertEqual(p.corso, 89)
        p = leggi("IZ2ABC>APRS:$GPGGA,102705,5157.9762,N,00029.3256,W,1,04,2.0,75.7,M,47.6,M,,*62")
        self.assertEqual(p.altitudine, 75.7)
        self.assertEqual(leggi("IZ2ABC>APRS:$GPRMC,063909,V,3349.4302,N,11700.3721,W,0,0,291099,,*52").tipo, "")

    def test_stato(self):
        p = leggi("IZ2ABC>APRS:>092345zNet Control Center")
        self.assertEqual((p.tipo, p.stato), ("stato", "Net Control Center"))

    def test_di_terzi(self):
        p = leggi("IGATE>APRS:}IZ2XYZ-7>APRS,TCPIP,IGATE*:!4903.50N/07201.75W>")
        self.assertEqual((p.sorgente, p.via, p.tipo), ("IZ2XYZ-7", "IGATE", "posizione"))
        # una volta sola: dentro un pacchetto di terzi non se ne apre un altro
        self.assertEqual(leggi("A>APRS:}B>APRS:}C>APRS:!4903.50N/07201.75W>").tipo, "")

    def test_posizione_dopo_un_punto_esclamativo(self):
        p = leggi("IZ2ABC>APRS:TheNet X1J !4903.50N/07201.75W-")
        self.assertEqual(p.tipo, "posizione")

    def test_righe_che_non_sono_pacchetti(self):
        for riga in ("# aprsc 2.1.19", "", "xx", "senza due punti>APRS", ">APRS:!4903.50N/07201.75W-",
                     "NOME_TROPPO_LUNGO_DAVVERO>APRS:!4903.50N/07201.75W-", "IZ2ABC>APRS:" + "x" * 2000):
            self.assertIsNone(leggi(riga), riga)
        self.assertEqual(leggi("IZ2ABC>APRS::ABCDEF   :messaggio{1").tipo, "")
        self.assertEqual(leggi("IZ2ABC>APRS:!!0000003F00BD").tipo, "")

    def test_righe_non_utf8(self):
        self.assertEqual(m.decodifica_riga(b"IZ2ABC>APRS:!4903.50N/07201.75W-citt\xe0\r\n"),
                         "IZ2ABC>APRS:!4903.50N/07201.75W-citt\xe0")
        self.assertEqual(m.decodifica_riga("IZ2ABC>APRS:città".encode() + b"\r\n"), "IZ2ABC>APRS:città")

    def test_distanza(self):
        # Varese - Milano, circa 49 km
        self.assertAlmostEqual(m.distanza_km(45.8206, 8.8251, 45.4642, 9.1900), 49.0, delta=1.0)


if __name__ == "__main__":
    unittest.main()

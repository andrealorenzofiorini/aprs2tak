"""Elenchi dei nominativi, organizzazioni, filtri per APRS-IS."""
import unittest

import comune

m = comune.modulo()


class Elenchi(unittest.TestCase):
    def test_righe_con_nome_virgole_e_commenti(self):
        stazioni, difetti = m.leggi_elenco("iz2abc-9 Mario Rossi\n# commento\n\nIU2XYZ*, Squadra 2\nIK2DEF-7,IK2GHI\n")
        self.assertEqual(difetti, [])
        self.assertEqual(stazioni, [{"nominativo": "IZ2ABC-9", "nome": "Mario Rossi"},
                                    {"nominativo": "IU2XYZ*", "nome": "Squadra 2"},
                                    {"nominativo": "IK2DEF-7", "nome": ""}, {"nominativo": "IK2GHI", "nome": ""}])
        self.assertEqual(m.leggi_elenco(m.scrivi_elenco(stazioni))[0], stazioni)

    def test_difetti(self):
        _, difetti = m.leggi_elenco("IZ2*\nIZ2ABC-\nIZ2ABC-9\niz2abc-9\nIZ2ÀBC\nIZ2ABC-123")
        self.assertEqual(len(difetti), 5)
        self.assertIn("almeno 4 caratteri", difetti[0])
        self.assertIn("dopo il trattino", difetti[1])
        self.assertIn("scritto due volte", difetti[2])
        _, difetti = m.leggi_elenco("\n".join(f"IZ2A{i:03d}" for i in range(201)))
        self.assertIn("al massimo 200", difetti[-1])

    def test_rubrica(self):
        r = m.Rubrica([
            {"id": "ari", "attiva": True, "stazioni": [{"nominativo": "IZ2ABC*", "nome": "Squadra"},
                                                       {"nominativo": "IZ2ABC-9", "nome": "Rossi"}]},
            {"id": "pc", "attiva": True, "stazioni": [{"nominativo": "IZ2ABC-9", "nome": ""}]},
            {"id": "spenta", "attiva": False, "stazioni": [{"nominativo": "IZ2ABC-9", "nome": ""}]}])
        self.assertEqual(r.cerca("IZ2ABC-9"), {"ari": "Rossi", "pc": ""})
        self.assertEqual(r.cerca("IZ2ABC-7"), {"ari": "Squadra"})
        self.assertEqual(r.cerca("IZ2ABC"), {"ari": "Squadra"})
        self.assertEqual(r.cerca("IZ2ABD-9"), {})
        self.assertTrue(m.Rubrica([]).vuota())


class Filtri(unittest.TestCase):
    def org(self, *nominativi, attiva=True):
        return {"id": "x", "attiva": attiva, "stazioni": [{"nominativo": n, "nome": ""} for n in nominativi]}

    def test_l_asterisco_copre_gli_altri(self):
        orgs = [self.org("IZ2ABC*", "IZ2ABC-9", "IZ2ABCD*", "IZ2ABC"), self.org("IU2XYZ-7"), self.org("IK2ZZZ", attiva=False)]
        self.assertEqual(m.modelli_per_aprsis(orgs), ["IU2XYZ-7", "IZ2ABC*"])
        self.assertEqual(m.filtri_aprsis(orgs), (["b/IU2XYZ-7/IZ2ABC*"], []))

    def test_filtri_divisi_e_troppi(self):
        tanti = [f"IZ2A{i:03d}-{i % 15}" for i in range(150)]
        filtri, fuori = m.filtri_aprsis([self.org(*tanti)])
        self.assertTrue(all(len(f) <= m.FILTRO_MAX for f in filtri))
        self.assertEqual(sum(len(f[2:].split("/")) for f in filtri) + len(fuori), 150)
        self.assertLessEqual(len(filtri), m.COLLEGAMENTI_APRSIS_MAX)
        troppi = [f"IZ{i:04d}-{i % 15}" for i in range(400)]
        filtri, fuori = m.filtri_aprsis([self.org(*troppi)])
        self.assertEqual(len(filtri), m.COLLEGAMENTI_APRSIS_MAX)
        self.assertTrue(fuori)
        self.assertEqual(m.filtri_aprsis([]), ([], []))


class Organizzazioni(unittest.TestCase):
    def setUp(self):
        self.d = m.impostazioni_di_fabbrica()

    def test_aggiungi_cambia_rimuovi(self):
        o = m.aggiungi_organizzazione(self.d, {"nome": "ARI RE Varese", "canale": "APRS ARI RE",
                                               "nominativi": "IZ2ABC-9 Rossi", "zona": "45.82 8.83 60"})
        self.assertEqual(o["id"], "ari-re-varese")
        self.assertEqual(o["zona"], {"lat": 45.82, "lon": 8.83, "raggio_km": 60.0})
        self.assertEqual((o["tipo"], o["durata_min"], o["attiva"], o["oggetti"]), ("simbolo", 15, True, True))
        due = m.aggiungi_organizzazione(self.d, {"nome": "Città di Prova", "canale": "Prova", "nominativi": "IU2XYZ*"})
        self.assertEqual(due["id"], "citta-di-prova")
        m.cambia_organizzazione(self.d, "ari-re-varese", {"canale": "Altro", "nominativi": "IZ2ABC-7"})
        o = m.trova_organizzazione(self.d, "ARI RE VARESE")
        self.assertEqual((o["canale"], o["stazioni"]), ("Altro", [{"nominativo": "IZ2ABC-7", "nome": ""}]))
        self.assertEqual(o["zona"]["raggio_km"], 60.0, "cio' che non si cambia resta")
        m.rimuovi_organizzazione(self.d, "ari-re-varese")
        self.assertEqual([x["id"] for x in self.d["organizzazioni"]], ["citta-di-prova"])

    def test_controlli(self):
        casi = [({"canale": "A", "nominativi": "IZ2ABC"}, "Nome"),
                ({"nome": "X", "canale": "tak_à", "nominativi": "IZ2ABC"}, "Canale non valido"),
                ({"nome": "X", "canale": "A", "nominativi": ""}, "vuoto"),
                ({"nome": "X", "canale": "A", "nominativi": "IZ2_ABC"}, "non è un nominativo"),
                ({"nome": "X", "canale": "A", "nominativi": "IZ2ABC", "zona": "91 8 10"}, "Latitudine"),
                ({"nome": "X", "canale": "A", "nominativi": "IZ2ABC", "zona": "45 8"}, "zona"),
                ({"nome": "X", "canale": "A", "nominativi": "IZ2ABC", "durata_min": 0}, "Durata"),
                ({"nome": "X", "canale": "A", "nominativi": "IZ2ABC", "tipo": "razzo"}, "Aspetto")]
        for dati, attesa in casi:
            with self.assertRaises(m.Errore, msg=str(dati)) as e:
                m.aggiungi_organizzazione(self.d, dati)
            self.assertIn(attesa, str(e.exception))
        m.aggiungi_organizzazione(self.d, {"nome": "Uno", "canale": "A", "nominativi": "IZ2ABC"})
        with self.assertRaises(m.Errore):
            m.aggiungi_organizzazione(self.d, {"nome": "uno", "canale": "B", "nominativi": "IZ2ABD"})

    def test_troppi_nominativi_e_la_zona(self):
        lista = lambda p, n: "\n".join(f"I{p}{j:04d}-{j % 15}" for j in range(n))   # noqa: E731
        m.aggiungi_organizzazione(self.d, {"nome": "Org A", "canale": "A", "nominativi": lista(1, 120)})
        with self.assertRaises(m.Errore) as e:
            m.aggiungi_organizzazione(self.d, {"nome": "Org B", "canale": "A", "nominativi": lista(2, 120)})
        self.assertIn("Troppi nominativi", str(e.exception))
        # con una zona si chiede ad APRS-IS la zona, e i nominativi si controllano qui
        m.aggiungi_organizzazione(self.d, {"nome": "Org B", "canale": "A", "nominativi": lista(2, 120),
                                           "zona": "45.82 8.83 60"})
        filtri, fuori = m.filtri_aprsis(self.d["organizzazioni"])
        self.assertEqual(fuori, [])
        self.assertTrue(filtri[0].startswith("r/45.82/8.83/60 b/I10000-0/"), filtri[0])
        self.assertNotIn("I20000-0", " ".join(filtri))
        self.assertTrue(all(len(f) <= m.FILTRO_MAX for f in filtri))
        # una modifica che li farebbe troppi lascia l'organizzazione com'era
        prima = list(self.d["organizzazioni"][0]["stazioni"])
        with self.assertRaises(m.Errore):
            m.cambia_organizzazione(self.d, "org-a", {"nominativi": lista(3, 200)})
        self.assertEqual(self.d["organizzazioni"][0]["stazioni"], prima)

    def test_nome_di_accesso_diverso_per_ogni_installazione(self):
        nomi = {m.impostazioni_di_fabbrica()["aprsis"]["nominativo"] for _ in range(50)}
        self.assertEqual(len(nomi), 50)
        for nome in nomi:
            self.assertRegex(nome, r"^AT[A-Z0-9]{6}$")
            self.assertTrue(m.RE_LOGIN_APRSIS.match(nome))
        # i collegamenti in piu' hanno SSID che nessuna stazione radio puo' avere
        logins = [m.ClienteAprsIs(i, "euro.aprs2.net", 14580, "IU2ABC-10", "b/IU2ABC-9", print).login for i in range(4)]
        self.assertEqual(logins, ["IU2ABC-10", "IU2ABC-91", "IU2ABC-92", "IU2ABC-93"])

    def test_aprsis_e_tak(self):
        self.assertEqual(m.aprsis_scritto({"server": "Euro.APRS2.net", "porta": "14580", "nominativo": "aprs2tak"}),
                         {"server": "euro.aprs2.net", "porta": 14580, "nominativo": "APRS2TAK"})
        for sbagliato in ({"server": "x y", "porta": 1, "nominativo": "ABC"}, {"server": "a.b", "porta": 0, "nominativo": "ABC"},
                          {"server": "a.b", "porta": 14580, "nominativo": "A"}):
            with self.assertRaises(m.Errore):
                m.aprsis_scritto(sbagliato)
        self.assertEqual(m.tak_scritto({"server": "", "porta": 8089}), {"server": "", "porta": 8089})


if __name__ == "__main__":
    unittest.main()

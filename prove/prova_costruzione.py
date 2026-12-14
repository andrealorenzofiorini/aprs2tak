"""La costruzione del file da distribuire: sempre uguale, con la versione e la pagina dentro."""
import hashlib
import os
import shutil
import tempfile
import unittest

import comune
import costruisci


class Costruzione(unittest.TestCase):
    def test_uguale_byte_per_byte_e_completa(self):
        cartelle = [tempfile.mkdtemp(prefix="aprs2tak-c-") for _ in range(2)]
        for c in cartelle:
            self.addCleanup(shutil.rmtree, c, True)
        file = [costruisci.costruisci(c) for c in cartelle]
        dati = [open(f, "rb").read() for f in file]
        self.assertEqual(dati[0], dati[1])
        with open(os.path.join(cartelle[0], "SHA256SUMS")) as f:
            self.assertEqual(f.read(), f"{hashlib.sha256(dati[0]).hexdigest()}  aprs2tak.py\n")
        testo = dati[0].decode()
        versione = costruisci.versione()
        self.assertIn(f'VERSIONE = "{versione}"', testo)
        self.assertTrue(testo.startswith(f"#!/usr/bin/env python3\n# aprs2tak {versione} -"))
        self.assertNotIn("@@VERSIONE@@", testo)
        self.assertNotIn("# @@PAGINA@@", testo)
        m = comune.modulo()
        self.assertEqual(sorted(m.PAGINA_INCLUSA), sorted(costruisci.FILE_DELLA_PAGINA))
        self.assertIn("<title>APRS</title>", m.PAGINA_INCLUSA["pagina.html"])
        self.assertTrue(os.access(file[0], os.X_OK))

    def test_la_pagina_non_carica_niente_da_fuori(self):
        m = comune.modulo()
        for nome, testo in m.PAGINA_INCLUSA.items():
            testo = testo.replace('xmlns="http://www.w3.org/2000/svg"', "")
            for vietato in ("<script>", "http://", "style=\"", "onclick=", "innerHTML", "eval(", "cdn."):
                self.assertNotIn(vietato, testo, f"{nome}: {vietato}")


if __name__ == "__main__":
    unittest.main()

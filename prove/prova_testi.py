"""I testi che legge chi amministra seguono le regole dello stack takit (docs/testi.md di takit-stack): niente "tu",
il programma non parla in prima persona, le istruzioni all'infinito. Si controllano le forme piu' comuni da evitare
nella pagina e nei messaggi del programma."""
import glob
import os
import re
import unittest

import comune

DA_EVITARE = re.compile(
    r"\b(ti|tuo|tua|tuoi|tue|puoi|hai|vuoi|fallo|falla"
    r"|riesco|faccio|sistemo|premo|lancio|accetto|metto|non so"
    r"|tutto a posto|da fuori|rimedi automatici|da guardare"
    r"|ricordi|scrivine|scegline|entri|sono riuscito|non ho|ho rimesso|rifaccio|rimetto|tolgo|preparo|aspetto che"
    r"|vado avanti|procedo|non posso|mandalo|scaricalo|premi|scarico|carico il|installo|aggiorno)\b",
    re.IGNORECASE)


def testi_della_pagina():
    for nome in ("pagina.html", "pagina.js"):
        with open(os.path.join(comune.RADICE_REPO, "pagina", nome), encoding="utf-8") as f:
            t = f.read()
        t = re.sub(r"/\*[\s\S]*?\*/", "", t)
        t = re.sub(r"(?m)^\s*//.*$", "", t)
        t = re.sub(r"<!--[\s\S]*?-->", "", t)
        if nome.endswith(".html"):
            for testo in re.findall(r">([^<>]+)<", t):
                if testo.strip():
                    yield nome, " ".join(testo.split())
        for testo in re.findall(r'"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`', t):
            yield nome, "".join(testo)


def testi_del_programma():
    for percorso in sorted(glob.glob(os.path.join(comune.RADICE_REPO, "sorgenti", "*.py"))):
        with open(percorso, encoding="utf-8") as f:
            t = f.read()
        t = "\n".join(r for r in t.split("\n") if not r.strip().startswith("#"))
        t = re.sub(r'"""[\s\S]*?"""', "", t)
        t = re.sub(r"#[^\n\"']*$", "", t, flags=re.M)
        for testo in re.findall(r'"((?:[^"\\\n]|\\.)*)"', t):
            yield os.path.basename(percorso), testo


class Testi(unittest.TestCase):
    def test_niente_forme_da_evitare(self):
        trovati = [f"{dove}: {testo[:140]}" for dove, testo in [*testi_della_pagina(), *testi_del_programma()]
                   if DA_EVITARE.search(testo)]
        self.assertEqual(trovati, [], "Testi da riscrivere:\n" + "\n".join(trovati))

    def test_la_prova_vede_i_testi(self):
        self.assertGreater(len(list(testi_della_pagina())), 150)
        self.assertGreater(len(list(testi_del_programma())), 400)
        self.assertTrue(DA_EVITARE.search("Se non ricordi il nome, scrivine uno"))
        self.assertFalse(DA_EVITARE.search("Aggiungi un'organizzazione"))


if __name__ == "__main__":
    unittest.main()

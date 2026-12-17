"""Test del Racconto Progressivo (nessuna rete, nessun audio).

Esegui con:  python3 -m unittest discover -s tests -v
"""

import builtins
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import dnd_fork


def adv_base(**extra):
    adv = {
        "id": "adv_test",
        "titolo": "La Cripta di Prova",
        "eroe": "Valen",
        "party": ["Valen"],
        "data": "01/01/2026 10:00",
        "storia": [],
        "note": "",
        "modulo_pdf": "",
        "modulo_testo": "",
        "racconto": [],
        "stato_dungeon": {
            "modalita_gioco": "classica",
            "racconto_progressivo": True,
            "luce_ambientale": True,
            "ambiente_nome": "Città",
        },
    }
    adv.update(extra)
    return adv


class TestEstrazioneBlocco(unittest.TestCase):
    def test_blocco_in_coda(self):
        risposta = "La porta si apre.\n\nCosa fate?\n\n[RACCONTO: I due eroi varcarono la soglia.]"
        pulito, cap = dnd_fork.estrai_blocco_racconto(risposta)
        self.assertEqual(pulito, "La porta si apre.\n\nCosa fate?")
        self.assertEqual(cap, "I due eroi varcarono la soglia.")

    def test_blocco_multilinea_e_case_insensitive(self):
        risposta = "Narrazione.\nCosa fate?\n[racconto: Prima riga\ndel capitolo.]\n"
        pulito, cap = dnd_fork.estrai_blocco_racconto(risposta)
        self.assertEqual(pulito, "Narrazione.\nCosa fate?")
        self.assertEqual(cap, "Prima riga\ndel capitolo.")

    def test_formato_con_tag(self):
        risposta = "Narrazione.\nCosa fate?\n[RACCONTO]\nTesto del capitolo.\n[/RACCONTO]"
        pulito, cap = dnd_fork.estrai_blocco_racconto(risposta)
        self.assertIn("Narrazione.", pulito)
        self.assertNotIn("RACCONTO", pulito.upper())
        self.assertEqual(cap, "Testo del capitolo.")

    def test_senza_blocco(self):
        risposta = "Solo narrazione.\nCosa fate?"
        pulito, cap = dnd_fork.estrai_blocco_racconto(risposta)
        self.assertEqual(pulito, risposta)
        self.assertIsNone(cap)

    def test_blocco_vuoto(self):
        pulito, cap = dnd_fork.estrai_blocco_racconto("Narrazione.\nCosa fate?\n[RACCONTO:   ]")
        self.assertEqual(pulito, "Narrazione.\nCosa fate?")
        self.assertIsNone(cap)


class TestTrigger(unittest.TestCase):
    def test_disattivo_non_genera(self):
        a = adv_base(stato_dungeon={"racconto_progressivo": False})
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 3))
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 100))

    def test_ogni_tre_turni(self):
        a = adv_base()
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 1))
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 2))
        self.assertEqual(dnd_fork.prossimo_motivo_racconto(a, 3), "turno 3")
        dnd_fork.aggiungi_capitolo_racconto(a, "Capitolo uno.", motivo="turno 3", turno=3)
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 4))
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 5))
        self.assertEqual(dnd_fork.prossimo_motivo_racconto(a, 6), "turno 6")

    def test_evento_pendente_consumato_una_volta(self):
        a = adv_base()
        dnd_fork.aggiungi_capitolo_racconto(a, "Cap.", motivo="turno 3", turno=3)
        dnd_fork.segna_evento_racconto(a, "dopo il riposo lungo")
        self.assertEqual(dnd_fork.prossimo_motivo_racconto(a, 4), "dopo il riposo lungo")
        self.assertIsNone(dnd_fork.prossimo_motivo_racconto(a, 4))

    def test_evento_ignorato_se_disattivo(self):
        a = adv_base(stato_dungeon={"racconto_progressivo": False})
        dnd_fork.segna_evento_racconto(a, "passaggio di livello")
        self.assertNotIn("racconto_evento_pendente", a["stato_dungeon"])


class TestPrompt(unittest.TestCase):
    def _eroe(self):
        _, e = dnd_fork.normalizza_personaggio_json("Valen", {"nome": "Valen"})
        return e

    def test_prompt_senza_motivo_non_contiene_blocco(self):
        sys_p = dnd_fork.costruisci_system_prompt([self._eroe()], adv_base())
        self.assertNotIn("RACCONTO PROGRESSIVO (CAPITOLO)", sys_p)

    def test_prompt_con_motivo_contiene_istruzione_e_continuita(self):
        a = adv_base()
        dnd_fork.aggiungi_capitolo_racconto(a, "Il vecchio capitolo finiva così.", motivo="turno 3", turno=3)
        sys_p = dnd_fork.costruisci_system_prompt([self._eroe()], a, racconto_motivo="dopo il riposo lungo")
        self.assertIn("RACCONTO PROGRESSIVO (CAPITOLO)", sys_p)
        self.assertIn("dopo il riposo lungo", sys_p)
        self.assertIn("[RACCONTO: <testo del capitolo>]", sys_p)
        self.assertIn("Il vecchio capitolo finiva così.", sys_p)


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_roundtrip_racconto_e_migrazione(self):
        # DB "vecchio" senza colonna racconto_json
        conn = sqlite3.connect("vecchio.db")
        conn.execute(
            "CREATE TABLE avventure (id TEXT PRIMARY KEY, titolo TEXT NOT NULL, eroe_nome TEXT NOT NULL, "
            "party_json TEXT DEFAULT '[]', data_aggiornamento TEXT NOT NULL, modulo_pdf TEXT DEFAULT '', modulo_testo TEXT DEFAULT '')"
        )
        conn.commit()
        conn.close()

        db = dnd_fork.DnDDatabase("vecchio.db")
        cols = [r["name"] for r in db.conn.execute("PRAGMA table_info(avventure)").fetchall()]
        self.assertIn("racconto_json", cols)

        a = adv_base()
        dnd_fork.aggiungi_capitolo_racconto(a, "Capitolo salvato.", motivo="turno 3", turno=3)
        db.salva_metadati_avventura(a)
        db.aggiungi_messaggio(a["id"], "user", "Ciao")
        caricate = db.carica_tutte_avventure()
        self.assertIn(a["id"], caricate)
        cap = caricate[a["id"]]["racconto"]
        self.assertEqual(len(cap), 1)
        self.assertEqual(cap[0]["testo"], "Capitolo salvato.")
        self.assertEqual(cap[0]["motivo"], "turno 3")
        db.chiudi()


class TestComandoRacconto(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        self.db = dnd_fork.DnDDatabase("test.db")
        _, self.eroe = dnd_fork.normalizza_personaggio_json("Valen", {"nome": "Valen"})
        self.adv = adv_base(stato_dungeon={"modalita_gioco": "classica", "racconto_progressivo": False})
        self.db.salva_metadati_avventura(self.adv)

    def tearDown(self):
        self.db.chiudi()
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_on_off_persistiti(self):
        with redirect_stdout(io.StringIO()):
            dnd_fork.gestisci_comando_racconto(self.db, [self.eroe], self.adv, "/racconto on", "k")
        self.assertTrue(self.adv["stato_dungeon"]["racconto_progressivo"])
        self.assertTrue(self.db.carica_tutte_avventure()[self.adv["id"]]["stato_dungeon"]["racconto_progressivo"])
        with redirect_stdout(io.StringIO()):
            dnd_fork.gestisci_comando_racconto(self.db, [self.eroe], self.adv, "/racconto off", "k")
        self.assertFalse(self.adv["stato_dungeon"]["racconto_progressivo"])

    def test_scrivi_manuale_e_esporta(self):
        self.adv["storia"] = [
            {"role": "user", "parts": [{"text": "Entro."}]},
            {"role": "model", "parts": [{"text": "La cripta è buia."}]},
        ]
        with mock.patch.object(dnd_fork, "chiama_gemini", return_value="I due eroi entrarono nella cripta.") as m, \
                mock.patch.object(dnd_fork, "suona", lambda *_a: None), \
                redirect_stdout(io.StringIO()):
            dnd_fork.gestisci_comando_racconto(self.db, [self.eroe], self.adv, "/racconto scrivi", "k")
            percorso = dnd_fork.esporta_racconto_markdown(self.adv)
        m.assert_called_once()
        self.assertEqual(len(dnd_fork.capitoli_racconto(self.adv)), 1)
        self.assertTrue(os.path.exists(percorso))
        with open(percorso, encoding="utf-8") as f:
            contenuto = f.read()
        self.assertIn("I due eroi entrarono nella cripta.", contenuto)
        self.assertIn("# 📖", contenuto)


class TestSessioneIntegrazione(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        self.db = dnd_fork.DnDDatabase("test.db")
        _, self.eroe = dnd_fork.normalizza_personaggio_json("Valen", {"nome": "Valen"})
        self.db.salva_personaggio(self.eroe)

    def tearDown(self):
        self.db.chiudi()
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_terzo_turno_genera_capitolo_e_pulisce_la_storia(self):
        a = adv_base(party=["Valen"], eroe="Valen")
        a["storia"] = [
            {"role": "user", "parts": [{"text": "Entro nella cripta."}]},
            {"role": "model", "parts": [{"text": "La cripta è buia.\n\nCosa fate?"}]},
            {"role": "user", "parts": [{"text": "Accendo la torcia."}]},
            {"role": "model", "parts": [{"text": "La luce rivela un altare.\n\nCosa fate?"}]},
        ]
        self.db.salva_metadati_avventura(a)
        for m in a["storia"]:
            self.db.aggiungi_messaggio(a["id"], m["role"], m["parts"][0]["text"])

        risposta_dm = "Un goblin sbuca dall'ombra.\n\nCosa fate?\n\n[RACCONTO: I tre eroi avanzarono nel buio e affrontarono un goblin.]"
        visti_prompt = []

        def finto_gemini(storia, api_key, system_prompt, pdf_path=None, desc_attesa=""):
            visti_prompt.append(system_prompt)
            return risposta_dm

        risposte_input = iter(["Avanzo nella cripta", "/stop"])
        with mock.patch.object(builtins, "input", lambda prompt="": next(risposte_input)), \
                mock.patch.object(dnd_fork, "chiama_gemini", finto_gemini), \
                mock.patch.object(dnd_fork, "formatta_risposta", lambda *_a, **_k: None), \
                mock.patch.object(dnd_fork, "suona", lambda *_a: None), \
                mock.patch.object(dnd_fork.os, "system", lambda _c: 0), \
                mock.patch.object(dnd_fork.time, "sleep", lambda *_a: None), \
                mock.patch.object(dnd_fork, "AUTODADI_ATTIVI", False), \
                redirect_stdout(io.StringIO()):
            esito = dnd_fork.esegui_sessione(self.db, a, {"Valen": self.eroe}, "chiave-finta")

        self.assertEqual(esito, "menu")
        self.assertEqual(len(visti_prompt), 1)
        self.assertIn("RACCONTO PROGRESSIVO (CAPITOLO)", visti_prompt[0])
        self.assertIn("turno 3", visti_prompt[0])

        salvata = self.db.carica_tutte_avventure()["adv_test"]
        capitoli = salvata["racconto"]
        self.assertEqual(len(capitoli), 1)
        self.assertEqual(capitoli[0]["testo"], "I tre eroi avanzarono nel buio e affrontarono un goblin.")
        self.assertEqual(capitoli[0]["motivo"], "turno 3")
        self.assertEqual(capitoli[0]["turno"], 3)
        ultimo_model = [m for m in salvata["storia"] if m["role"] == "model"][-1]
        self.assertNotIn("[RACCONTO", ultimo_model["parts"][0]["text"])
        self.assertIn("Un goblin sbuca dall'ombra.", ultimo_model["parts"][0]["text"])


if __name__ == "__main__":
    unittest.main()

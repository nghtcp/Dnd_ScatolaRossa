"""Integrazione del tasto [Z]: menu principale -> provider OpenAI -> chiave.

Input e `os.system`/`time.sleep` sono mockati; la config viene scritta
in una directory temporanea. Nessuna chiamata di rete.
"""

import builtins
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import dnd_fork


class FakeDB:
    def statistiche_db(self):
        return {"file": "test.db", "size_kb": 1, "personaggi": 0, "avventure": 0}


class TestMenuZ(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        dnd_fork.CONFIG_AI = dnd_fork.ai_providers.config_vuota()
        dnd_fork.sincronizza_stato_ai()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()
        dnd_fork.CONFIG_AI = dnd_fork.ai_providers.config_vuota()
        dnd_fork.sincronizza_stato_ai()

    def test_tasto_z_configura_openai_e_poi_esce(self):
        # z -> [1] provider -> "2" (openai) -> [2] chiave -> chiave -> "s"
        # -> [0] indietro -> q (esce dal menu principale)
        risposte = iter(["z", "1", "2", "2", "sk-openai-test-key-123", "s", "0", "q"])
        with mock.patch.object(builtins, "input", lambda prompt="": next(risposte)), \
                mock.patch.object(dnd_fork.os, "system", lambda _cmd: 0), \
                mock.patch.object(dnd_fork.time, "sleep", lambda *_a: None):
            _, modo = dnd_fork.menu_principale(FakeDB(), {}, {})

        self.assertEqual(modo, "exit")
        self.assertEqual(dnd_fork.provider_attivo(), "openai")
        self.assertEqual(dnd_fork.API_KEY_ATTIVA, "sk-openai-test-key-123")

        percorso = os.path.join(self._tmp.name, ".ai_config.json")
        self.assertTrue(os.path.exists(percorso))
        self.assertEqual(stat.S_IMODE(os.stat(percorso).st_mode), 0o600)
        salvata = dnd_fork.ai_providers.carica_config(percorso)
        self.assertEqual(salvata["provider"], "openai")
        self.assertEqual(salvata["api_keys"]["openai"], "sk-openai-test-key-123")

    def test_senza_chiave_non_si_avvia_avventura_esistente(self):
        import io
        from contextlib import redirect_stdout
        avventure = {1: {"titolo": "Prova", "storia": [], "party": ["Valen"],
                         "data": "", "stato_dungeon": {}}}
        risposte = iter(["1", "q"])  # seleziona avventura, poi esce
        buffer = io.StringIO()
        with mock.patch.object(builtins, "input", lambda prompt="": next(risposte)), \
                mock.patch.object(dnd_fork.os, "system", lambda _cmd: 0), \
                mock.patch.object(dnd_fork.time, "sleep", lambda *_a: None), \
                redirect_stdout(buffer):
            _, modo = dnd_fork.menu_principale(FakeDB(), avventure, {})
        self.assertEqual(modo, "exit")  # NON "local": la chiave manca
        self.assertIn("non impostata", buffer.getvalue())

    def test_chiamata_usa_chiave_corrente_dopo_cambio_provider(self):
        import json as _json
        dnd_fork.imposta_provider_ai("openai", salva=False)
        dnd_fork.imposta_chiave_provider("sk-nuova-openai", salva=False)
        visti = {}

        def trasporto_finto(url, headers, payload, timeout):
            visti["url"] = url
            visti["headers"] = headers
            return _json.dumps({"choices": [{"message": {"content": "OK"}}]}), "", 0

        with mock.patch.object(dnd_fork.ai_providers, "trasporto_curl", trasporto_finto):
            testo = dnd_fork.chiama_gemini(
                [{"role": "user", "parts": [{"text": "Apro la porta"}]}],
                "sk-vecchia-gemini", "SYS")
        self.assertEqual(testo, "OK")
        self.assertEqual(visti["headers"]["Authorization"], "Bearer sk-nuova-openai")


class TestArgomentiCLI(unittest.TestCase):
    def test_posizionale_legacy_e_gemini(self):
        cli = dnd_fork.analizza_argomenti_ai(["dnd_fork.py", "AIzaSyLegacy"])
        self.assertEqual(cli["api_key"], "AIzaSyLegacy")
        self.assertEqual(cli["provider"], "gemini")

    def test_flag_provider_rimossi_e_ignorati(self):
        # Niente configurazione da riga di comando: i flag provider
        # sono ignorati (con avviso in main), i valori non diventano
        # scambiati per la chiave posizionale storica.
        cli = dnd_fork.analizza_argomenti_ai(
            ["dnd_fork.py", "--provider", "deepseek", "--model=deepseek-chat",
             "--base-url", "https://api.deepseek.com/v1", "--api-key", "sk-ds"])
        self.assertTrue(cli.get("_flag_rimossi"))
        self.assertNotIn("api_key", cli)

    def test_menu_avvisa_se_manca_la_chiave(self):
        import io
        from contextlib import redirect_stdout
        risposte = iter(["q"])
        buffer = io.StringIO()
        with mock.patch.object(builtins, "input", lambda prompt="": next(risposte)), \
                mock.patch.object(dnd_fork.os, "system", lambda _cmd: 0), \
                redirect_stdout(buffer):
            dnd_fork.menu_principale(FakeDB(), {}, {})
        uscita = buffer.getvalue()
        self.assertIn("[Z]", uscita)
        self.assertIn("Nessuna chiave API", uscita)


if __name__ == "__main__":
    unittest.main()

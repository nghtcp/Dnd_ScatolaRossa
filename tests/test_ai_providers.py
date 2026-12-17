"""Test dei provider AI: nessuna rete, solo payload/parsing/config.

Esegui con:  python3 -m unittest discover -s tests -v
"""

import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ai_providers as ai


STORIA = [
    {"role": "user", "parts": [{"text": "Entro nella cripta."}]},
    {"role": "model", "parts": [{"text": "La cripta e' buia."}]},
    {"role": "user", "parts": [{"text": "Accendo una torcia."}]},
]


def cfg(provider="gemini", model="", base_url="", chiave="sk-test"):
    return {
        "provider": provider,
        "model": model or ai.modello_default(provider) or "modello-custom",
        "base_url": base_url,
        "api_keys": {provider: chiave} if chiave else {},
        "api_key_attiva": chiave,
    }


class TestRichieste(unittest.TestCase):
    def test_gemini(self):
        url, headers, payload = ai.costruisci_richiesta(cfg(), STORIA, "SYS")
        self.assertIn("generativelanguage.googleapis.com", url)
        self.assertIn(":generateContent", url)
        self.assertEqual(headers["x-goog-api-key"], "sk-test")
        self.assertEqual(payload["systemInstruction"]["parts"][0]["text"], "SYS")
        self.assertEqual(payload["contents"][1]["role"], "model")

    def test_openai_e_deepseek(self):
        for provider, host in [("openai", "api.openai.com"), ("deepseek", "api.deepseek.com")]:
            url, headers, payload = ai.costruisci_richiesta(cfg(provider), STORIA, "SYS")
            self.assertIn(host, url)
            self.assertTrue(url.endswith("/chat/completions"), url)
            self.assertEqual(headers["Authorization"], "Bearer sk-test")
            self.assertEqual(payload["messages"][0], {"role": "system", "content": "SYS"})
            self.assertEqual(payload["messages"][2]["role"], "assistant")

    def test_claude(self):
        url, headers, payload = ai.costruisci_richiesta(
            cfg("claude", "claude-sonnet-4-5"), STORIA, "SYS", pdf_b64="QUJD")
        self.assertTrue(url.endswith("/v1/messages"), url)
        self.assertEqual(headers["x-api-key"], "sk-test")
        self.assertEqual(headers["anthropic-version"], ai.ANTHROPIC_VERSION)
        self.assertEqual(payload["system"], "SYS")
        self.assertEqual(payload["messages"][1]["role"], "assistant")
        primo_blocco = payload["messages"][0]["content"][0]
        self.assertEqual(primo_blocco["type"], "document")
        self.assertEqual(primo_blocco["source"]["data"], "QUJD")

    def test_custom_base_url_con_suffisso(self):
        url, _, _ = ai.costruisci_richiesta(
            cfg("custom", "llama3", "http://localhost:11434/v1/chat/completions"),
            STORIA, "SYS")
        self.assertEqual(url, "http://localhost:11434/v1/chat/completions")

    def test_custom_senza_chiave_non_manda_authorization(self):
        _, headers, _ = ai.costruisci_richiesta(
            cfg("custom", "llama3", "http://localhost:11434/v1", chiave=""),
            STORIA, "SYS")
        self.assertNotIn("Authorization", headers)

    def test_openai_pdf_testo_premesso_al_primo_messaggio(self):
        _, _, payload = ai.costruisci_richiesta(
            cfg("openai"), STORIA, "SYS", pdf_testo="TESTO MODULO")
        self.assertIn("TESTO MODULO", payload["messages"][1]["content"])


class TestParsing(unittest.TestCase):
    def test_gemini(self):
        dati = {"candidates": [{"content": {"parts": [{"text": "Narrazione."}]}}]}
        self.assertEqual(ai.estrai_testo_risposta("gemini", dati), "Narrazione.")

    def test_openai(self):
        dati = {"choices": [{"message": {"content": "Narrazione."}}]}
        self.assertEqual(ai.estrai_testo_risposta("deepseek", dati), "Narrazione.")

    def test_claude(self):
        dati = {"content": [{"type": "text", "text": "Narrazione."},
                            {"type": "thinking", "text": "ignorato"}]}
        self.assertEqual(ai.estrai_testo_risposta("claude", dati), "Narrazione.")

    def test_errori_provider(self):
        for provider, dati in [
            ("gemini", {"error": {"message": "quota", "code": 429}}),
            ("openai", {"error": {"message": "bad key"}}),
            ("claude", {"type": "error", "error": {"message": "bad key"}}),
        ]:
            with self.assertRaises(ValueError) as ctx:
                ai.estrai_testo_risposta(provider, dati)
            self.assertIn("bad key" if provider != "gemini" else "quota",
                          str(ctx.exception))


class TestConfig(unittest.TestCase):
    def _tmp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return os.path.join(d.name, "cfg.json"), os.path.join(d.name, "legacy")

    def test_alias(self):
        self.assertEqual(ai.normalizza_provider("Anthropic"), "claude")
        self.assertEqual(ai.normalizza_provider("ollama"), "custom")
        self.assertEqual(ai.normalizza_provider("inesistente"), "")

    def test_precedenza_env_su_file_e_legacy_solo_gemini(self):
        percorso, legacy = self._tmp()
        with open(legacy, "w") as f:
            f.write("legacy-key")
        ris = ai.risolvi_config(env={"GEMINI_API_KEY": "env-key"},
                                percorso=percorso, percorso_legacy=legacy)
        self.assertEqual(ris["api_key_attiva"], "env-key")

        ris = ai.risolvi_config(env={}, percorso=percorso, percorso_legacy=legacy)
        self.assertEqual(ris["provider"], "gemini")
        self.assertEqual(ris["api_key_attiva"], "legacy-key")

        ris = ai.risolvi_config(
            cli={"provider": "deepseek"},
            env={"DEEPSEEK_API_KEY": "ds-key"},
            percorso=percorso, percorso_legacy=legacy)
        self.assertEqual(ris["provider"], "deepseek")
        self.assertEqual(ris["model"], "deepseek-chat")
        self.assertEqual(ris["api_key_attiva"], "ds-key")

    def test_modello_personalizzato_conservato_ma_preset_altri_resettato(self):
        percorso, _ = self._tmp()
        ai.salva_config(cfg("gemini", "gemini-2.0-custom"), percorso)
        ris = ai.risolvi_config(env={}, percorso=percorso, percorso_legacy="inesistente")
        self.assertEqual(ris["model"], "gemini-2.0-custom")

        ai.salva_config(cfg("openai", "deepseek-chat"), percorso)
        ris = ai.risolvi_config(env={}, percorso=percorso, percorso_legacy="inesistente")
        self.assertEqual(ris["model"], "gpt-4o-mini")

    def test_config_salvata_dal_menu_vince_su_ambiente(self):
        # La sorgente si configura dentro l'applicativo (menu [Z]): cio'
        # che e' stato salvato deve vincere sulle variabili d'ambiente.
        percorso, _ = self._tmp()
        salvata = cfg("openai", "gpt-4o", chiave="sk-saved")
        ai.salva_config(salvata, percorso)
        ris = ai.risolvi_config(
            env={"OPENAI_API_KEY": "sk-env", "DND_AI_PROVIDER": "deepseek",
                 "DND_AI_MODEL": "deepseek-chat"},
            percorso=percorso, percorso_legacy="inesistente")
        self.assertEqual(ris["provider"], "openai")
        self.assertEqual(ris["model"], "gpt-4o")
        self.assertEqual(ris["api_key_attiva"], "sk-saved")

    def test_cli_vince_su_env(self):
        percorso, legacy = self._tmp()
        ris = ai.risolvi_config(
            cli={"provider": "openai", "model": "gpt-4o", "api_key": "cli-key"},
            env={"OPENAI_API_KEY": "env-key"},
            percorso=percorso, percorso_legacy=legacy)
        self.assertEqual((ris["model"], ris["api_key_attiva"]), ("gpt-4o", "cli-key"))

    def test_roundtrip_e_permessi_0600(self):
        percorso, _ = self._tmp()
        originale = cfg("openai", "gpt-4o-mini", chiave="sk-1")
        originale["api_keys"] = {"openai": "sk-1", "gemini": "sk-g"}
        self.assertTrue(ai.salva_config(originale, percorso))
        self.assertEqual(stat.S_IMODE(os.stat(percorso).st_mode), 0o600)
        letta = ai.carica_config(percorso)
        self.assertEqual(letta["provider"], "openai")
        self.assertEqual(letta["api_keys"]["gemini"], "sk-g")


class TestChiamataConTrasportoFinto(unittest.TestCase):
    def test_fallback_gemini_su_quota(self):
        risposte = [
            json.dumps({"error": {"message": "Quota exceeded", "code": 429}}),
            json.dumps({"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}),
        ]
        chiamate = []

        def trasporto_finto(url, headers, payload, timeout):
            chiamate.append(url)
            return risposte[len(chiamate) - 1], "", 0

        cambiati = []
        testo = ai.chiama_provider(
            cfg("gemini"), STORIA, "SYS",
            trasporto=trasporto_finto, on_modello=cambiati.append)
        self.assertEqual(testo, "OK")
        self.assertEqual(len(chiamate), 2)
        self.assertEqual(cambiati, ["gemini-3.1-flash-lite"])

    def test_custom_singolo_modello(self):
        def trasporto_finto(url, headers, payload, timeout):
            self.assertTrue(url.endswith("/v1/chat/completions"))
            return json.dumps({"choices": [{"message": {"content": "OK"}}]}), "", 0

        testo = ai.chiama_provider(
            cfg("custom", "llama3", "http://localhost:11434/v1"),
            STORIA, "SYS", trasporto=trasporto_finto)
        self.assertEqual(testo, "OK")


if __name__ == "__main__":
    unittest.main()

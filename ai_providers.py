"""Sorgenti AI intercambiabili per D&D Scatola Rossa (solo standard library).

Questo modulo concentra tutto cio' che cambia da provider a provider:

* URL base, header di autenticazione e forma del payload JSON;
* nomi delle variabili d'ambiente che possono fornire la chiave API;
* modelli predefiniti suggeriti nel menu;
* parsing della risposta (testo narrato dal DM o messaggio d'errore).

Provider supportati
-------------------
``gemini``   Google Gemini (comportamento storico, con catena di fallback).
``openai``   OpenAI, API ``/chat/completions``.
``deepseek`` DeepSeek (compatibile OpenAI).
``claude``   Anthropic Claude, API ``/v1/messages``.
``custom``   Qualsiasi endpoint compatibile OpenAI con ``base_url``
             configurabile (OpenRouter, Groq, Ollama/LM Studio in locale...).

La configurazione attiva e' un dict::

    {
        "provider": "gemini",          # chiave di PROVIDERS
        "model": "gemini-3.5-flash-lite",
        "base_url": "",                # solo override/custom; "" = default
        "api_keys": {"gemini": "...", "openai": "..."},  # per provider
    }

Precedenza di risoluzione (vedi :func:`risolvi_config`): la configurazione
si imposta dal menu ``[Z]`` dentro l'applicativo e viene salvata in
``.ai_config.json``; al riavvio quella salvata vince sulle variabili
d'ambiente (solo fallback) e sulla chiave legacy ``.gemini_api_key``
(solo per Gemini, retrocompatibilita'). Fa eccezione la chiave
posizionale storica passata all'avvio, che resta un override esplicito.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

CONFIG_FILE = ".ai_config.json"
LEGACY_KEY_FILE = ".gemini_api_key"
ANTHROPIC_VERSION = "2023-06-01"
MAX_OUTPUT_TOKENS = 8192
TEMPERATURE = 0.85

# Catena storica dei modelli Gemini: invariata rispetto a dnd.py/dnd_fork.py.
MODELLI_GEMINI = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-flash-lite-latest",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
]

PROVIDERS = {
    "gemini": {
        "label": "Google Gemini",
        "kind": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "base_url_editabile": False,
        "richiede_chiave": True,
        "env_keys": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "key_url": "https://aistudio.google.com/app/apikey",
        "models": MODELLI_GEMINI,
    },
    "openai": {
        "label": "OpenAI",
        "kind": "openai",
        "base_url": "https://api.openai.com/v1",
        "base_url_editabile": True,
        "richiede_chiave": True,
        "env_keys": ["OPENAI_API_KEY"],
        "key_url": "https://platform.openai.com/api-keys",
        "models": ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
    },
    "deepseek": {
        "label": "DeepSeek",
        "kind": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "base_url_editabile": True,
        "richiede_chiave": True,
        "env_keys": ["DEEPSEEK_API_KEY"],
        "key_url": "https://platform.deepseek.com/api_keys",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    "claude": {
        "label": "Anthropic Claude",
        "kind": "anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "base_url_editabile": True,
        "richiede_chiave": True,
        "env_keys": ["ANTHROPIC_API_KEY", "CLAUDE_API_KEY"],
        "key_url": "https://console.anthropic.com/settings/keys",
        "models": [
            "claude-sonnet-4-5",
            "claude-haiku-4-5",
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
        ],
    },
    "custom": {
        "label": "Custom (OpenAI-compatibile)",
        "kind": "openai",
        "base_url": "",
        "base_url_editabile": True,
        # Ollama/LM Studio in locale spesso non hanno chiave: opzionale.
        "richiede_chiave": False,
        "env_keys": ["DND_AI_API_KEY", "CUSTOM_AI_API_KEY"],
        "key_url": "",
        "models": [],
    },
}

# Alias accettati da CLI, ambiente e configurazione salvata.
ALIAS_PROVIDER = {
    "google": "gemini",
    "anthropic": "claude",
    "openai-compatible": "custom",
    "openai_compatible": "custom",
    "openrouter": "custom",
    "ollama": "custom",
    "lmstudio": "custom",
    "lm-studio": "custom",
    "groq": "custom",
}


# --------------------------------------------------------------------------
# Configurazione: risoluzione, lettura/scrittura (permessi 0600)
# --------------------------------------------------------------------------

def normalizza_provider(nome):
    """Restituisce la chiave provider canonica o ``''`` se sconosciuta."""
    if not nome:
        return ""
    n = str(nome).strip().lower()
    if n in PROVIDERS:
        return n
    return ALIAS_PROVIDER.get(n, "")


def info_provider(provider):
    return PROVIDERS.get(normalizza_provider(provider) or "gemini")


def modelli_provider(provider):
    return list(info_provider(provider)["models"])


def modello_default(provider):
    modelli = modelli_provider(provider)
    return modelli[0] if modelli else ""


def base_url_default(provider):
    return info_provider(provider)["base_url"]


def richiede_chiave(provider):
    return bool(info_provider(provider)["richiede_chiave"])


def chiave_da_env(provider, env=None):
    env = os.environ if env is None else env
    for nome in info_provider(provider)["env_keys"]:
        valore = (env.get(nome) or "").strip()
        if valore:
            return valore
    # Override generico, qualunque sia il provider attivo.
    generica = (env.get("DND_AI_API_KEY") or "").strip()
    return generica


def config_vuota():
    return {"provider": "gemini", "model": MODELLI_GEMINI[0], "base_url": "", "api_keys": {}}


def carica_config(percorso=CONFIG_FILE):
    """Legge ``.ai_config.json``; in caso di errore restituisce la config vuota."""
    cfg = config_vuota()
    try:
        with open(percorso, "r", encoding="utf-8") as f:
            dati = json.load(f)
    except Exception:
        return cfg
    if not isinstance(dati, dict):
        return cfg
    provider = normalizza_provider(dati.get("provider", ""))
    if provider:
        cfg["provider"] = provider
    if isinstance(dati.get("model"), str) and dati["model"].strip():
        cfg["model"] = dati["model"].strip()
    if isinstance(dati.get("base_url"), str):
        cfg["base_url"] = dati["base_url"].strip()
    chiavi = dati.get("api_keys")
    if isinstance(chiavi, dict):
        cfg["api_keys"] = {
            normalizza_provider(k): str(v).strip()
            for k, v in chiavi.items()
            if normalizza_provider(k) and str(v).strip()
        }
    # Vecchio formato a chiave singola (`.gemini_api_key` in chiave "api_key").
    if not cfg["api_keys"].get(cfg["provider"]) and isinstance(dati.get("api_key"), str):
        if dati["api_key"].strip():
            cfg["api_keys"][cfg["provider"]] = dati["api_key"].strip()
    return cfg


def salva_config(cfg, percorso=CONFIG_FILE):
    """Salva la config con permessi 0600 (contiene chiavi API)."""
    try:
        pulita = {
            "provider": normalizza_provider(cfg.get("provider")) or "gemini",
            "model": (cfg.get("model") or "").strip(),
            "base_url": (cfg.get("base_url") or "").strip(),
            "api_keys": {
                k: v.strip() for k, v in (cfg.get("api_keys") or {}).items() if str(v).strip()
            },
        }
        with open(percorso, "w", encoding="utf-8") as f:
            json.dump(pulita, f, indent=2, ensure_ascii=False)
        try:
            os.chmod(percorso, 0o600)
        except Exception:
            pass
        return True
    except Exception:
        return False


def chiave_legacy_gemini(percorso=LEGACY_KEY_FILE):
    try:
        with open(percorso, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def risolvi_config(cli=None, env=None, percorso=CONFIG_FILE, percorso_legacy=LEGACY_KEY_FILE):
    """Unisce salvato (menu [Z]) > ambiente > chiave legacy Gemini.

    ``cli`` contiene solo l'eventuale chiave posizionale storica
    (``api_key``/``provider``): e' l'unico override esplicito da linea
    di comando e vince su tutto il resto per quella sessione.
    """
    env = os.environ if env is None else env
    cli = cli or {}
    cfg = carica_config(percorso)
    salvato = dict(cfg)
    # Distingue "impostato nel menu e salvato" dai valori di default:
    # senza file salvato, le variabili d'ambiente restano il fallback.
    try:
        with open(percorso, "r", encoding="utf-8") as f:
            grezzo = json.load(f)
        if not isinstance(grezzo, dict):
            grezzo = {}
    except Exception:
        grezzo = {}

    provider = (
        normalizza_provider(cli.get("provider", ""))
        or (normalizza_provider(grezzo.get("provider", "")) if "provider" in grezzo else "")
        or normalizza_provider(env.get("DND_AI_PROVIDER", ""))
        or salvato["provider"]
    )
    cfg["provider"] = provider

    modello = (cli.get("model") or "").strip()
    if not modello and "model" in grezzo and salvato["model"]:
        # Conserva il modello salvato, salvo che sia un preset di un
        # ALTRO provider (config cambiata a mano): in quel caso resetta.
        # Un nome libero impostato per questo provider va conservato.
        modelli_altri = {m for nome, info in PROVIDERS.items()
                         if nome != provider for m in info["models"]}
        if salvato["model"] not in modelli_altri:
            modello = salvato["model"]
    if not modello:
        modello = (env.get("DND_AI_MODEL") or "").strip()
    cfg["model"] = modello or modello_default(provider)

    base_url = (cli.get("base_url") or salvato.get("base_url", "")
                or env.get("DND_AI_BASE_URL") or "").strip()
    cfg["base_url"] = base_url

    # Chiave: posizionale esplicita > salvata dal menu [Z] > ambiente > legacy.
    chiave = (cli.get("api_key") or "").strip() or salvato["api_keys"].get(provider, "")
    if not chiave:
        chiave = chiave_da_env(provider, env)
    if not chiave and provider == "gemini":
        chiave = chiave_legacy_gemini(percorso_legacy)
        if chiave:
            cfg["api_keys"]["gemini"] = chiave
    if chiave:
        cfg["api_keys"][provider] = chiave
        cfg["api_key_attiva"] = chiave
    else:
        cfg["api_key_attiva"] = ""
    return cfg


def normalizza_base_url(base_url, provider):
    """Base URL effettiva, ripulita da slash finali e suffissi duplicati."""
    url = (base_url or "").strip() or base_url_default(provider)
    url = url.rstrip("/")
    for suffisso in ("/chat/completions", "/messages"):
        if url.endswith(suffisso) and info_provider(provider)["kind"] != "gemini":
            # L'utente ha incollato l'endpoint completo: togli il suffisso,
            # lo riaggiungiamo in costruisci_richiesta().
            if suffisso == "/chat/completions" and info_provider(provider)["kind"] == "openai":
                url = url[: -len(suffisso)]
            elif suffisso == "/messages" and info_provider(provider)["kind"] == "anthropic":
                url = url[: -len(suffisso)]
    return url


# --------------------------------------------------------------------------
# Conversione storia e costruzione della richiesta
# --------------------------------------------------------------------------

def estrai_messaggi(storia):
    """Storia in formato Gemini ``[{role, parts:[{text}]}]`` -> ``[(role, text)]``.

    I ruoli vengono mappati su ``user``/``assistant`` e i messaggi
    consecutivi dello stesso ruolo vengono uniti (richiesto da
    Anthropic e consigliato dagli endpoint OpenAI-compatibili).
    """
    messaggi = []
    for m in storia or []:
        if not isinstance(m, dict):
            continue
        testo = "".join(
            p.get("text", "") for p in m.get("parts", []) if isinstance(p, dict)
        ).strip()
        if not testo:
            continue
        ruolo = "user" if m.get("role") == "user" else "assistant"
        if messaggi and messaggi[-1][0] == ruolo:
            messaggi[-1] = (ruolo, messaggi[-1][1] + "\n" + testo)
        else:
            messaggi.append((ruolo, testo))
    if messaggi and messaggi[0][0] != "user":
        messaggi.insert(0, ("user", "Iniziamo la sessione di D&D."))
    if not messaggi:
        messaggi = [("user", "Iniziamo la sessione di D&D.")]
    return messaggi


def costruisci_richiesta(cfg, storia, system_prompt, modello=None,
                         pdf_b64=None, pdf_testo=""):
    """Restituisce ``(url, headers, payload_dict)`` per il provider attivo."""
    provider = normalizza_provider(cfg.get("provider")) or "gemini"
    info = PROVIDERS[provider]
    kind = info["kind"]
    modello = (modello or cfg.get("model") or modello_default(provider)).strip()
    chiave = (cfg.get("api_key_attiva") or cfg.get("api_keys", {}).get(provider, "")).strip()
    base = normalizza_base_url(cfg.get("base_url", ""), provider)
    messaggi = estrai_messaggi(storia)

    if kind == "gemini":
        contents = [
            {"role": ruolo if ruolo == "user" else "model",
             "parts": [{"text": testo}]}
            for ruolo, testo in messaggi
        ]
        if pdf_b64 and contents:
            contents[0]["parts"].insert(0, {
                "inlineData": {"mimeType": "application/pdf", "data": pdf_b64}
            })
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS,
                                 "temperature": TEMPERATURE},
        }
        headers = {"Content-Type": "application/json", "x-goog-api-key": chiave}
        return f"{base}/models/{modello}:generateContent", headers, payload

    if kind == "anthropic":
        contenuto = []
        if pdf_b64:
            contenuto.append({
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf",
                           "data": pdf_b64},
            })
        msgs = []
        for ruolo, testo in messaggi:
            blocchi = list(contenuto) + [{"type": "text", "text": testo}] if not msgs else [
                {"type": "text", "text": testo}
            ]
            msgs.append({"role": ruolo, "content": blocchi})
        headers = {
            "Content-Type": "application/json",
            "x-api-key": chiave,
            "anthropic-version": ANTHROPIC_VERSION,
        }
        payload = {
            "model": modello,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": TEMPERATURE,
            "system": system_prompt,
            "messages": msgs,
        }
        return f"{base}/messages", headers, payload

    # Endpoint compatibili OpenAI (openai, deepseek, custom).
    msgs = [{"role": "system", "content": system_prompt}]
    for i, (ruolo, testo) in enumerate(messaggi):
        if i == 0 and pdf_testo:
            testo = ("Testo del modulo d'avventura (PDF):\n" + pdf_testo[:120000]
                     + "\n\n" + testo)
        msgs.append({"role": ruolo, "content": testo})
    headers = {"Content-Type": "application/json"}
    if chiave:
        headers["Authorization"] = f"Bearer {chiave}"
    payload = {
        "model": modello,
        "messages": msgs,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }
    return f"{base}/chat/completions", headers, payload


# --------------------------------------------------------------------------
# Parsing della risposta
# --------------------------------------------------------------------------

def _messaggio_errore(provider, risultato):
    """Estrae un messaggio leggibile dai formati d'errore dei provider."""
    if not isinstance(risultato, dict):
        return f"Risposta non valida da {provider}: {risultato!r}"
    err = risultato.get("error")
    if isinstance(err, dict):
        return str(err.get("message") or err.get("code") or err)
    if isinstance(err, str):
        return err
    if provider == "claude" and isinstance(risultato.get("message"), str):
        return risultato["message"]
    return f"Risposta inattesa da {provider}: {str(risultato)[:300]}"


def estrai_testo_risposta(provider, risultato):
    """Testo narrato dal DM; solleva ``ValueError`` con il messaggio d'errore."""
    provider = normalizza_provider(provider) or "gemini"
    kind = PROVIDERS[provider]["kind"]
    if not isinstance(risultato, dict):
        raise ValueError(_messaggio_errore(provider, risultato))
    if "error" in risultato:
        raise ValueError(_messaggio_errore(provider, risultato))

    if kind == "gemini":
        cand = (risultato.get("candidates") or [{}])[0]
        parts = cand.get("content", {}).get("parts", [])
        testo = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        if cand.get("finishReason") == "MAX_TOKENS":
            testo += "\n\n[Nota: risposta troncata per limite token del modello]"
        return testo

    if kind == "anthropic":
        if risultato.get("stop_reason") == "max_tokens":
            pass  # il troncamento e' gia' evidente nel testo; niente note extra
        blocchi = risultato.get("content") or []
        return "".join(
            b.get("text", "") for b in blocchi
            if isinstance(b, dict) and b.get("type") == "text"
        )

    scelte = risultato.get("choices") or []
    if scelte:
        msg = scelte[0].get("message") or {}
        testo = msg.get("content") or ""
        if isinstance(testo, list):  # alcuni endpoint: content a blocchi
            testo = "".join(
                b.get("text", "") for b in testo if isinstance(b, dict)
            )
        return testo
    raise ValueError(_messaggio_errore(provider, risultato))


def _e_transitorio(messaggio):
    m = (messaggio or "").lower()
    return any(k in m for k in [
        "high demand", "overloaded", "spikes in demand",
        "service unavailable", "503", "timeout", "timed out",
    ])


def _e_quota(messaggio):
    m = (messaggio or "").lower()
    return any(k in m for k in [
        "per day limit", "quota exceeded", "resource_exhausted",
        "rate limit", "rate_limit", "too many requests", "429", "insufficient_quota",
    ])


def trasporto_curl(url, headers, payload_str, timeout):
    """Trasporto predefinito: ``curl`` come nel resto del progetto."""
    comando = ["curl", "-s", "--max-time", str(timeout), "-X", "POST", url]
    for nome, valore in headers.items():
        comando += ["-H", f"{nome}: {valore}"]
    comando += ["-d", payload_str]
    processo = subprocess.run(comando, capture_output=True, text=True)
    return processo.stdout.strip(), (processo.stderr or "").strip(), processo.returncode


def chiama_provider(cfg, storia, system_prompt, pdf_b64=None, pdf_testo="",
                    trasporto=None, on_modello=None, tentativi=2):
    """Chiama il provider attivo e restituisce il testo del DM.

    Per Gemini prova in sequenza la catena di fallback (come prima);
    ``on_modello(modello)`` viene invocato a ogni cambio modello.
    ``trasporto(url, headers, payload_str, timeout) -> (stdout, stderr, rc)``
    e' iniettabile nei test.
    """
    provider = normalizza_provider(cfg.get("provider")) or "gemini"
    trasporto = trasporto or trasporto_curl
    modello_attuale = (cfg.get("model") or modello_default(provider)).strip()
    if provider == "gemini":
        modelli = [modello_attuale] + [m for m in MODELLI_GEMINI if m != modello_attuale]
    else:
        modelli = [modello_attuale]

    ultimo_errore = "Nessun modello disponibile."
    for idx, modello in enumerate(modelli):
        url, headers, payload = costruisci_richiesta(
            cfg, storia, system_prompt, modello=modello,
            pdf_b64=pdf_b64, pdf_testo=pdf_testo,
        )
        payload_str = json.dumps(payload)
        for tentativo in range(tentativi):
            timeout = 18 if tentativo == 0 else 22
            grezza, err_det, _rc = trasporto(url, headers, payload_str, timeout)
            if not grezza:
                ultimo_errore = f"Timeout o risposta vuota dal server ({modello}) [{err_det}]."
                if tentativo == 0:
                    time.sleep(0.8)
                    continue
                break
            try:
                risultato = json.loads(grezza)
            except Exception:
                ultimo_errore = f"Risposta non valida dal server ({modello})."
                break
            try:
                testo = estrai_testo_risposta(provider, risultato)
            except ValueError as exc:
                ultimo_errore = f"{modello}: {exc}"
                if _e_quota(str(exc)) and idx < len(modelli) - 1:
                    prossimo = modelli[idx + 1]
                    modello_attuale = prossimo
                    if on_modello:
                        on_modello(prossimo)
                    break
                if _e_transitorio(str(exc)) and tentativo == 0:
                    time.sleep(1.5)
                    continue
                break
            if modello != modello_attuale and on_modello:
                on_modello(modello)
            return testo
    raise Exception(ultimo_errore)

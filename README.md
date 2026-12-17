# 🐉 D&D Scatola Rossa (BECMI) - AI Dungeon Master per Terminale

Un gioco di ruolo testuale completo per terminale basato sulle regole storiche di **Dungeons & Dragons Edizione BECMI (Scatola Rossa, Frank Mentzer 1983)**, animato dall'intelligenza artificiale come Dungeon Master interattivo. Il provider AI è configurabile dal menu principale con il tasto **`[Z]`**: Google Gemini (default storico), OpenAI, DeepSeek, Anthropic Claude oppure un endpoint custom OpenAI-compatibile (OpenRouter, Groq, Ollama/LM Studio in locale…).

Il progetto è sviluppato in **Python 3 puro** utilizzando esclusivamente la **Standard Library** (nessun `pip install` o libreria esterna richiesta).

---

## ✨ Caratteristiche Principali

* **🎲 Modalità Interattiva con Chiamata Dadi Reali**: Il DM AI narra le scene e, nelle situazioni di incertezza, emette una chiamata esplicita (`[CHIAMATA DADO: NomePG - Tira 1d20...]`) e si ferma attendendo il tiro fisico dei dadi o il comando del giocatore prima di proseguire.
* **📜 Motore Regole BECMI Fedele**:
  * 7 classi storiche: Guerriero, Chierico, Mago, Ladro, Nano, Elfo, Halfling.
  * Tabella progressione fino al 36° livello (Basic, Expert, Companion, Master, Immortal).
  * Calcolo THAC0, matrice tiri per colpire, 5 Tiri Salvezza BECMI distinti per classe e livello.
  * Tiri reazione mostri 2d6 e tiri morale 2d6.
* **🕯️ Gestione Torce, Illuminazione & Buio Totale**:
  * Tempo a turni di 10 minuti (con orologio Hh MMm).
  * Riconoscimento automatico di ambienti illuminati (locande, città, luce del giorno) per non sprecare torce.
  * Countdown torce nei dungeon e penalità BECMI in caso di buio totale.
* **🧙‍♂️ Sistema Magia & Grimorio Ufficiale**:
  * 36 incantesimi per cerchi 1-3 (Arcani e Divini).
  * Slot giornalieri calcolati dinamicamente, preparazione, memorizzazione e lancio con `/lancia`.
* **🎒 Gestione Inventario & Zaino**:
  * Visualizzazione suddivisa per Armi/Munizioni, Armature/CA, Zaino/Attrezzatura e Borsello monete d'oro con `/inventario`.
* **📄 Esportazioni Vettoriali PDF A4 Native (senza librerie terze)**:
  * **Schede Personaggio Ufficiali A4 PDF** stile Scatola Rossa (`/scheda pdf`, Menu `[P]`).
  * **Mappe Tattiche A4 PDF** con griglia blueprint da 10 piedi, stanze, porte segrete, pericoli, token party e dossier descrittivo (`/mappa pdf`).
  * **Manuale Comandi PDF A4** a 2 pagine con auto-sincronizzazione crittografica delle modifiche (`manuale_comandi_dnd.pdf`, `/help pdf`).
* **🎵 Motore Audio Chiptune Retro 8-bit**:
  * Effetti sonori procedurali (dado, colpo critico, fallimento, danno, tesoro, level-up, incantesimo).
  * Riproduzione tramite `paplay`, `pw-play`, `aplay` o beep di riserva.
* **🌐 Multiplayer LAN**:
  * Supporto per party cooperativo e architettura TCP Client/Server per giocare in rete locale.
* **📖 Racconto Progressivo (romanzo dell'avventura)**:
  * Con il toggle `[R]` nel Menu Principale o `/racconto on` in sessione, il DM scrive un capitolo di racconto letterario in terza persona ogni 3 turni, dopo i riposi lunghi e ai passaggi di livello, nella stessa risposta (nessuna chiamata extra).
  * I capitoli sono salvati a parte nel database SQLite (mai mescolati alla storia di gioco) e si leggono con `/racconto` o si esportano in `cronache/racconto_*.md` con `/racconto esporta` (o `/esporta racconto`); `/racconto scrivi` ne genera uno su richiesta.
* **💾 Persistenza SQLite**:
  * Database locale `dnd_becmi.db` con salvataggi automatici a ogni turno e gestione multi-avventura.

---

## 🚀 Requisiti e Installazione

### Requisiti
- **Linux / macOS / WSL** (compatibile con qualsiasi terminale ANSI a 256 colori).
- **Python 3.10+**.
- **`curl`** installato nel sistema (utilizzato per le chiamate REST al provider AI configurato).
- Una **chiave API** del provider scelto (per Gemini è gratuita su [Google AI Studio](https://aistudio.google.com/app/apikey); per i provider custom locali come Ollama la chiave può anche non servire).

### Installazione
Non è necessaria alcuna installazione con `pip`! Clona semplicemente il repository:

```bash
git clone https://github.com/nghtcp/Dnd_ScatolaRossa.git
cd Dnd_ScatolaRossa
```

---

## 🎮 Avvio del Gioco

Il repository include lo script principale pronto all'uso:

```bash
python3 dnd-fork.py
```

### Sorgenti AI configurabili (tasto `[Z]`)
Dal Menu Principale, il tasto **`[Z]`** apre la configurazione della sorgente AI attiva: provider, chiave API (per-provider), modello e base URL salvati in `.ai_config.json` (permessi `0600`, mai committato). Provider supportati:

| Provider (scelta nel menu `[Z]`) | API | Variabile chiave (fallback) | Modelli suggeriti |
|---|---|---|---|
| `gemini` (default) | Google Gemini `generateContent` | `GEMINI_API_KEY` | catena storica `gemini-3.5-flash-lite`, … |
| `openai` | OpenAI `/chat/completions` | `OPENAI_API_KEY` | `gpt-4o-mini`, `gpt-4.1-mini`, `gpt-4o` |
| `deepseek` | DeepSeek `/chat/completions` | `DEEPSEEK_API_KEY` | `deepseek-chat`, `deepseek-reasoner` |
| `claude` | Anthropic `/v1/messages` | `ANTHROPIC_API_KEY` | `claude-sonnet-4-5`, `claude-haiku-4-5`, … |
| `custom` | Qualsiasi endpoint OpenAI-compatibile | `DND_AI_API_KEY` (opzionale) | libero, es. Ollama `http://localhost:11434/v1` |

**Tutto si configura dentro l'applicativo, niente riga di comando**: all'avvio entri subito nel Menu Principale (anche senza chiave: trovi un avviso e premi `[Z]`). La configurazione salvata nel menu vince sulle variabili d'ambiente, che restano solo un fallback (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, `DND_AI_*`); il vecchio `.gemini_api_key` è ancora letto per compatibilità. In sessione: `/provider <nome>` e `/modello <nome>`; PDF di modulo: inline su Gemini, blocco *document* su Claude, testo estratto (`pdftotext`) sugli endpoint OpenAI-compatibili.

### Gestione della Chiave API (dal menu, non da riga di comando)
1. Dal Menu Principale: `[Z]` per l'intera sorgente AI (provider, chiave per-provider, modello anche personalizzato, base URL custom) e `[K]` per la gestione rapida della chiave del provider attivo (mascherata, modifica/rimozione). Per Gemini la chiave viene sincronizzata anche nel legacy `.gemini_api_key` (`0600`).
2. La chiave viene richiesta solo quando provi ad avviare un'avventura o a ospitare una LAN senza averla impostata: il programma ti rimanda al menu `[K]`/`[Z]`.
3. Resta accettata, per sola retrocompatibilità, la vecchia chiave posizionale all'avvio (`python3 dnd-fork.py LA_CHIAVE_GEMINI`): non è il modo consigliato per configurare gli altri provider.

---

## ⌨️ Comandi di Gioco Rapidi

Durante la partita puoi digitare comandi naturali per il DM oppure utilizzare i comandi rapidi:

| Comando | Descrizione |
|---|---|
| `/help` / `/aiuto` | Mostra la guida comandi e le azioni disponibili |
| `/help pdf` | Genera o apre la guida comandi in PDF A4 (`manuale_comandi_dnd.pdf`) |
| `/inventario` | Mostra equipaggiamento, armi, armatura e monete d'oro |
| `/torcia [on\|off]` | Accende o ripone la torcia nello zaino |
| `/magia` | Mostra il grimorio, gli incantesimi memorizzati e gli slot |
| `/lancia <nome>` | Lancia un incantesimo consumando lo slot |
| `/riposo` | Effettua un riposo breve (10m) o lungo (8h, recupera PF e slot) |
| `/scheda pdf` | Esporta la scheda del personaggio in PDF vettoriale A4 |
| `/mappa pdf` | Esporta la mappa tattica e il dossier del dungeon in PDF A4 |
| `/provider <nome>` | Mostra/cambia la sorgente AI (`gemini`, `openai`, `deepseek`, `claude`, `custom`) — vedi menu `[Z]` |
| `/modello <nome>` | Imposta il modello del provider attivo (nome libero) |
| `/modalita` | Alterna tra Modalità Interattiva (chiamata dadi) e Classica |
| `/incontri` | Regola la frequenza dei mostri erranti (raro, normale, frequente, off) |
| `/suoni` | Attiva o disattiva gli effetti sonori retro 8-bit |
| `/racconto [on\|off\|scrivi\|esporta]` | Gestisce il Racconto Progressivo: attiva/disattiva, scrive un capitolo o esporta il romanzo |
| `/esporta` | Salva la cronaca completa dell'avventura in Markdown (`/esporta racconto` esporta il racconto) |

---

## 📁 Struttura del Repository

```text
├── dnd-fork.py            # Entry point principale con gestione sicura delle credenziali (= dnd_fork.py)
├── ai_providers.py        # Provider AI (Gemini/OpenAI/DeepSeek/Claude/custom), config e parsing risposte
├── tests/                 # Test automatici dei provider (unittest, nessuna rete)
├── db_manager.py          # Modulo per la gestione del database SQLite
├── manuale_comandi_dnd.pdf# Manuale comandi ufficiale pronto per la stampa
├── avventure_dnd.json     # Dati iniziali delle avventure predefinite
├── personaggi_dnd.json    # Dati iniziali degli eroi pregenerati
├── suoni/                 # Effetti sonori chiptune a 8-bit (.wav)
├── cronache/              # Cartella di output per le cronache esportate (.md)
├── mappe/                 # Cartella di output per le mappe A4 in PDF
├── schede/                # Cartella di output per le schede PG A4 in PDF
├── PROJECT_CONTEXT.md     # Documentazione architetturale dettagliata
└── README.md              # Questo file
```

---

## ⚖️ Licenza e Disclaimer

Questo software è un progetto non ufficiale creato per uso personale e hobbistico a tributo del classico *Dungeons & Dragons Basic Set (Scatola Rossa)* ideato da Gary Gygax e curato da Frank Mentzer (TSR, 1983). Tutti i marchi registrati appartengono ai rispettivi proprietari.

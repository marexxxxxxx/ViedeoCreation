# 🎬 Viedeocreation

**Automatische Videogeschichten-Generierung – aus einer Textidee wird eine mehrteilige KI-Videogeschichte**

Viedeocreation ist ein modulares Python-System, das aus einer einfachen Texteingabe automatisch eine mehrteilige Videogeschichte erstellt. Jedes Video baut logisch auf dem vorherigen auf – mit konsistenten Charakteren, konsistentem Stil und fortlaufender Handlung.

> **Zielsystem:** NVIDIA RTX 5070 Ti (16 GB VRAM) · rein lokal · Linux (WSL2-kompatibel)
> **Code-Status:** ~90% implementiert

---

## 📋 Inhaltsverzeichnis

- [Features](#-features)
- [Systemanforderungen](#-systemanforderungen)
- [Installation](#-installation)
- [Modell-Downloads (mit Links)](#-modell-downloads-mit-links)
- [Schnellstart](#-schnellstart)
- [Architektur-Überblick](#-architektur-überblick)
- [CLI-Referenz](#-cli-referenz)
- [API-Referenz](#-api-referenz)
- [Konfiguration](#-konfiguration)
- [Roadmap](#-roadmap)
- [Lizenz](#-lizenz)

---

## ✨ Features

| Feature | Beschreibung |
|---------|-------------|
| **🧠 LLM-Drehbuch** | Aus einer Textidee wird via **Llama 3.1** (Ollama) ein strukturiertes JSON-Drehbuch generiert |
| **🎨 KI-Videogenerierung** | Steuert **ComfyUI** mit **AnimateDiff (HotshotXL)** und optional **CogVideoX** für Video-Clips |
| **🖼️ Style-Vielfalt** | 6 visuelle Stile: cinematic, anime, realistic, fantasy, horror, scifi |
| **🎤 Sprachausgabe (TTS)** | **Piper TTS** – Deutsch-optimierte Sprachsynthese mit verschiedenen Stimmen |
| **🎵 Hintergrundmusik** | **MusicGen** (Facebook) oder FFmpeg-Fallback für atmosphärische Musik |
| **📝 Automatische Untertitel** | **Whisper** zur Spracherkennung + SRT-Generierung |
| **🔄 Resume & Retry** | Bei Fehlern automatische Wiederholung (3 Versuche, exponentielles Backoff) |
| **🎬 Post-Processing** | Frame-Interpolation (RIFE), Upscaling (4x-UltraSharp), Fade-Übergänge |
| **🔌 REST API** | FastAPI mit 8 Endpunkten + automatische Swagger-Dokumentation |
| **💻 CLI** | Vollständige Kommandozeilen-Steuerung |
| **🧠 VRAM-optimiert** | Sequentielles Laden/Entladen von Modellen – maximal ~12 GB gleichzeitig |
| **📊 SQLite-Datenbank** | Projekte, Szenen, Charaktere, Styles und Logs persistent speichern |

---

## 💻 Systemanforderungen

### Hardware

| Komponente | Minimum | Empfohlen |
|------------|---------|-----------|
| **GPU** | NVIDIA mit 12 GB VRAM | **NVIDIA RTX 5070 Ti (16 GB VRAM)** |
| **RAM** | 16 GB | **32 GB** |
| **Speicher** | 30 GB frei | **50 GB frei** (für Modelle + Projekte) |
| **CPU** | 4 Kerne | 8+ Kerne |

### Software

| Programm | Version | Zweck |
|----------|---------|-------|
| **Python** | 3.11+ | Laufzeitumgebung |
| **ComfyUI** | aktuell | KI-Videogenerierung (Port 8188) |
| **Ollama** | aktuell | LLM für Drehbucherstellung (Port 11434) |
| **FFmpeg** | aktuell | Video/Audio-Verarbeitung |
| **Git** | aktuell | Versionskontrolle |
| **CUDA** | 12.x+ | GPU-Beschleunigung |

---

## 🔧 Installation

### 1. Repository klonen

```bash
git clone https://github.com/marexxxxxxx/ViedeoCreation.git
cd Viedeocreation
```

### 2. Python-Umgebung einrichten

```bash
python3 -m venv .venv
source .venv/bin/activate  # Linux/macOS
# .venv\Scripts\activate   # Windows (WSL empfohlen)
```

### 3. Abhängigkeiten installieren

```bash
pip install -r requirements.txt
```

### 4. ComfyUI einrichten

Stelle sicher, dass **ComfyUI** installiert ist und auf Port **8188** läuft:

```bash
# ComfyUI starten (im ComfyUI-Verzeichnis)
python main.py --listen 127.0.0.1 --port 8188
```

### 5. Notwendige ComfyUI Custom Nodes

Diese Custom Nodes werden für die Pipeline benötigt – installiere sie im `ComfyUI/custom_nodes/`-Verzeichnis:

| Custom Node | Installation |
|-------------|-------------|
| **ComfyUI-AnimateDiff-Evolved** | `git clone https://github.com/Kosinkadink/ComfyUI-AnimateDiff-Evolved.git` |
| **ComfyUI-IPAdapter-plus** | `git clone https://github.com/cubiq/ComfyUI_IPAdapter_plus.git` |
| **ComfyUI-Advanced-ControlNet** | `git clone https://github.com/Kosinkadink/ComfyUI-Advanced-ControlNet.git` |
| **ComfyUI-Frame-Interpolation** | `git clone https://github.com/Fannovel16/ComfyUI-Frame-Interpolation.git` |
| **ComfyUI-VideoHelperSuite** | `git clone https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git` |
| **WAS Node Suite** | `git clone https://github.com/WASasquatch/was-node-suite-comfyui.git` |
| **ComfyUI-CogVideoXWrapper** (optional) | `git clone https://github.com/kijai/ComfyUI-CogVideoXWrapper.git` |
| **Efficiency Nodes** | `git clone https://github.com/LucianoCirino/efficiency-nodes-comfyui.git` |

### 6. Ollama einrichten

```bash
# Ollama installieren (https://ollama.com)
curl -fsSL https://ollama.com/install.sh | sh

# Llama 3.1 8B herunterladen
ollama pull llama3.1:8b

# Ollama starten
ollama serve
```

---

## 📥 Modell-Downloads (mit Links)

Die folgenden Modelle müssen in die entsprechenden ComfyUI-Verzeichnisse heruntergeladen werden.

### 🖼️ Base Model – Bildgenerierung

| Modell | Typ | Zielordner (ComfyUI) | Größe | Link |
|--------|-----|---------------------|-------|------|
| **SDXL 1.0** (`sd_xl_base_1.0.safetensors`) | Checkpoint | `models/checkpoints/` | 6.9 GB | [Hugging Face](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) |
| **SDXL Refiner** (optional) | Checkpoint | `models/checkpoints/` | 6.0 GB | [Hugging Face](https://huggingface.co/stabilityai/stable-diffusion-xl-refiner-1.0) |

### 🎬 Video Modelle – Animation

| Modell | Typ | Zielordner (ComfyUI) | Größe | Link |
|--------|-----|---------------------|-------|------|
| **HotshotXL Motion Module** (`hotshotxl_mm_16.ckpt`) | Motion Module | `models/animatediff_mm/` | 1.3 GB | [Hugging Face](https://huggingface.co/hotshotco/Hotshot-XL) |
| **mm_sd_v15_v2.ckpt** (AnimateDiff Standard) | Motion Module | `models/animatediff_mm/` | 1.6 GB | [Hugging Face](https://huggingface.co/guoyww/animatediff) |
| **CogVideoX 5B** (`cogvideox_5b_fp8.safetensors`, optional) | Video-Modell | `models/cogvideox/` | ~8 GB | [Hugging Face](https://huggingface.co/THUDM/CogVideoX-5B) |

### 🧩 ControlNet – Struktur & Konsistenz

| Modell | Zielordner (ComfyUI) | Größe | Link |
|--------|---------------------|-------|------|
| **ControlNet Depth SDXL** (`controlnet_depth_sdxl.safetensors`) | `models/controlnet/` | 1.5 GB | [Hugging Face](https://huggingface.co/diffusers/controlnet-depth-sdxl-1.0) |
| **ControlNet Canny SDXL** (`controlnet_canny_sdxl.safetensors`) | `models/controlnet/` | 1.5 GB | [Hugging Face](https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0) |

### 🎯 IP-Adapter – Charakter-Referenzen

| Modell | Zielordner (ComfyUI) | Größe | Link |
|--------|---------------------|-------|------|
| **IP-Adapter Plus SDXL** (`ip-adapter-plus_sdxl.safetensors`) | `models/ipadapter/` | 0.6 GB | [Hugging Face](https://huggingface.co/h94/IP-Adapter) |
| **CLIP Vision** (`CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors`) | `models/clip_vision/` | 2.5 GB | [Hugging Face](https://huggingface.co/laion/CLIP-ViT-H-14-laion2B-s32B-b79K) |

### ⚡ Post-Processing

| Modell | Zielordner (ComfyUI) | Größe | Link |
|--------|---------------------|-------|------|
| **4x-UltraSharp** (Upscaler) | `models/upscale_models/` | 0.2 GB | [Hugging Face](https://huggingface.co/lokCX/4x-Ultrasharp) |
| **RIFE v4.7** (Frame Interpolation) | `models/upscale_models/` | 0.1 GB | [GitHub](https://github.com/hzwer/ECCV2022-RIFE) |

### 🔊 Audio-Modelle

| Modell | Installation | Link |
|--------|-------------|------|
| **Piper TTS (Deutsch)** | `pip install piper-tts` + Modell aus HuggingFace | [Hugging Face](https://huggingface.co/rhasspy/piper-voices/tree/main/de/de_DE) |
| **MusicGen Small** | `pip install audiocraft` | [Hugging Face](https://huggingface.co/facebook/musicgen-small) |
| **Whisper (base)** | `pip install openai-whisper` | [OpenAI GitHub](https://github.com/openai/whisper) |

### 📝 LLM (Drehbuch)

| Modell | Installation | Link |
|--------|-------------|------|
| **Llama 3.1 8B** (quantisiert, Q4_K_M) | `ollama pull llama3.1:8b` | [Ollama Library](https://ollama.com/library/llama3.1:8b) |
| **Mistral 7B** (Alternative) | `ollama pull mistral:7b` | [Ollama Library](https://ollama.com/library/mistral:7b) |

> **Gesamt:** ~19 GB für alle Modelle (einmalig herunterladen)

---

## 🚀 Schnellstart

### CLI-Modus

Eine Videogeschichte aus einer Textidee erstellen:

```bash
python main.py create "Ein mutiger Fuchs rettet seinen Freund aus einer Falle" --style cinematic --scenes 5
```

Mit benutzerdefinierten Optionen:

```bash
python main.py create "Eine epische Weltraum-Schlacht" \
    --style scifi \
    --scenes 8 \
    --duration 5 \
    --video-model hybrid \
    --no-upscale
```

### API-Modus

Den REST-API-Server starten:

```bash
python main.py api --port 8000
```

Dann via `curl` oder deiner Lieblings-HTTP-Client ein Projekt erstellen:

```bash
curl -X POST http://localhost:8000/api/projects \
  -H "Content-Type: application/json" \
  -d '{
    "idea": "Ein Detektiv löst einen mysteriösen Fall in Venedig",
    "style": "cinematic",
    "num_scenes": 5,
    "duration_per_scene": 5
}'
```

Status abfragen:

```bash
curl http://localhost:8000/api/projects/{project_id}
```

---

## 🏗️ Architektur-Überblick

### Datenfluss

```
[Text-Idee] → [Ollama LLM → Script (JSON)] → [Prompt Generator] → [ComfyUI API → Video-Clips] → [Post-Processing → Finales Video]
```

### 6 Module + Orchestrator

```
┌─────────────────────────────────────────────────────────────────┐
│                      Orchestrator (Pipeline)                     │
│  Koordiniert alle Schritte, Retry-Logic, Resume bei Fehlern      │
├──────────┬──────────┬──────────┬──────────┬──────────┬───────────┤
│   Modul A│   Modul B│   Modul C│  Modul D │  Modul E │  Modul F  │
│  Story & │  Prompt  │  ComfyUI │  Audio & │ DB & API │  Video    │
│  Script  │Generator │  Manager │  Subtitle│  (SQLite │ Assembler │
│  Engine  │          │          │  Pipeline│ + FastAPI)│           │
├──────────┴──────────┴──────────┴──────────┴──────────┴───────────┤
│                      config.yaml + workflows/*.json               │
└──────────────────────────────────────────────────────────────────┘
```

### Ordnerstruktur

```
Viedeocreation/
├── main.py                        # CLI + API Einstiegspunkt
├── config.yaml                    # Globale Konfiguration
├── requirements.txt               # Python-Abhängigkeiten
├── ARCHITEKTUR.md                 # Vollständige Systemarchitektur
├── README.md                      # Diese Datei
│
├── modules/                       # 6 Kernmodule
│   ├── story_engine.py            #   A: LLM-Drehbuch (Llama 3.1)
│   ├── prompt_generator.py        #   B: Prompt-Erstellung
│   ├── comfyui_manager.py         #   C: ComfyUI API-Steuerung
│   ├── audio_pipeline.py          #   D: TTS + Musik + SFX
│   ├── subtitle_generator.py      #   D: Untertitel (Whisper)
│   ├── video_assembler.py         #   D: Szenen zusammensetzen
│   └── orchestrator.py            #   F: Pipeline-Steuerung
│   └── database.py                #   E: SQLite-Datenbank
│
├── api/                           # FastAPI-REST-Schnittstelle
│   └── routes.py                  #    8 Endpunkte
│
├── workflows/                     # ComfyUI-Workflow-Vorlagen
│   ├── t2v_base.json              #    Text-to-Video
│   ├── i2v_base.json              #    Image-to-Video
│   └── full_pipeline.json         #    Komplett-Pipeline
│
├── characters/                    # Charakter-Referenzbilder
├── styles/                        # Style-Vorlagen
├── output/                        # Generierte Ausgaben
│   ├── scripts/                   #   Drehbücher (JSON)
│   ├── clips/                     #   Video-Clips
│   ├── audio/                     #   TTS, Musik, SFX
│   ├── subtitles/                 #   SRT-Dateien
│   └── final/                     #   Fertige Videos
└── temp/                          # Temporäre Dateien
```

---

## 💻 CLI-Referenz

| Kommando | Beschreibung |
|----------|-------------|
| `python main.py api` | Startet den FastAPI-Server |
| `python main.py create "Idee"` | Erstellt Projekt + startet Generierung |
| `python main.py status <id>` | Status eines Projekts abfragen |
| `python main.py list` | Alle Projekte auflisten |
| `python main.py result <id>` | Pfad zum finalen Video anzeigen |
| `python main.py options` | Verfügbare Optionen anzeigen |
| `python main.py logs <id>` | Logs eines Projekts anzeigen |

### create – Optionen

| Option | Werte | Standard |
|--------|-------|----------|
| `--style` | cinematic, anime, realistic, fantasy, horror, scifi | cinematic |
| `--scenes` | 1-20 | 5 |
| `--duration` | 3-10 (Sekunden) | 5 |
| `--video-model` | animatediff, cogvideox, hybrid | hybrid |
| `--no-tts` | - | TTS an |
| `--no-music` | - | Musik an |
| `--no-subtitles` | - | Untertitel an |
| `--no-upscale` | - | Upscaling an |

---

## 🌐 API-Referenz

| Endpunkt | Methode | Beschreibung |
|----------|---------|-------------|
| `/api/projects` | POST | Neues Projekt erstellen + starten |
| `/api/projects` | GET | Alle Projekte auflisten |
| `/api/projects/{id}` | GET | Detaillierten Status abfragen |
| `/api/projects/{id}/generate` | POST | Generierung (neu) starten |
| `/api/projects/{id}/result` | GET | Fertiges Video herunterladen |
| `/api/options` | GET | Verfügbare Optionen abfragen |
| `/api/characters` | GET | Charaktere auflisten |
| `/api/styles` | GET | Styles auflisten |

### API-Dokumentation (Swagger)

Nach dem Start des API-Servers unter: **http://127.0.0.1:8000/docs**

### Beispiel: Projekt erstellen

```json
POST /api/projects
{
    "idea": "Ein mutiger Fuchs rettet seinen Freund aus einer Falle",
    "style": "cinematic",
    "num_scenes": 5,
    "duration_per_scene": 5,
    "tts_enabled": true,
    "music_enabled": true,
    "subtitles_enabled": true,
    "upscale": true,
    "fps": 24,
    "video_model": "hybrid"
}
```

### Beispiel: Antwort

```json
{
    "id": "a1b2c3d4",
    "title": "Ein mutiger Fuchs rettet seinen Freund aus einer Fall...",
    "status": "created",
    "style": "cinematic",
    "created_at": "2026-05-05 15:30:00",
    "message": "Projekt wurde erstellt. Die Generierung läuft im Hintergrund."
}
```

---

## ⚙️ Konfiguration

Alle Einstellungen werden in `config.yaml` verwaltet:

```yaml
# Wichtige Konfigurationsparameter

server:
  host: "127.0.0.1"
  port: 8000

comfyui:
  host: "127.0.0.1"
  port: 8188
  timeout: 600

ollama:
  host: "127.0.0.1"
  port: 11434
  model: "llama3.1:8b"
  temperature: 0.8

models:
  base_model: "sd_xl_base_1.0.safetensors"
  base_model_type: "sdxl"  # sdxl, sd3.5, flux
  video_model: "animatediff"  # animatediff, cogvideox, hybrid

defaults:
  style: "cinematic"
  num_scenes: 5
  duration_per_scene: 5
  fps: 24
  upscale: true
  tts_enabled: true
  music_enabled: true
  subtitles_enabled: true
```

---

## 🗺️ Roadmap

Das Projekt befindet sich bei **~90% Code-Implementierung**. Die verbleibenden 10% sind Integrationstests/Durchläufe, die eine laufende ComfyUI- + Ollama-Infrastruktur voraussetzen.

### ✅ Bereits implementiert

- [x] Projektstruktur + Datenbank (SQLite)
- [x] Story Engine – Llama 3.1 → JSON-Drehbuch
- [x] Prompt Generator – Szenen → SD-Prompts
- [x] ComfyUI Manager – Workflow-Loader + API-Steuerung
- [x] Workflows (t2v, i2v, full pipeline)
- [x] Orchestrator – Pipeline-Steuerung mit Retry-Logic & Resume
- [x] Audio Pipeline – Piper TTS + MusicGen + FFmpeg-Fallback
- [x] Subtitle Generator – Whisper + SRT
- [x] Video Assembler – FFmpeg-Schnitt + Upscaling
- [x] REST API – FastAPI mit 8 Endpunkten
- [x] CLI – Vollständige Kommandozeilen-Steuerung
- [x] VRAM-Management – Sequentielles Laden/Entladen
- [x] Error-Handling – Retry (3 Versuche), exponentielles Backoff, Skip-Strategie

### 🔜 Phase 1: Basisfunktionalität absichern (Priorität: 🔴 Hoch)

- [ ] **Integrationstest 1:** Kompletten Durchlauf Text → 3 Video-Clips testen
- [ ] **Integrationstest 2:** Video mit Audio + Untertiteln rendern
- [ ] **Fehlerbehandlung:** Benutzerfreundlichere Fehlermeldungen
- [ ] **Dokumentation:** Fehlende Docstrings in den Modulen ergänzen

### 🔜 Phase 2: Stabilität & Performance (Priorität: 🟡 Mittel)

- [ ] **Resume-Funktion validieren:** Pipeline-Unterbrechung + Fortsetzung unter realen Bedingungen testen
- [ ] **VRAM-Profil erstellen:** Tatsächliche Speicherauslastung messen und optimieren
- [ ] **Caching:** Bereits generierte Szenen erkennen und wiederverwenden
- [ ] **Strukturiertes Logging:** Log-Level und Formate für bessere Fehlersuche vereinheitlichen
- [ ] **Config-Validierung:** Ungültige Konfigurationen frühzeitig erkennen

### 🔜 Phase 3: Qualität & Erweiterungen (Priorität: 🟢 Niedrig)

- [ ] **Style-Bibliothek:** Vordefinierte Charakter-Designs und Szenen-Vorlagen bereitstellen
- [ ] **Story-Vorlagen:** Genre-spezifische Handlungsbögen (Heldenreise, Mystery, Romanze, etc.)
- [ ] **Mehrere Sprachen:** TTS + Untertitel für Englisch, Französisch, Spanisch
- [ ] **Web-UI:** Einfaches Frontend zur Bedienung (Streamlit oder Gradio)
- [ ] **Docker-Compose:** Komplette Umgebung (ComfyUI + Ollama + App) als Container
- [ ] **Batch-Verarbeitung:** Mehrere Projekte parallel oder nacheinander generieren
- [ ] **Unit-Tests:** Automatisierte Tests für jedes Model schreiben

### 🔮 Phase 4: Fortgeschritten (Vision)

- [ ] **Charakterkonsistenz verbessern:** Face-ID-Erkennung + IP-Adapter-Feintuning für absolut konsistente Charaktere
- [ ] **Lange Videos:** Szenen-übergreifende Konsistenz durch Prompt-Weighting und Style-Locking
- [ ] **Benutzer-Feedback-Loop:** Generierte Videos bewerten → Modell-optimierung
- [ ] **Exportformate:** Optimierung für TikTok/YouTube Shorts/Instagram Reels (9:16, max 60s)
- [ ] **Multi-GPU-Support:** Verteilung der Modelle auf mehrere GPUs
- [ ] **Real-time Preview:** Vorschau während der Generierung

---

## 📄 Lizenz

Dieses Projekt ist unter der MIT-Lizenz lizenziert. Weitere Informationen finden Sie in der LICENSE-Datei.

---

## 🤝 Mitwirken

Beiträge sind willkommen! Bitte erstellen Sie einen Issue oder Pull Request.

1. Fork des Repositories
2. Neuen Branch erstellen (`git checkout -b feature/meine-idee`)
3. Änderungen committen (`git commit -m 'Add: meine Idee'`)
4. Branch pushen (`git push origin feature/meine-idee`)
5. Pull Request öffnen

---

<div align="center">
  <p>Erstellt mit ❤️ für KI-generierte Geschichten</p>
  <p>
    <a href="https://github.com/marexxxxxxx/ViedeoCreation">GitHub</a> ·
    <a href="ARCHITEKTUR.md">Architektur-Dokumentation</a>
  </p>
</div>
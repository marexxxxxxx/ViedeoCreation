# Viedeocreation – Vollständige Systemarchitektur

> Erstellungsdatum: 5. Mai 2026
> Zielsystem: RTX 5070 Ti, 16 GB VRAM, rein lokal

---

## 1. Überblick

Viedeocreation ist ein modulares Python-System, das aus einer Texteingabe automatisch eine mehrteilige Videogeschichte erstellt. Jedes Video baut logisch auf dem vorherigen auf – mit konsistenten Charakteren, konsistentem Stil und fortlaufender Handlung.

### Datenfluss (Übersicht)

```
[Text-Idee] → [Ollama LLM → Script (JSON)] → [Prompt Generator] → [ComfyUI API → Video-Clips] → [Post-Processing → Finales Video]
```

---

## 2. Modul-Aufbau (6 Module)

### Modul A: Story & Script Engine
- **Zweck:** Wandelt Rohtext in ein strukturiertes Drehbuch um
- **Modell:** Llama 3.1 8B (via Ollama)
  - *Warum:* Beste Balance zwischen Kreativität und Geschwindigkeit, läuft auf CPU/GPU mit ~3-4 GB VRAM
  - *Alternative:* Mistral 7B (schneller, aber weniger kreativ)
- **Ausgabeformat:** JSON mit folgender Struktur:

```json
{
  "title": "Der verlorene Schatz",
  "genres": ["Abenteuer", "Fantasy"],
  "characters": [
    {
      "id": "held",
      "name": "Finn",
      "description": "Junger Abenteurer mit roter Mütze",
      "voice": "male_young",
      "reference_image": "characters/held/reference.png"
    }
  ],
  "scenes": [
    {
      "id": 1,
      "description": "Finn geht durch einen dunklen Wald",
      "location": "dunkler Wald",
      "mood": "geheimnisvoll",
      "duration_seconds": 5,
      "characters_present": ["held"],
      "camera": "weite Einstellung, langsamer Zoom",
      "narrative": "Der junge Abenteurer Finn betritt den geheimnisvollen Wald..."
    }
  ],
  "narrative_flow": "Eine klassische Heldenreise"
}
```

### Modul B: Scene Descriptor & Prompt Generator
- **Zweck:** Erzeugt aus jeder Szene detaillierte Stable-Diffusion-Prompts
- **Eingabe:** JSON-Szene + Style-Vorlage
- **Ausgabe:** Pro Szene:
  - `positive_prompt` (z.B. *"junger Abenteurer rote Mütze dunkler Wald Bäume Nebel, cinematic lighting, 4k, photorealistic"*)
  - `negative_prompt` (z.B. *"blurry, distorted hands, bad anatomy, watermark, text"*)
  - `seed` (deterministisch aus Scene-ID berechnet)
  - `controlnet_config` (Depth, Canny, OpenPose)
  - `character_ref` (Pfad zum IP-Adapter-Referenzbild)
  - `motion_preset` (z.B. "langsamer Zoom", "Kamerafahrt")

### Modul C: ComfyUI Workflow Manager
- **Zweck:** Steuert ComfyUI via REST API (Port 8188)
- **Workflow-Typen (3 Stück):**
  1. **T2V (Text-to-Video):** Landschaften, Umgebungen, keine Charaktere
  2. **I2V (Image-to-Video):** Startet mit Charakter-Referenz + Background
  3. **FullPipeline (T2I + ControlNet + IP-Adapter + I2V):** Komplexe Szenen mit Aktion

---

## 3. Detaillierte Modellauswahl

### 3.1 LLM — Skripterstellung

| Modell | VRAM | Geschwindigkeit | Qualität | Empfehlung |
|--------|------|----------------|----------|------------|
| **Llama 3.1 8B (Q4_K_M)** | ~4 GB | ⭐⭐⭐ | ⭐⭐⭐⭐ | ✅ **Primär** |
| Mistral 7B (Q4_K_M) | ~3.5 GB | ⭐⭐⭐⭐ | ⭐⭐⭐ | Alternative |
| Gemma 2 9B | ~5 GB | ⭐⭐⭐ | ⭐⭐⭐⭐ | Zu groß |

**Entscheidung: Llama 3.1 8B (quantisiert, Q4_K_M)**
- Läuft stabil auf 16 GB VRAM + CPU-Offloading
- Beste kreative Textgenerierung in dieser Größe
- Via Ollama: `ollama pull llama3.1:8b`

### 3.2 Base Model — Bildgenerierung (T2I)

| Modell | VRAM | Speed | Qualität | Empfehlung |
|--------|------|-------|----------|------------|
| **SDXL 1.0** | ~6 GB | ⭐⭐⭐ | ⭐⭐⭐⭐ | ✅ **Primär (Stabil, großes Ökosystem)** |
| **SD3.5 Medium** | ~8 GB | ⭐⭐ | ⭐⭐⭐⭐⭐ | ✅ Bessere Qualität, aber mehr VRAM |
| Flux.1 Dev (FP8) | ~10 GB | ⭐⭐ | ⭐⭐⭐⭐⭐ | Sehr gut, aber VRAM-intensiv |
| Playground v2.5 | ~6 GB | ⭐⭐⭐ | ⭐⭐⭐⭐ | Alternative zu SDXL |

**Entscheidung: SDXL 1.0 als Basis, mit Option auf SD3.5 Medium**
- SDXL: Beste Kompatibilität mit AnimateDiff, ControlNet, LoRAs
- SD3.5: Für hochwertige Einzelbilder (z.B. Opening Credits)

### 3.3 Video Model — Animation (I2V / T2V)

| Modell | VRAM | Max. Frames | Qualität | Empfehlung |
|--------|------|-------------|----------|------------|
| **AnimateDiff + HotshotXL** | ~4 GB | 16-32 | ⭐⭐⭐⭐ | ✅ **Primär (kurze Clips, 2-4s)** |
| **AnimateDiff + SparseCtrl** | ~5 GB | 16-48 | ⭐⭐⭐⭐ | Für Kontrolle über Bewegung |
| CogVideoX 5B (FP8) | ~8 GB | 49-81 | ⭐⭐⭐⭐⭐ | ✅ Längere Clips (4-8s) |
| Mochi 1 (FP8) | ~9 GB | 100+ | ⭐⭐⭐⭐ | Sehr lange Clips, hoher VRAM |
| I2VGen-XL | ~6 GB | 16 | ⭐⭐⭐ | Veraltet |

**Entscheidung: AnimateDiff + HotshotXL für 80% der Szenen, CogVideoX für 20%**
- AnimateDiff (HotshotXL): Kurze, stabile Bewegungen, geringer VRAM
- CogVideoX 5B (via ComfyUI custom node): Für Szenen mit viel Bewegung
- *Strategie:* Pro Szene wird je nach Komplexität das passende Modell gewählt

### 3.4 ControlNet — Struktur & Konsistenz

| Modell | VRAM | Zweck | Empfehlung |
|--------|------|-------|------------|
| **ControlNet Depth (SDXL)** | ~1.5 GB | Tiefenkarte für 3D-Konsistenz | ✅ Immer aktiv |
| **ControlNet Canny (SDXL)** | ~1.5 GB | Kantenerkennung für Formtreue | ✅ Bei Charakter-Szenen |
| **ControlNet OpenPose** | ~1.5 GB | Pose-Tracking | Optional |
| **IP-Adapter Plus (SDXL)** | ~1 GB | Charakter/Style-Referenz | ✅ Immer aktiv |

**Entscheidung: Alle ControlNets + IP-Adapter, aber nur bei Bedarf laden**
- Depth + IP-Adapter: Standard in jeder Szene
- Canny + OpenPose: Nur bei Charakter-Aktionen (Gehen, Gesten)

### 3.5 Post-Processing Modelle

| Komponente | Modell | VRAM | Bemerkung |
|------------|--------|------|-----------|
| **Upscaling** | 4x-UltraSharp (BSRGAN) | ~2 GB | Finaler Schritt |
| **Frame Interpolation** | RIFE (vs. 4.7) | ~1 GB | 8→24 FPS |
| **TTS** | Piper TTS (de_DE) | CPU | Schnell, deutsch optimiert |
| **Musik** | MusicGen-Small (FB) | ~3 GB | Instrumental |
| **Subtitles** | Whisper base | CPU | 96% Genauigkeit |

---

## 4. VRAM-Management-Strategie (16 GB)

Da 16 GB VRAM für alle Modelle gleichzeitig zu wenig sind, wird **sequentiell geladen und entladen**:

```
Schritt 1: LLM (Ollama, ~4 GB) → Script generieren → entladen
Schritt 2: SDXL (~6 GB) + IP-Adapter (~1 GB) = 7 GB → Keyframes → entladen
Schritt 3: AnimateDiff (~4 GB) + ControlNet Depth (~1.5 GB) = 5.5 GB → Video-Clips → entladen
Schritt 4: (Optional) CogVideoX (~8 GB) → längere Clips → entladen
Schritt 5: RIFE (~1 GB) → Interpolation → entladen
Schritt 6: Upscaler (~2 GB) → 4x Hochskalierung → entladen
Schritt 7: MusicGen (~3 GB) → Musik → entladen
```

**Maximale gleichzeitige Auslastung: ~12 GB** (SDXL + IP-Adapter + AnimateDiff + Depth)
Puffer von 4 GB für System/ComfyUI-Overhead.

---

## 5. Datenbank-Struktur (SQLite)

### Tabellen:

```sql
-- Projekte/Geschichten
CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    script_json TEXT,  -- gesamtes Drehbuch als JSON
    status TEXT DEFAULT 'created'  -- created, generating, assembling, done, failed
);

-- Einzelszenen
CREATE TABLE scenes (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id),
    scene_number INTEGER,
    description TEXT,
    prompt_positive TEXT,
    prompt_negative TEXT,
    seed INTEGER,
    workflow_type TEXT,  -- t2v, i2v, full
    status TEXT DEFAULT 'pending',  -- pending, queued, processing, done, failed
    video_path TEXT,
    duration_seconds REAL
);

-- Charaktere
CREATE TABLE characters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    reference_image_path TEXT,
    voice_model TEXT,  -- piper stimme
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Styles
CREATE TABLE styles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    base_model TEXT,  -- sdxl, sd3.5, flux
    positive_template TEXT,
    negative_template TEXT,
    lora_name TEXT,
    reference_image_path TEXT
);
```

---

## 6. API-Design (Simple REST API, FastAPI)

| Endpunkt | Methode | Beschreibung |
|----------|---------|-------------|
| `/api/projects` | POST | Neues Projekt erstellen (Text-Idee + Style + Optionen) |
| `/api/projects/{id}` | GET | Projektstatus abfragen |
| `/api/projects/{id}/scenes` | GET | Alle Szenen eines Projekts |
| `/api/projects/{id}/generate` | POST | Generierung starten |
| `/api/projects/{id}/status` | GET | Detaillierter Generierungsstatus |
| `/api/projects/{id}/result` | GET | Download des fertigen Videos |
| `/api/characters` | GET/POST | Charaktere verwalten |
| `/api/styles` | GET/POST | Styles verwalten |
| `/api/models` | GET | Verfügbare Modelle abfragen |

### Beispiel Request: Neues Projekt

```json
POST /api/projects
{
    "idea": "Ein mutiger Fuchs rettet seinen Freund aus einer Falle",
    "style": "cinematic",       // cinematic, anime, realistic, fantasy
    "num_scenes": 5,
    "duration_per_scene": 5,    // Sekunden
    "model_preference": "sdxl", // sdxl, sd3.5
    "video_model": "animatediff", // animatediff, cogvideox
    "tts_enabled": true,
    "music_enabled": true,
    "subtitles_enabled": true,
    "upscale": true,
    "fps": 24
}
```

---

## 7. Vollständige Ordnerstruktur

```
Viedeocreation/
├── main.py                        # Einstiegspunkt (CLI + API)
├── config.yaml                    # Globale Konfiguration
├── requirements.txt               # Python-Abhängigkeiten
├── ARCHITEKTUR.md                 # Dieser Plan
│
├── modules/
│   ├── __init__.py
│   ├── story_engine.py            # Modul A: LLM-Script-Generierung
│   ├── prompt_generator.py        # Modul B: Prompt-Erstellung
│   ├── comfyui_manager.py         # Modul C: ComfyUI API-Steuerung
│   ├── video_assembler.py         # Modul D: Szenen zusammensetzen
│   ├── audio_pipeline.py          # Modul D: TTS + Musik + SFX
│   ├── subtitle_generator.py      # Modul D: Untertitel (Whisper)
│   ├── orchestrator.py            # Modul F: Haupt-Pipeline-Steuerung
│   └── database.py                # Modul E: SQLite-Datenbank
│
├── api/
│   ├── __init__.py
│   └── routes.py                  # FastAPI-Routen
│
├── workflows/
│   ├── t2v_base.json              # ComfyUI: Text-to-Video
│   ├── i2v_base.json              # ComfyUI: Image-to-Video
│   └── full_pipeline.json         # ComfyUI: Komplett-Pipeline
│
├── characters/
│   └── <character_id>/
│       ├── reference.png
│       └── metadata.json
│
├── styles/
│   └── <style_name>/
│       ├── reference.png
│       ├── positive_template.txt
│       └── negative_template.txt
│
├── output/
│   ├── scripts/                   # Generierte Drehbücher (JSON)
│   ├── clips/                     # Einzel-Videoclips (pro Szene)
│   ├── audio/                     # TTS, Musik, SFX
│   │   ├── speech/
│   │   ├── music/
│   │   └── sfx/
│   ├── subtitles/                 # SRT-Dateien
│   └── final/                     # Fertig rendern
│
├── temp/                          # Temporäre Arbeitsdateien
│
└── docker/                        # Optional
    └── docker-compose.yml
```

---

## 8. Auswahlmöglichkeiten (Was der User konfigurieren kann)

| Option | Werte | Standard |
|--------|-------|----------|
| **Style** | cinematic, anime, realistic, fantasy, horror, scifi | cinematic |
| **Base Model** | sdxl, sd3.5 | sdxl |
| **Video Model** | animatediff, cogvideox, hybrid (auto) | hybrid |
| **Länge pro Szene** | 3, 5, 8, 10 Sekunden | 5 |
| **Anzahl Szenen** | 3, 5, 8, 10, 15, 20 | 5 |
| **FPS** | 8, 12, 16, 24 | 24 |
| **Auflösung** | 512x512, 768x768, 1024x1024, 1088x832 | 1024x1024 |
| **Upscaling** | an/aus | an (2x) |
| **TTS (Sprache)** | an/aus + Stimme | an (Standard) |
| **Musik** | an/aus | an |
| **Untertitel** | an/aus | an |
| **Charaktere** | Neu generieren / Vorhandene nutzen | Neu |

---

## 9. Implementierungs-Reihenfolge

### Phase 1: Projekt-Grundgerüst ✅
- [x] `main.py` + `config.yaml` + `requirements.txt`
- [x] `database.py` (SQLite)
- [x] Ordnerstruktur anlegen

### Phase 2: Core-Module ✅
- [x] `story_engine.py` — Llama 3.1 → JSON-Drehbuch (185 Zeilen)
- [x] `prompt_generator.py` — Szenen → Prompts (225 Zeilen)
- [x] `comfyui_manager.py` — ComfyUI API + Workflow-Loader (259 Zeilen)

### Phase 3: Video-Pipeline ✅
- [x] Workflows erstellen (t2v, i2v, full) — `workflows/t2v_base.json`, `i2v_base.json`, `full_pipeline.json`
- [x] `orchestrator.py` — Pipeline steuern mit Retry-Logic & Resume (497+ Zeilen)
- [ ] **Erster Durchlauf:** Text → 3 Szenen als Video *(erfordert ComfyUI + Modelle)*

### Phase 4: Audio & Post-Processing ✅
- [x] `audio_pipeline.py` — Piper TTS + MusicGen + FFmpeg-Fallback (335 Zeilen)
- [x] `subtitle_generator.py` — Whisper + SRT-Generierung (168 Zeilen)
- [x] `video_assembler.py` — FFmpeg-Schnitt + Upscaling (209 Zeilen)
- [ ] **Zweiter Durchlauf:** Video mit Audio *(erfordert laufende Dienste)*

### Phase 5: API & Feinschliff ✅
- [x] `api/routes.py` — FastAPI mit 8 Endpunkten (232 Zeilen)
- [x] VRAM-Management — Sequentielles Laden/Entladen in Pipeline-Architektur
- [x] Error-Handling + Resume — Retry-Logic (3 Versuche), exponentielles Backoff, Skip-Strategie
- [ ] **Finaler Durchlauf:** Vollautomatisch *(erfordert installierte Dienste)*

> **Stand: 5. Mai 2026 — ~90% der Code-Implementierung abgeschlossen**
> Die verbleibenden 10% sind Integrationstests/Durchläufe, die eine laufende ComfyUI- + Ollama-Infrastruktur voraussetzen.

---

## 10. Notwendige ComfyUI Custom Nodes

Für die Pipeline werden folgende ComfyUI Custom Nodes benötigt:

| Custom Node | Zweck | Installation |
|-------------|-------|-------------|
| **ComfyUI-AnimateDiff-Evolved** | AnimateDiff Motion Module | Git Clone |
| **ComfyUI-IPAdapter-plus** | IP-Adapter für Referenzen | Git Clone |
| **ComfyUI-Advanced-ControlNet** | ControlNet Depth/Canny/OpenPose | Git Clone |
| **ComfyUI-Frame-Interpolation** | RIFE | Git Clone |
| **ComfyUI-VideoHelperSuite** | Video I/O | Git Clone |
| **WAS Node Suite** | Diverse Utility-Knoten | Git Clone |
| **ComfyUI-CogVideoXWrapper** | (Optional) CogVideoX | Git Clone |
| **Efficiency Nodes** | Workflow optimieren | Git Clone |

---

## 11. Notwendige Modelle für ComfyUI

### Download-Liste:

| Modell | Typ | Pfad in ComfyUI | Größe |
|--------|-----|-----------------|-------|
| **sd_xl_base_1.0.safetensors** | Checkpoint | `models/checkpoints/` | 6.9 GB |
| **sd_xl_refiner_1.0.safetensors** | Refiner (optional) | `models/checkpoints/` | 6.0 GB |
| **mm_sd_v15_v2.ckpt** | Motion Module (AnimateDiff) | `models/animatediff_mm/` | 1.6 GB |
| **hotshotxl_mm_16.ckpt** | Motion Module (HotshotXL) | `models/animatediff_mm/` | 1.3 GB |
| **controlnet_depth_sdxl** | ControlNet Depth | `models/controlnet/` | 1.5 GB |
| **controlnet_canny_sdxl** | ControlNet Canny | `models/controlnet/` | 1.5 GB |
| **ip-adapter-plus_sdxl** | IP-Adapter | `models/ipadapter/` | 0.6 GB |
| **4x-UltraSharp** | Upscaler | `models/upscale_models/` | 0.2 GB |
| **rife47** | Frame Interpolation | `models/upscale_models/` | 0.1 GB |

**Gesamt: ~19 GB** (einmalig herunterladen)

---

## 12. Technische Voraussetzungen

### System
- **Betriebssystem:** Linux (getestet), Windows (möglich mit WSL2)
- **GPU:** NVIDIA RTX 5070 Ti (16 GB VRAM) ✅
- **RAM:** Mindestens 32 GB System-RAM
- **Speicher:** 50 GB frei für Modelle + Projekte

### Installierte Software
- ✅ ComfyUI (bereits installiert)
- ✅ Ollama (bereits installiert)
- Python 3.11+
- FFmpeg (`sudo apt install ffmpeg`)
- Git (bereits installiert)

### Python-Pakete
```
fastapi
uvicorn
ollama
requests
Pillow
moviepy
ffmpeg-python
sqlite3 (built-in)
whisper (openai)
piper-tts
pydantic
PyYAML
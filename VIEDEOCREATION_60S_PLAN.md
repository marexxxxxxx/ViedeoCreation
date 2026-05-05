# 📐 Viedeocreation 60s-Plan

**Ziel:** Aus dem bestehenden Projekt (Kurzclips bis 4s) eine Pipeline für **1-Minuten-Videos mit konsistenten Charakteren** auf einer **RTX 5070 Ti (16 GB VRAM)** zu machen – rein lokal, rein via ComfyUI REST API.

> **Strategie:** Iterative Generierung – Szene für Szene, Sub-Clip für Sub-Clip – mit manuellen oder automatischen Pausen zwischen Iterationen. Kein 60s-Durchlauf in einem Stück (VRAM-Limit).

---

## 📋 Inhaltsverzeichnis

- [1. Problem-Analyse (mit Code-Referenzen)](#1-problem-analyse-mit-code-referenzen)
- [2. Iterative Generierungsstrategie](#2-iterative-generierungsstrategie)
- [3. Neue Module & Code-Änderungen](#3-neue-module--code-änderungen)
  - [3.1 `modules/temporal_manager.py` (NEU)](#31-modulestemporal_managergy-neu)
  - [3.2 `modules/comfyui_60s_api.py` (NEU)](#32-modulescomfyui_60s_apigy-neu)
  - [3.3 `modules/orchestrator.py` – Erweiterungen](#33-modulesorchestratopy--erweiterungen)
  - [3.4 `modules/video_assembler.py` – Erweiterungen](#34-modulesvideo_assemblerpy--erweiterungen)
  - [3.5 `modules/prompt_generator.py` – Erweiterungen](#35-modulesprompt_generatorpy--erweiterungen)
  - [3.6 `config.yaml` – Neue Blöcke](#36-configyaml--neue-blöcke)
  - [3.7 `workflows/long_t2v.json` (NEU)](#37-workflowslong_t2vjson-neu)
  - [3.8 `workflows/temporal_bridge.json` (NEU)](#38-workflowstemporal_bridgejson-neu)
- [4. ComfyUI REST API Kommunikation (detailliert)](#4-comfyui-rest-api-kommunikation-detailliert)
- [5. Risiko-Bewertung](#5-risiko-bewertung)
- [6. Implementierungs-Reihenfolge (5 Iterationen)](#6-implementierungs-reihenfolge-5-iterationen)
- [7. Design-Entscheidungen](#7-design-entscheidungen)
- [8. Benchmark & Erwartungen](#8-benchmark--erwartungen)

---

## 1. Problem-Analyse (mit Code-Referenzen)

### Problem 1: 32-Frame-Hardcap

```python
# comfyui_manager.py, Zeile 78-82 – der kritische Code
fps = 8  # AnimateDiff Basis-FPS
target_frames = duration * fps
inputs["frames"] = min(int(target_frames), 32)  # ← HARD CAP!
```

| Modell | Max Frames | Bei 8 fps | Bei 24 fps |
|--------|-----------|-----------|-----------|
| AnimateDiff | 32 | **4 Sekunden** | 1.3 Sekunden |
| CogVideoX 5B (FP8) | 81 | **~10 Sekunden** | 3.4 Sekunden |
| Benötigt für 60s | 1440 | – | **60 Sekunden** |

**Konsequenz:** Für 60 Sekunden braucht man entweder:
- 15 AnimateDiff-Clips à 4 Sekunden (aneinandergereiht)
- 6 CogVideoX-Clips à 10 Sekunden (besser, aber VRAM-intensiver)

### Problem 2: Keine szenenübergreifende Kohärenz

```python
# orchestrator.py, Zeile 240-320 – _step_video_generation
# Jede Szene wird komplett isoliert verarbeitet:
for scene in scenes:
    result = self.comfyui.generate_scene(prompt_data, scene["workflow_type"])
    # Kein Bezug zu vorheriger Szene!
```

**Auswirkungen:**
- Charaktere sehen in Szene 1 und 2 ähnlich (dank IP-Adapter), aber nie identisch
- Beleuchtung, Kamerawinkel, Farbpalette ändern sich zwischen Szenen
- Bewegungssprünge zwischen Szenen sind unvermeidbar

### Problem 3: Fehlende Temporal-Smoothing

```python
# video_assembler.py, Zeile 106-133 – _assemble_with_fades
# Die Methode ist ein TODO:
# TODO: Komplexere Crossfade-Implementierung
# Für jetzt: Einfaches Concat
```

### Problem 4: Keine Frame-Überlappung zwischen Sub-Clips

```python
# comfyui_manager.py, Zeile 212-259 – generate_scene()
# Jeder Aufruf erzeugt einen eigenständigen Clip ohne Kontext:
def generate_scene(self, prompt_data, workflow_type="t2v"):
    workflow = self._load_workflow(workflow_type)
    workflow = self._inject_prompts(workflow, prompt_data)
    prompt_id = self.queue_prompt(workflow)
    # Kein Bezug zu vorherigen Generierungen!
```

---

## 2. Iterative Generierungsstrategie

Da 60 Sekunden nicht in einem Durchlauf machbar sind (VRAM, Zeit, Qualität), wird **Szene für Szene** generiert – mit Pausen und manueller Kontrolle.

### Generierungs-Ablauf

```
ITERATION 1:  Llama 3.1 → JSON-Drehbuch (12 Szenen)       → ~30s
ITERATION 2:  Szene 1 generieren (5s Clip + Keyframes)     → ~3 Min.
ITERATION 3:  Bridge von Szene 1→2 + Szene 2 generieren    → ~4 Min.
ITERATION 4:  Bridge 2→3 + Szene 3 generieren              → ~4 Min.
...
ITERATION 13: Bridge 11→12 + Szene 12 generieren           → ~4 Min.
ITERATION 14: Audio generieren (TTS + Musik)               → ~2 Min.
ITERATION 15: Final Cut (alle Clips + Audio + Subtitles)   → ~5 Min.
--------------------------------------------------------------
GESAMT: ~60 Minuten Generierungszeit (mit 2-5 Min. Pausen pro Iteration)
```

### Automatisierte Aufteilung

```python
# NEU in orchestrator.py
def generate_60s_iterative(self, project_id: str, options: dict):
    """
    Generiert ein 60s-Video iterativ – Szene für Szene.
    
    - Jede Iteration generiert EINE Szene + Bridge von vorheriger
    - Nach jeder Iteration: VRAM freigeben + optional manuelle Pause
    - Bei Fehlern: Automatischer Retry (3 Versuche) + manuelles Eingreifen
    
    Parameter (options):
    - target_duration: 60 (Sekunden)
    - interactive: True (Pause zwischen Szenen für Qualitätskontrolle)
    - scene_count: auto (berechnet aus target_duration / duration_per_scene)
    """
    scenes = self.db.get_scenes(project_id)
    fps = options.get("fps", 8)
    target_duration = options.get("target_duration", 60)
    scene_count = len(scenes)
    duration_per_scene = target_duration / max(1, scene_count)
    
    # Temporal Manager initialisieren
    from modules.temporal_manager import TemporalManager
    temporal_mgr = TemporalManager()
    
    # ComfyUI 60s API Client initialisieren
    from modules.comfyui_60s_api import ComfyUI60sAPI, WorkflowPriority
    api_client = ComfyUI60sAPI(
        host=self.config["comfyui"]["host"],
        port=self.config["comfyui"]["port"],
        timeout=600,
        output_dir=self.config["paths"]["clips_dir"]
    )
    
    # Callbacks
    api_client.on_progress = lambda msg: self.db.log(project_id, "comfyui_60s", msg)
    api_client.on_complete = lambda item, paths: self.db.log(
        project_id, "comfyui_60s", f"✅ Szene {item.scene_number}, Clip {item.clip_index} fertig"
    )
    api_client.on_fail = lambda scene, clip, err: self.db.log(
        project_id, "comfyui_60s", f"❌ Szene {scene}, Clip {clip}: {err}", level="error"
    )
    
    # Queue-Überwachung starten
    api_client.start_monitoring(interval=2.0)
    
    all_clips = []
    last_scene_path = None
    
    for i, scene in enumerate(scenes):
        scene_num = scene["scene_number"]
        print(f"\n{'='*60}")
        print(f"  Iteration {i+1}/{scene_count}: Szene {scene_num}")
        print(f"{'='*60}")
        
        # 1. Temporalen Kontext aus vorheriger Szene extrahieren
        if last_scene_path and temporal_mgr:
            style_vector = temporal_mgr.extract_style_vector(last_scene_path)
            temporal_context = temporal_mgr.build_temporal_prompt_context(
                {"characters_present": scene.get("characters_present", [])},
                {"style_vector": style_vector, "camera": scene.get("camera", "")}
            )
        else:
            temporal_context = {}
        
        # 2. Prompt vorbereiten
        prompt_data = {
            "prompt_positive": scene["prompt_positive"],
            "prompt_negative": scene["prompt_negative"],
            "seed": scene["seed"],
            "duration_seconds": duration_per_scene,
            "motion_config": {"motion_scale": 1.0, "zoom": 1.0},
            "temporal_prompt_context": temporal_context.get("style_inheritance", ""),
            "clip_index": 0,
        }
        
        # 3. Workflow laden (CogVideoX wenn möglich, sonst AnimateDiff)
        workflow_type = scene["workflow_type"]
        workflow_json = self._load_60s_workflow(workflow_type)
        if not workflow_json:
            print(f"  ⚠️ Kein 60s-Workflow für {workflow_type}, verwende Standard")
            continue
        
        # 4. Cascading-Aufteilung berechnen
        target_frames = int(duration_per_scene * fps)
        cascades = temporal_mgr.cascade_frame_sequence(
            target_frames, available_vram_gb=12.0
        )
        print(f"  📊 {len(cascades)} Sub-Clips (jeweils ~{cascades[0]['end_frame'] - cascades[0]['start_frame']} Frames)")
        
        # 5. Generierung starten
        scene_clips = api_client.generate_cascaded_scene(
            scene_number=scene_num,
            prompt_data=prompt_data,
            cascades=cascades,
            workflow_json=workflow_json,
            temporal_condition_path=last_scene_path
        )
        
        if scene_clips:
            for clip_path in scene_clips:
                all_clips.append({
                    "scene_number": scene_num,
                    "clip_path": clip_path,
                    "is_bridge": False,
                })
            
            # Letzten Clip für temporale Konditionierung merken
            last_scene_path = scene_clips[-1]
        else:
            print(f"  ❌ Keine Clips für Szene {scene_num} generiert!")
            if options.get("interactive", True):
                input("  🔴 Drücke Enter, um zur nächsten Szene zu wechseln...")
        
        # 6. Bridge generieren (Übergang zur nächsten Szene)
        if i < scene_count - 1 and last_scene_path:
            next_scene = scenes[i + 1]
            bridge_path = api_client.generate_temporal_bridge(
                source_scene_path=last_scene_path,
                target_prompt=next_scene.get("prompt_positive", ""),
                scene_number=scene_num
            )
            
            if bridge_path:
                all_clips.append({
                    "scene_number": scene_num,
                    "clip_path": bridge_path,
                    "is_bridge": True,
                    "bridge_to": scene_num + 1,
                })
                print(f"  🌉 Bridge von Szene {scene_num} → {scene_num + 1} fertig")
        
        # 7. VRAM-Reinigung
        self._cleanup_vram()
        
        # 8. Benutzer-Pause (optional)
        if options.get("interactive", True) and i < scene_count - 1:
            elapsed = (i + 1) * duration_per_scene
            remaining = (scene_count - i - 1) * duration_per_scene
            print(f"\n  📊 Fortschritt: {elapsed:.0f}s / {target_duration:.0f}s ({elapsed/target_duration*100:.0f}%)")
            print(f"  ⏳ Noch ~{remaining:.0f}s zu generieren ({scene_count - i - 1} Szenen)")
            user_input = input("  ▶️ Enter für nächste Szene, 'q' zum Abbrechen: ")
            if user_input.lower() == 'q':
                print("  ⏹️ Generierung abgebrochen.")
                break
    
    # Queue-Überwachung stoppen
    api_client.stop_monitoring()
    
    print(f"\n✅ Alle {len(all_clips)} Clips generiert!")
    return all_clips


def _cleanup_vram(self):
    """Gründliche VRAM-Reinigung zwischen Iterationen."""
    import gc
    import torch
    import time
    
    try:
        # ComfyUI Queue leeren
        import requests
        requests.post("http://127.0.0.1:8188/queue", json={"clear": True}, timeout=5)
    except:
        pass
    
    gc.collect()  # Python Garbage Collection
    
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.synchronize()
    
    time.sleep(2)  # GPU Abkühlpause


def _load_60s_workflow(self, workflow_type: str) -> Optional[dict]:
    """
    Lädt den passenden 60s-Workflow.
    
    Priorität:
    1. workflows/long_t2v.json (für 60s optimiert)
    2. workflows/t2v_base.json (Standard-Fallback)
    3. CogVideoX-Version wenn VRAM > 6 GB frei
    """
    from pathlib import Path
    import json
    
    # Prüfe VRAM
    vram_free = self._get_free_vram()
    
    # CogVideoX für lange Clips (10s) – aber nur wenn VRAM reicht
    if vram_free > 8 and workflow_type in ("t2v", "i2v"):
        path = Path("workflows") / f"long_{workflow_type}.json"
        if path.exists():
            with open(path) as f:
                return json.load(f)
    
    # Fallback: Standard-Workflow
    path = Path("workflows") / f"{workflow_type}_base.json"
    if path.exists():
        with open(path) as f:
            workflow = json.load(f)
        # Batch-Größe erhöhen
        for node_id, node in workflow.items():
            if isinstance(node, dict):
                inputs = node.get("inputs", {})
                if "batch_size" in inputs:
                    inputs["batch_size"] = min(32, 16 * int(vram_free / 4))
                if "frame_count" in inputs:
                    inputs["frame_count"] = min(64, 16 * int(vram_free / 4))
        return workflow
    
    return None


def _get_free_vram(self) -> float:
    """Ermittelt freien VRAM in GB via nvidia-smi."""
    import subprocess
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        free_mb = float(result.stdout.strip().split('\n')[0])
        return free_mb / 1024  # GB
    except:
        return 12.0  # Fallback
```

---

## 3. Neue Module & Code-Änderungen

### 3.1 `modules/temporal_manager.py` (NEU)

```python
"""Viedeocreation - Temporal Manager
Verwaltet szenenübergreifende Konsistenz, Frame-Cascading und Color-Matching.

Dieses Modul ist der Kern für konsistente 60s-Videos:
- Extrahiert Style-Vektoren aus generierten Frames
- Erzeugt Prompt-Kontext für nahtlose Szenenübergänge
- Berechnet Frame-Cascading-Aufteilung (VRAM-bewusst)
- Führt Color-Matching zwischen Clips durch
"""

import cv2
import numpy as np
import json
from pathlib import Path
from typing import Optional


class TemporalManager:
    """Zentrale Instanz für temporale Konsistenz zwischen Szenen."""
    
    def __init__(self):
        self.last_frames: dict[int, np.ndarray] = {}  # scene_id → letzte Frames
        self.style_vectors: dict[int, dict] = {}       # scene_id → Farb-/Style-Vektor
        self.active_character_states: dict[str, dict] = {}  # char_id → Pose/Blick
    
    def extract_style_vector(self, frames_path: str) -> dict:
        """
        Extrahiert aus den letzten N Frames einer Szene:
        - Durchschnittliche Farbpalette (HSV-Histogramm)
        - Durchschnittliche Helligkeit
        - Dominante Kontraste
        - Color-Temperature (warm/kalt)
        
        Verwendet OpenCV (cv2) für Histogram-Analyse.
        
        Args:
            frames_path: Pfad zur Videodatei
            
        Returns:
            Dict mit hue_mean, saturation_mean, value_mean, dominant_colors
        """
        frames = self._load_last_frames(frames_path, count=4)
        if not frames:
            return {}
        
        hsv_means = []
        for frame in frames:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hsv_means.append(cv2.mean(hsv)[:3])
        
        avg_hsv = np.mean(hsv_means, axis=0)
        
        return {
            "hue_mean": float(avg_hsv[0]),
            "saturation_mean": float(avg_hsv[1]),
            "value_mean": float(avg_hsv[2]),
            "dominant_colors": self._get_dominant_colors(frames[-1]),
            "is_dark": float(avg_hsv[2]) < 80,
            "is_warm": float(avg_hsv[0]) < 30 or float(avg_hsv[0]) > 150,
        }
    
    def build_temporal_prompt_context(self, current_scene: dict,
                                       previous_scene_data: Optional[dict] = None) -> dict:
        """
        Erzeugt Prompt-Erweiterungen für temporale Konsistenz.
        
        Aus dem Style-Vektor der vorherigen Szene werden natürliche
        Sprachbeschreibungen generiert, die in den positiven Prompt
        der nächsten Szene eingefügt werden.
        
        Beispiel-Output:
        {
            "style_inheritance": "gleiche warme Beleuchtung, gleicher 
                                  leichter Kontrast, gleiche goldene Farbpalette",
            "camera_continuity": "fortsetzung der leichten Kamerafahrt von links",
            "character_pose": "gleiche Körperhaltung, Blickrichtung leicht nach rechts",
        }
        """
        if not previous_scene_data:
            return {}
        
        style = previous_scene_data.get("style_vector", {})
        camera = previous_scene_data.get("camera", "")
        
        context = {}
        
        # Style-Vererbung
        if style:
            hints = []
            if style.get("is_dark"):
                hints.append("gleiche dunkle Atmosphäre")
            if style.get("is_warm"):
                hints.append("gleiche warme Beleuchtung")
            if style.get("value_mean", 128) > 150:
                hints.append("gleiche helle Beleuchtung")
            if style.get("saturation_mean", 50) > 100:
                hints.append("gleiche satte Farben")
            
            # Dominante Farben als Prompt einweben
            colors = style.get("dominant_colors", [])
            if colors:
                color_names = self._color_names_from_rgb(colors[0]) if len(colors) > 0 else ""
                if color_names:
                    hints.append(f"gleiche {color_names} Farbpalette")
            
            if hints:
                context["style_inheritance"] = ", ".join(hints)
        
        # Kamera-Kontinuität
        if camera:
            context["camera_continuity"] = f"fortsetzung der {camera}"
        
        return context
    
    def cascade_frame_sequence(self, scene_frames: int,
                                 available_vram_gb: float = 12.0) -> list[dict]:
        """
        Berechnet die optimale Aufteilung einer langen Szene in mehrere
        ComfyUI-Durchläufe (Cascading).
        
        Berechnungslogik:
        - available_vram_gb bestimmt die max Batch-Größe
        - Überlappung von 8 Frames zwischen Sub-Clips für nahtlose Übergänge
        - Letzter Clip kann kleiner sein (Rest-Frames)
        
        Args:
            scene_frames: Gewünschte Gesamt-Frame-Anzahl (z.B. 80 für 10s @ 8fps)
            available_vram_gb: Verfügbarer VRAM (abzüglich Base Model)
            
        Returns:
            [
                {"start": 0, "end": 31, "overlap_prev": 0, "overlap_next": 8},
                {"start": 24, "end": 55, "overlap_prev": 8, "overlap_next": 8},
                ...
            ]
        """
        max_batch = self._estimate_max_batch(available_vram_gb)
        overlap = 8  # 8 Frames Überlapp (1s @ 8fps)
        step = max_batch - overlap
        
        if step <= 0:
            step = max_batch // 2
            overlap = max_batch // 4
        
        cascades = []
        current_start = 0
        
        while current_start < scene_frames:
            end = min(current_start + max_batch, scene_frames)
            
            overlap_prev = overlap if current_start > 0 else 0
            overlap_next = overlap if end < scene_frames else 0
            
            cascades.append({
                "start_frame": current_start,
                "end_frame": end,
                "overlap_prev": overlap_prev,
                "overlap_next": overlap_next,
                "frame_count": end - current_start,
            })
            
            current_start += step
        
        return cascades
    
    def color_match_frames(self, source_frames: list[np.ndarray],
                           target_frames: list[np.ndarray]) -> list[np.ndarray]:
        """
        Gleicht Farben zwischen zwei Clip-Sätzen an.
        Verwendet Histogram-Matching (Histogram-Spezifikation).
        
        Ermöglicht: Clip 1 und Clip 2 derselben Szene haben identische
        Farbgebung, auch wenn ComfyUI leichte Varianz erzeugt hat.
        """
        matched = []
        for src, tgt in zip(source_frames, target_frames):
            matched.append(self._histogram_match(src, tgt))
        return matched
    
    # --- Private Hilfsmethoden ---
    
    def _load_last_frames(self, video_path: str, count: int = 4) -> list[np.ndarray]:
        """Lädt die letzten N Frames aus einem Video via OpenCV."""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return []
        
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        start = max(0, total - count)
        
        frames = []
        for i in range(total):
            ret, frame = cap.read()
            if not ret:
                break
            if i >= start:
                frames.append(frame)
        
        cap.release()
        return frames
    
    def _get_dominant_colors(self, frame: np.ndarray, k: int = 3) -> list[list[int]]:
        """Extrahiert die k dominantesten Farben via K-Means-Clustering."""
        pixels = frame.reshape(-1, 3)
        
        # Einfacheres Verfahren: Farb-Histogramm-Binning
        # (vermeidet sklearn-Abhängigkeit)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [30, 32], [0, 180, 0, 256])
        
        # Top-3 Farben aus Histogram
        flat = hist.flatten()
        indices = np.argpartition(flat, -k)[-k:]
        
        colors = []
        for idx in indices:
            h = int(idx / 32) * 6  # 180/30
            s = int(idx % 32) * 8  # 256/32
            colors.append([h, s, 200])
        
        return colors
    
    def _histogram_match(self, source: np.ndarray, target: np.ndarray) -> np.ndarray:
        """Histogram-Matching zwischen zwei Frames."""
        matched = np.zeros_like(source)
        
        for i in range(3):  # B, G, R
            src_hist, _ = np.histogram(source[:, :, i], 256, [0, 256])
            tgt_hist, _ = np.histogram(target[:, :, i], 256, [0, 256])
            
            src_cdf = src_hist.cumsum() / src_hist.sum()
            tgt_cdf = tgt_hist.cumsum() / tgt_hist.sum()
            
            # Verhindere Division durch Null
            src_cdf = np.maximum(src_cdf, 1e-6)
            tgt_cdf = np.maximum(tgt_cdf, 1e-6)
            
            mapping = np.interp(src_cdf, tgt_cdf, range(256))
            matched[:, :, i] = np.clip(np.interp(source[:, :, i], range(256), mapping), 0, 255)
        
        return matched.astype(np.uint8)
    
    def _estimate_max_batch(self, vram_gb: float) -> int:
        """Schätzt max Batch-Größe basierend auf VRAM."""
        if vram_gb >= 14:
            return 64   # Nur CogVideoX, kein SDXL gleichzeitig
        if vram_gb >= 10:
            return 32   # Hybrid-Modus
        if vram_gb >= 6:
            return 16   # AnimateDiff
        return 8        # Minimum
    
    def _color_names_from_rgb(self, rgb: list) -> str:
        """Wandelt RGB-Wert in grobe Farbnamen um."""
        h, s, v = rgb
        if v < 50:
            return "dunkle"
        if s < 30:
            return "neutrale graue"
        if h < 10 or h > 170:
            return "rote"
        if 10 <= h < 30:
            return "orange"
        if 30 <= h < 50:
            return "gelbe"
        if 50 <= h < 80:
            return "grüne"
        if 80 <= h < 130:
            return "türkis-blaue"
        return "blaue"
```

### 3.2 `modules/comfyui_60s_api.py` (NEU)

```python
"""Viedeocreation - ComfyUI 60s API Client
Spezialisierter REST-API-Client für die 60s-Video-Pipeline.

Kommuniziert ausschließlich mit ComfyUI via REST API.
Erweitert die bestehende comfyui_manager.py um:
- Parallele Queue-Verwaltung mit Prioritäten
- Progress-Callbacks für ETA-Berechnung
- Frame-Cascading (mehrere Sub-Clips pro Szene)
- Temporale Konditionierung (Start-Frames setzen)
- Auto-Retry mit Backoff
- VRAM-bewusste Queue-Steuerung

API-Endpunkte (ComfyUI):
  POST /prompt              → Workflow in Queue stellen
  GET  /history/{id}        → Status + Output abfragen
  GET  /queue               → Aktuelle Queue-Übersicht
  GET  /view                → Datei herunterladen
  POST /interrupt           → Generierung abbrechen
  GET  /system_stats        → VRAM/System-Status
"""

import json
import time
import requests
import threading
import subprocess
from pathlib import Path
from typing import Optional, Callable
from dataclasses import dataclass
from enum import Enum


class WorkflowPriority(Enum):
    HIGH = 1    # Bridges und temporale Konditionierung
    NORMAL = 2  # Normale Szenen-Clips
    LOW = 3     # Post-Processing (Upscale, Interpolation)


@dataclass
class QueueItem:
    """Repräsentiert einen Eintrag in der ComfyUI Queue."""
    prompt_id: str
    workflow_type: str
    scene_number: int
    clip_index: int
    priority: WorkflowPriority
    status: str = "queued"  # queued, running, completed, failed
    progress: float = 0.0
    error_message: str = ""


class ComfyUI60sAPI:
    """
    Spezialisierter API-Client für die 60s-Pipeline.
    
    Kernfunktionen:
    - Workflow an ComfyUI senden (mit Platzhalter-Ersetzung)
    - Queue-Management mit Prioritäten
    - Progress-Tracking mit Callbacks
    - Auto-Retry bei Fehlern (3 Versuche mit exponentiellem Backoff)
    - VRAM-bewusste Queue-Steuerung
    - Ergebnisse herunterladen und zwischenspeichern
    
    Beispiel:
        api = ComfyUI60sAPI()
        api.on_progress = lambda msg: print(msg)
        api.on_complete = lambda item, paths: print(f"Fertig: {paths}")
        
        api.start_monitoring()
        api.queue_workflow(workflow, scene_number=1, clip_index=0)
        api.wait_for_all()
        api.stop_monitoring()
    """
    
    def __init__(self, host: str = "127.0.0.1", port: int = 8188,
                 timeout: int = 600, output_dir: str = "output/clips"):
        self.base_url = f"http://{host}:{port}"
        self.timeout = timeout
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.client_id = "viedeocreation_60s"
        
        # Queue-Status
        self.active_queue: dict[str, QueueItem] = {}
        self.completed_queue: list[QueueItem] = []
        self.failed_queue: list[QueueItem] = []
        
        # Callbacks
        self.on_progress: Optional[Callable] = None
        self.on_complete: Optional[Callable] = None
        self.on_fail: Optional[Callable] = None
        
        # Threading für parallele Queue-Überwachung
        self._monitor_thread: Optional[threading.Thread] = None
        self._running = False
        
        # Semaphore für max parallele Workflows (VRAM-Schutz)
        self._max_parallel = 2
        self._active_workflows = 0
        self._workflow_lock = threading.Lock()
    
    # ====================================================================
    # API-Grundoperationen
    # ====================================================================
    
    def queue_workflow(self, workflow: dict,
                        scene_number: int = 0,
                        clip_index: int = 0,
                        priority: WorkflowPriority = WorkflowPriority.NORMAL,
                        extra_data: Optional[dict] = None) -> Optional[str]:
        """
        Sendet einen Workflow an die ComfyUI Queue.
        
        POST /prompt
        Body: {
            "prompt": { ... workflow JSON ... },
            "client_id": "viedeocreation_60s",
            "extra_data": { "scene": 3, "clip": 1, "priority": 2 }
        }
        
        Response bei Erfolg: { "prompt_id": "abc-123", ... }
        Response bei Fehler: { "error": "...", "node_errors": {...} }
        
        Retry-Logic:
        - ConnectionError: 3 Versuche mit 5s/10s/15s Pause
        - HTTP 503 (Queue voll): Warten bis Slot frei (max 30s)
        - HTTP 400 (Workflow-Fehler): Sofort abbrechen + loggen
        
        Args:
            workflow: ComfyUI Workflow JSON
            scene_number: Szenen-Nummer für Zuordnung
            clip_index: Sub-Clip-Index (-1 für Bridges)
            priority: Priority (HIGH/NORMAL/LOW)
            extra_data: Zusätzliche Metadaten
            
        Returns:
            prompt_id bei Erfolg, None bei Fehler
        """
        payload = {
            "prompt": workflow,
            "client_id": self.client_id,
            "extra_data": extra_data or {
                "scene": scene_number,
                "clip": clip_index,
                "priority": priority.value
            }
        }
        
        # Warten auf freien Slot (max 2 parallele schwere Workflows)
        with self._workflow_lock:
            while self._active_workflows >= self._max_parallel:
                if self.on_progress:
                    self.on_progress(f"⏳ Warte auf freien Slot ({self._active_workflows}/{self._max_parallel} aktiv)")
                time.sleep(2)
            self._active_workflows += 1
        
        # Retry-Logic (3 Versuche)
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                r = requests.post(
                    f"{self.base_url}/prompt",
                    json=payload,
                    timeout=30
                )
                
                if r.status_code == 200:
                    data = r.json()
                    prompt_id = data.get("prompt_id")
                    
                    if prompt_id:
                        item = QueueItem(
                            prompt_id=prompt_id,
                            workflow_type=workflow.get("_meta", {}).get("workflow_type", "unknown"),
                            scene_number=scene_number,
                            clip_index=clip_index,
                            priority=priority
                        )
                        self.active_queue[prompt_id] = item
                        
                        if self.on_progress:
                            self.on_progress(
                                f"📤 Workflow {prompt_id[:8]} in Queue (Szene {scene_number}, Clip {clip_index})"
                            )
                        
                        return prompt_id
                    
                    error = data.get("error", "Unbekannter Fehler")
                    if self.on_fail:
                        self.on_fail(scene_number, clip_index, error)
                    return None
                
                elif r.status_code == 503:
                    # Queue voll – warten und wiederholen
                    wait = min(10 * attempt, 30)
                    if self.on_progress:
                        self.on_progress(f"⏳ ComfyUI Queue voll, warte {wait}s...")
                    time.sleep(wait)
                    continue
                
                elif r.status_code == 400:
                    # Workflow-Fehler – sofort abbrechen
                    error = f"Workflow-Fehler (HTTP 400): {r.text[:200]}"
                    if self.on_fail:
                        self.on_fail(scene_number, clip_index, error)
                    return None
                
                else:
                    error = f"HTTP {r.status_code}: {r.text[:200]}"
                    if attempt < max_retries:
                        if self.on_progress:
                            self.on_progress(f"⚠️ {error}, Retry {attempt}/{max_retries}")
                        time.sleep(5 * attempt)
                    else:
                        if self.on_fail:
                            self.on_fail(scene_number, clip_index, error)
                
            except requests.ConnectionError:
                if attempt < max_retries:
                    wait = 5 * attempt
                    if self.on_progress:
                        self.on_progress(f"🔌 ComfyUI nicht erreichbar, Retry in {wait}s...")
                    time.sleep(wait)
                else:
                    if self.on_fail:
                        self.on_fail(scene_number, clip_index,
                                     "ComfyUI nach 3 Versuchen nicht erreichbar")
            
            except requests.Timeout:
                if self.on_fail:
                    self.on_fail(scene_number, clip_index, "Request-Timeout")
        
        with self._workflow_lock:
            self._active_workflows -= 1
        
        return None
    
    def get_workflow_status(self, prompt_id: str) -> Optional[dict]:
        """
        Ruft den Status eines Workflows ab.
        
        GET /history/{prompt_id}
        
        Response-Struktur (ComfyUI):
        {
          "{prompt_id}": {
            "status": {
              "completed": true/false,
              "error": true/false,
              "error_message": "..."
            },
            "outputs": {
              "{node_id}": {
                "images": [{"filename": "...", "subfolder": "...", "type": "output"}],
                "videos": [{"filename": "...", ...}],
                "gifs": [{"filename": "...", ...}]
              }
            }
          }
        }
        
        Returns:
            Dict mit completed, error, outputs oder None bei Kommunikationsfehler
        """
        try:
            r = requests.get(
                f"{self.base_url}/history/{prompt_id}",
                timeout=10
            )
            
            if r.status_code == 200:
                data = r.json()
                if prompt_id in data:
                    history = data[prompt_id]
                    status = history.get("status", {})
                    outputs = history.get("outputs", {})
                    
                    return {
                        "completed": status.get("completed", False),
                        "error": status.get("error", False),
                        "error_message": status.get("error_message", ""),
                        "outputs": self._extract_output_files(outputs),
                    }
            
            # Noch nicht in History → noch in Queue
            return self._check_running_queue(prompt_id)
            
        except requests.RequestException:
            return None
    
    def _check_running_queue(self, prompt_id: str) -> Optional[dict]:
        """
        Prüft, ob der Prompt noch in der aktiven Queue ist.
        
        GET /queue
        Response:
        {
          "queue_running": [
            [prompt_id, prompt_data, {progress: 0.5, ...}],
            ...
          ],
          "queue_pending": [
            [prompt_id, prompt_data],
            ...
          ]
        }
        """
        try:
            r = requests.get(f"{self.base_url}/queue", timeout=5)
            if r.status_code == 200:
                queue_data = r.json()
                
                # Aktuell laufend
                for item in queue_data.get("queue_running", []):
                    if item[1].get("prompt_id") == prompt_id:
                        progress = item[2].get("progress", 0) if len(item) > 2 else 0
                        return {
                            "completed": False,
                            "error": False,
                            "progress": progress,
                            "node_progress": item[2] if len(item) > 2 else {},
                        }
                
                # In Warteschlange
                for item in queue_data.get("queue_pending", []):
                    if item[1].get("prompt_id") == prompt_id:
                        return {
                            "completed": False,
                            "error": False,
                            "progress": 0,
                            "queued": True,
                        }
        except:
            pass
        
        return None
    
    def download_output(self, filename: str, subfolder: str = "",
                         scene_number: int = 0, clip_index: int = 0) -> Optional[str]:
        """
        Lädt eine generierte Datei von ComfyUI herunter.
        
        GET /view?filename={filename}&subfolder={subfolder}&type=output
        
        Speichert unter: output/clips/scene_{N}_clip_{M}_{filename}
        
        Args:
            filename: Dateiname in ComfyUI Output
            subfolder: Subfolder (optional)
            scene_number: Für eindeutige Benennung
            clip_index: Für eindeutige Benennung
            
        Returns:
            Pfad zur heruntergeladenen Datei oder None
        """
        try:
            params = {
                "filename": filename,
                "type": "output"
            }
            if subfolder:
                params["subfolder"] = subfolder
            
            r = requests.get(
                f"{self.base_url}/view",
                params=params,
                timeout=120  # Längeres Timeout für große Videodateien
            )
            
            if r.status_code == 200:
                # Eindeutiger Dateiname
                timestamp = int(time.time())
                safe_name = f"scene_{scene_number:02d}_clip_{clip_index:02d}_{timestamp}_{filename}"
                out_path = self.output_dir / safe_name
                
                with open(out_path, "wb") as f:
                    f.write(r.content)
                
                return str(out_path)
            
        except requests.RequestException as e:
            if self.on_fail:
                self.on_fail(scene_number, clip_index, f"Download-Fehler: {e}")
        
        return None
    
    # ====================================================================
    # Queue-Überwachung (Hintergrund-Thread)
    # ====================================================================
    
    def start_monitoring(self, interval: float = 2.0):
        """
        Startet einen Hintergrund-Thread, der die Queue überwacht.
        
        Alle {interval} Sekunden:
        1. Hole Status aller aktiven Workflows via GET /history und GET /queue
        2. Aktualisiere Progress in self.active_queue
        3. Verschiebe completed/failed in separate Listen
        4. Rufe on_complete/on_fail Callbacks auf
        5. Lade fertige Outputs herunter
        
        Der Thread läuft, bis stop_monitoring() aufgerufen wird
        oder alle Workflows abgeschlossen sind.
        """
        if self._monitor_thread and self._monitor_thread.is_alive():
            return
        
        self._running = True
        
        def _monitor_loop():
            while self._running and self.active_queue:
                completed_ids = []
                
                for prompt_id, item in list(self.active_queue.items()):
                    status = self.get_workflow_status(prompt_id)
                    
                    if status is None:
                        continue
                    
                    if status.get("completed"):
                        # Output herunterladen
                        outputs = status.get("outputs", [])
                        downloaded_paths = []
                        
                        for out in outputs:
                            if out.get("filename"):
                                path = self.download_output(
                                    out["filename"],
                                    out.get("subfolder", ""),
                                    scene_number=item.scene_number,
                                    clip_index=item.clip_index
                                )
                                if path:
                                    downloaded_paths.append(path)
                        
                        item.status = "completed"
                        item.progress = 1.0
                        self.completed_queue.append(item)
                        completed_ids.append(prompt_id)
                        
                        with self._workflow_lock:
                            self._active_workflows -= 1
                        
                        if self.on_complete:
                            self.on_complete(item, downloaded_paths)
                    
                    elif status.get("error"):
                        item.status = "failed"
                        item.error_message = status.get("error_message", "Unbekannter Fehler")
                        self.failed_queue.append(item)
                        completed_ids.append(prompt_id)
                        
                        with self._workflow_lock:
                            self._active_workflows -= 1
                        
                        if self.on_fail:
                            self.on_fail(item.scene_number, item.clip_index, item.error_message)
                    
                    else:
                        progress = status.get("progress", 0)
                        item.progress = progress
                        item.status = "running"
                
                # Abgeschlossene aus active_queue entfernen
                for pid in completed_ids:
                    del self.active_queue[pid]
                
                time.sleep(interval)
            
            self._running = False
        
        self._monitor_thread = threading.Thread(target=_monitor_loop, daemon=True)
        self._monitor_thread.start()
        
        if self.on_progress:
            self.on_progress("📡 Queue-Überwachung gestartet")
    
    def stop_monitoring(self):
        """Stoppt den Überwachungs-Thread."""
        self._running = False
        if self.on_progress:
            self.on_progress("📡 Queue-Überwachung gestoppt")
    
    def wait_for_all(self, timeout: Optional[int] = None) -> dict:
        """
        Wartet (blockierend), bis alle Workflows in der Queue abgeschlossen sind.
        
        Args:
            timeout: Maximale Wartezeit in Sekunden (None = unbegrenzt)
            
        Returns:
            Dict mit completed, failed, still_running, timeout-Status
        """
        start = time.time()
        
        while self.active_queue:
            if timeout and (time.time() - start) > timeout:
                return {
                    "completed": len(self.completed_queue),
                    "failed": len(self.failed_queue),
                    "still_running": len(self.active_queue),
                    "total": len(self.completed_queue) + len(self.failed_queue) + len(self.active_queue),
                    "timeout": True
                }
            time.sleep(1)
        
        return {
            "completed": len(self.completed_queue),
            "failed": len(self.failed_queue),
            "still_running": 0,
            "total": len(self.completed_queue) + len(self.failed_queue),
            "timeout": False
        }
    
    # ====================================================================
    # 60s-Spezifische Generierungsmethoden
    # ====================================================================
    
    def generate_cascaded_scene(self,
                                 scene_number: int,
                                 prompt_data: dict,
                                 cascades: list[dict],
                                 workflow_json: dict,
                                 temporal_condition_path: Optional[str] = None) -> list[str]:
        """
        Generiert eine komplette Szene mit Frame-Cascading.
        
        Sendet mehrere Workflows in die Queue (einen pro Sub-Clip).
        Die Queue-Priorität stellt sicher, dass Sub-Clips einer Szene
        nacheinander und nicht parallel zu anderen Szenen laufen.
        
        Ablauf:
        1. Für jeden Cascade (Sub-Clip):
           a. Kopiere Workflow-JSON
           b. Injiziere Prompts + Seed + Batch-Size + temporaler Kontext
           c. Bei erstem Clip: Optional temporale Konditionierung (Start-Frames)
           d. Bei Folge-Clips: Overlap-Start (Seed-Variation)
           e. Workflow in Queue stellen (NORMAL-Priorität)
        2. Warte auf alle Sub-Clips (mit Progress-Callback via Background-Thread)
        3. Lade alle Outputs herunter
        4. Gebe Liste der Clip-Pfade zurück
        
        Args:
            scene_number: Szenen-Nummer
            prompt_data: Dict mit prompt_positive, prompt_negative, seed, etc.
            cascades: Liste von Cascade-Dicts (von temporal_manager.cascade_frame_sequence)
            workflow_json: ComfyUI Workflow JSON
            temporal_condition_path: Pfad zu den letzten Frames der vorherigen Szene
            
        Returns:
            Liste der heruntergeladenen Clip-Pfade
        """
        prompt_ids = []
        
        for i, cascade in enumerate(cascades):
            # 1. Workflow kopieren und anpassen
            workflow = json.loads(json.dumps(workflow_json))
            
            # 2. Prompts + Seed injizieren
            prompt_data["clip_index"] = i
            workflow = self._inject_prompts_60s(workflow, prompt_data)
            
            # 3. Batch-Größe setzen
            batch_size = cascade["end_frame"] - cascade["start_frame"]
            workflow = self._set_batch_size(workflow, batch_size)
            
            # 4. Temporale Konditionierung für ersten Sub-Clip
            if i == 0 and temporal_condition_path:
                workflow = self._inject_temporal_frame(workflow, temporal_condition_path)
            
            # 5. In Queue stellen
            prompt_id = self.queue_workflow(
                workflow=workflow,
                scene_number=scene_number,
                clip_index=i,
                priority=WorkflowPriority.NORMAL,
                extra_data={"cascade": cascade}
            )
            
            if prompt_id:
                prompt_ids.append(prompt_id)
            else:
                if self.on_fail:
                    self.on_fail(scene_number, i, "Konnte Workflow nicht in Queue stellen")
        
        # Auf Fertigstellung aller Sub-Clips warten
        # (der Background-Thread übernimmt das Herunterladen)
        result = self.wait_for_all(timeout=600)
        
        # Ergebnisse sammeln
        results = []
        for item in self.completed_queue:
            if item.scene_number == scene_number:
                results.append(f"scene_{scene_number:02d}_clip_*")
        
        # Falls wait_for_all nicht ausreicht: Direkte Download-Liste
        all_clips = sorted(self.output_dir.glob(f"scene_{scene_number:02d}_*"))
        return [str(p) for p in all_clips]
    
    def generate_temporal_bridge(self,
                                  source_scene_path: str,
                                  target_prompt: str,
                                  scene_number: int) -> Optional[str]:
        """
        Generiert einen Bridge-Clip zwischen zwei Szenen.
        
        Verwendet den temporal_bridge.json Workflow.
        Der Bridge-Clip ist 2s lang (16 Frames @ 8fps) und
        sorgt für einen fließenden Übergang.
        
        Der Workflow wird via POST /prompt an ComfyUI gesendet,
        mit HIGH-Priorität (vor normalen Clips).
        
        Args:
            source_scene_path: Pfad zum letzten Clip der vorherigen Szene
            target_prompt: Prompt für die nächste Szene
            scene_number: Aktuelle Szenen-Nummer
            
        Returns:
            Pfad zum generierten Bridge-Clip oder None
        """
        bridge_workflow = self._load_bridge_workflow()
        if not bridge_workflow:
            return None
        
        # Source-Frames + Target-Prompt injizieren
        bridge_workflow = self._inject_bridge_params(
            bridge_workflow, source_scene_path, target_prompt
        )
        
        # HIGH-Priority in Queue
        prompt_id = self.queue_workflow(
            workflow=bridge_workflow,
            scene_number=scene_number,
            clip_index=-1,  # Bridge hat negativen Index
            priority=WorkflowPriority.HIGH
        )
        
        if not prompt_id:
            return None
        
        # Blockierend warten (Bridge ist kurz)
        start = time.time()
        while time.time() - start < 300:
            status = self.get_workflow_status(prompt_id)
            if status and status.get("completed"):
                outputs = status.get("outputs", [])
                for out in outputs:
                    if out.get("filename"):
                        return self.download_output(
                            out["filename"],
                            out.get("subfolder", ""),
                            scene_number=scene_number,
                            clip_index=-1
                        )
            elif status and status.get("error"):
                return None
            time.sleep(1)
        
        return None
    
    # ====================================================================
    # Workflow-Hilfsfunktionen
    # ====================================================================
    
    def _inject_prompts_60s(self, workflow: dict, prompt_data: dict) -> dict:
        """
        Injiziert Prompts + Parameter in Workflow-JSON (für 60s).
        
        Ersetzt Platzhalter im Workflow:
        - PROMPT_POSITIVE → prompt_data["prompt_positive"] (+ temporal context)
        - PROMPT_NEGATIVE → prompt_data["prompt_negative"]
        - Seeds werden variiert (seed + clip_index * 1000)
        - Motion Scale wird gesetzt
        """
        workflow_copy = json.loads(json.dumps(workflow))
        
        for node_id, node in workflow_copy.items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs", {})
            
            # Prompt-Platzhalter ersetzen
            if "text" in inputs:
                if inputs["text"] == "PROMPT_POSITIVE":
                    pos = prompt_data.get("prompt_positive", "")
                    temporal = prompt_data.get("temporal_prompt_context", "")
                    if temporal:
                        pos = temporal + ", " + pos
                    inputs["text"] = pos
                    
                elif inputs["text"] == "PROMPT_NEGATIVE":
                    inputs["text"] = prompt_data.get("prompt_negative", "")
            
            # Seed setzen (variabel pro Clip)
            if "seed" in inputs and isinstance(inputs["seed"], int):
                base_seed = prompt_data.get("seed", 42)
                clip_index = prompt_data.get("clip_index", 0)
                inputs["seed"] = (base_seed + clip_index * 1000) % (2**31)
            
            # Motion Scale
            motion = prompt_data.get("motion_config", {})
            if "motion_scale" in inputs:
                inputs["motion_scale"] = motion.get("motion_scale", 1.0)
        
        return workflow_copy
    
    def _set_batch_size(self, workflow: dict, batch_size: int) -> dict:
        """
        Setzt die Batch-Größe in Workflow-Nodes.
        
        Betrifft:
        - EmptyLatentImage (batch_size)
        - AnimateDiff (frame_count)
        """
        workflow_copy = json.loads(json.dumps(workflow))
        batch_size = min(batch_size, 64)  # Hard Cap bei 64
        
        for node_id, node in workflow_copy.items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs", {})
            
            if "batch_size" in inputs:
                inputs["batch_size"] = batch_size
            if "frame_count" in inputs:
                inputs["frame_count"] = batch_size
        
        return workflow_copy
    
    def _inject_temporal_frame(self, workflow: dict, frame_path: str) -> dict:
        """
        Setzt temporale Start-Frames im Workflow.
        
        Ersetzt TEMPORAL_CONDITION_PATH-Platzhalter durch den
        tatsächlichen Pfad zu den letzten Frames der vorherigen Szene.
        
        Wirkt auf:
        - LoadImage-Nodes mit TEMPORAL_CONDITION in image-Parameter
        - IPAdapterApply-Nodes (erhöht weight für temporale Konsistenz)
        """
        workflow_copy = json.loads(json.dumps(workflow))
        resolved_path = str(Path(frame_path).resolve())
        
        for node_id, node in workflow_copy.items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs", {})
            meta = node.get("_meta", {})
            title = meta.get("title", "")
            
            # Platzhalter ersetzen
            if "image" in inputs and "TEMPORAL_CONDITION" in str(inputs.get("image", "")):
                inputs["image"] = resolved_path
            
            # LoadImage-Node mit temporalem Frame
            if "Load Image" in title:
                inputs["image"] = resolved_path
            
            # IPAdapter: Weight erhöhen für temporale Konstanz
            if "IPAdapter" in title and "weight" in inputs:
                inputs["weight"] = min(inputs.get("weight", 0.7) + 0.1, 1.0)
        
        return workflow_copy
    
    def _load_bridge_workflow(self) -> Optional[dict]:
        """Lädt den temporal_bridge.json Workflow."""
        path = Path("workflows/temporal_bridge.json")
        if not path.exists():
            return None
        with open(path) as f:
            return json.load(f)
    
    def _inject_bridge_params(self, workflow: dict,
                               source_path: str,
                               target_prompt: str) -> dict:
        """
        Injiziert Bridge-Parameter in Workflow.
        
        Ersetzt:
        - SOURCE_FRAMES → Pfad zu den Source-Frames
        - TARGET_PROMPT → Prompt für die Ziel-Szene
        """
        workflow_copy = json.loads(json.dumps(workflow))
        resolved_path = str(Path(source_path).resolve())
        
        for node_id, node in workflow_copy.items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs", {})
            
            if "image" in inputs and "SOURCE_FRAMES" in str(inputs.get("image", "")):
                inputs["image"] = resolved_path
            
            if "text" in inputs and inputs.get("text") == "TARGET_PROMPT":
                inputs["text"] = target_prompt
        
        return workflow_copy
    
    # ====================================================================
    # Hilfsfunktionen
    # ====================================================================
    
    def _extract_output_files(self, outputs: dict) -> list[dict]:
        """Extrahiert Datei-Infos aus ComfyUI-Outputs."""
        files = []
        for node_id, node_out in outputs.items():
            for key, value in node_out.items():
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and "filename" in item:
                            files.append(item)
                elif isinstance(value, dict):
                    if "filename" in value:
                        files.append(value)
        return files
    
    def get_system_stats(self) -> Optional[dict]:
        """
        Ruft System-Statistiken von ComfyUI ab.
        
        GET /system_stats (ComfyUI > 0.2.0)
        
        Returns:
            Dict mit vram_info, system_info, device_info oder None
        """
        try:
            r = requests.get(f"{self.base_url}/system_stats", timeout=5)
            if r.status_code == 200:
                return r.json()
        except:
            pass
        return None
    
    def get_free_vram_gb(self) -> float:
        """Ermittelt freien VRAM in GB via nvidia-smi."""
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5
            )
            free_mb = float(result.stdout.strip().split('\n')[0])
            return free_mb / 1024
        except:
            return 12.0
    
    def clear_queue(self):
        """Leert die aktuelle ComfyUI Queue."""
        try:
            requests.post(f"{self.base_url}/queue", json={"clear": True}, timeout=5)
            self.active_queue.clear()
            if self.on_progress:
                self.on_progress("🧹 Queue geleert")
        except:
            pass
```

### 3.3 `modules/orchestrator.py` – Erweiterungen

```python
# NEU: Import am Dateianfang
from modules.comfyui_60s_api import ComfyUI60sAPI, WorkflowPriority
from modules.temporal_manager import TemporalManager
from typing import Optional
import gc
import torch
import time
import requests as http_requests

# NEU: In __init__() nach der bestehenden Initialisierung
def __init__(self, config_path: str = "config.yaml"):
    # ... bestehende Initialisierung ...
    
    # 60s-API-Client (optional, nur bei long_video Modus)
    self.comfyui_60s = ComfyUI60sAPI(
        host=self.config.get("comfyui", {}).get("host", "127.0.0.1"),
        port=self.config.get("comfyui", {}).get("port", 8188),
        timeout=self.config.get("comfyui", {}).get("timeout", 600),
        output_dir=self.config.get("paths", {}).get("clips_dir", "output/clips")
    )
    
    # Callbacks für Queue-Überwachung
    self.comfyui_60s.on_progress = lambda msg: self.db.log(
        "system", "comfyui_60s", msg
    )
    self.comfyui_60s.on_complete = lambda item, paths: self.db.log(
        f"scene_{item.scene_number:02d}", "comfyui_60s",
        f"Clip {item.clip_index} fertig: {len(paths)} Dateien"
    )
    self.comfyui_60s.on_fail = lambda scene, clip, err: self.db.log(
        f"scene_{scene:02d}", "comfyui_60s",
        f"Clip {clip} fehlgeschlagen: {err}", level="error"
    )

# NEU: Hauptmethode für 60s-Generierung
def generate_60s_video(self, project_id: str, options: dict):
    """
    Hauptmethode für 60s-Video-Generierung.
    
    Wird via CLI aufgerufen: python main.py create "Idee" --long-video
    Oder via API: POST /api/projects mit long_video: true
    
    Ablauf:
    1. Script generieren (12 Szenen)
    2. Prompts generieren
    3. 60s iterativ generieren (Szene für Szene)
    4. Audio + Untertitel
    5. Final Cut
    """
    self.db.log(project_id, "orchestrator", "🎬 Starte 60s-Video-Generierung")
    
    # Schritt 1-2: Standard-Pipeline für Script + Prompts
    project = self.db.get_project(project_id)
    if not project or not project.get("script_json"):
        self.db.log(project_id, "orchestrator", "🚫 Kein Script vorhanden", level="error")
        return
    
    # Schritt 3: 60s iterative Generierung
    all_clips = self.generate_60s_iterative(project_id, options)
    
    if not all_clips:
        self.db.log(project_id, "orchestrator", "🚫 Keine Clips generiert", level="error")
        return
    
    # Schritt 4: Audio generieren (wie bisher)
    audio_path = self._step_audio_generation(project_id, options)
    
    # Schritt 5: Finales Video zusammensetzen (60s)
    self._step_60s_assembly(project_id, all_clips, audio_path, options)
    
    self.db.log(project_id, "orchestrator", "✅ 60s-Video erfolgreich abgeschlossen!")

# NEU: Final Assembly für 60s-Video
def _step_60s_assembly(self, project_id, all_clips, audio_path, options):
    """
    Setzt alle generierten Clips zu einem 60s-Video zusammen.
    
    1. Sortiere Clips nach scene_number
    2. Füge Sub-Clips derselben Szene mit Weighted-Blending
    3. Füge Szenen mit Crossfade
    4. Wende Temporal-Smoothing an
    5. Frame-Interpolation (RIFE): 8fps → 24fps
    6. Audio + Subtitles einbetten
    """
    self.db.update_project_status(project_id, "assembling")
    self.db.log(project_id, "video_assembler", "🎞️ Setze 60s-Video zusammen...")
    
    final_video = self.video_assembler.assemble_long_video(
        scene_subclips=all_clips,
        output_filename=f"final_60s_{project_id}.mp4",
        fps=options.get("fps", 24)
    )
    
    if final_video:
        # Upscaling (optional)
        if options.get("upscale", True):
            upscaled = self.video_assembler.upscale_video(final_video, scale_factor=2)
            if upscaled:
                final_video = upscaled
        
        # Audio hinzufügen
        if audio_path:
            with_audio = self.video_assembler.add_audio_to_video(final_video, audio_path)
            if with_audio:
                final_video = with_audio
        
        self.db.log(project_id, "video_assembler", f"✅ 60s-Video fertig: {final_video}")
```

### 3.4 `modules/video_assembler.py` – Erweiterungen

```python
# NEUE METHODEN

def assemble_long_video(self, scene_subclips: list[dict],
                         output_filename: str = "final_60s.mp4",
                         fps: int = 24) -> Optional[str]:
    """
    Setzt ein 60s-Video aus vielen Sub-Clips zusammen.
    
    Ablauf:
    1. Gruppiere Sub-Clips nach scene_number
    2. Für jede Szene: Füge Sub-Clips mit Concat + Color-Matching
    3. Füge Szenen mit Crossfade-Übergängen zusammen
    4. Frame-Interpolation (RIFE): 8fps → 24fps
    
    Args:
        scene_subclips: Liste von Dicts mit scene_number, clip_path, is_bridge
        output_filename: Name der Ausgabedatei
        fps: Ziel-Framerate
        
    Returns:
        Pfad zum finalen Video oder None
    """
    output_path = self.output_dir / output_filename
    
    # 1. Gruppierung nach scene_number
    from collections import defaultdict
    scene_groups = defaultdict(list)
    bridges = []
    
    for clip in scene_subclips:
        if clip.get("is_bridge"):
            bridges.append(clip)
        else:
            scene_groups[clip["scene_number"]].append(clip["clip_path"])
    
    # 2. Jede Szene zusammensetzen (Sub-Clips mergen)
    scene_videos = []
    for scene_num in sorted(scene_groups.keys()):
        clips = scene_groups[scene_num]
        
        if len(clips) == 1:
            scene_videos.append(clips[0])
        else:
            # Mehrere Sub-Clips via Concat zusammenfügen
            merged = self._concat_videos(clips, f"scene_{scene_num:02d}_merged.mp4")
            if merged:
                scene_videos.append(merged)
    
    # Bridges zwischen Szenen einfügen
    final_sequence = []
    bridge_map = {}
    for b in bridges:
        bridge_map[b["scene_number"]] = b["clip_path"]
    
    for i, sv in enumerate(scene_videos):
        final_sequence.append(sv)
        scene_num = sorted(scene_groups.keys())[i]
        if scene_num in bridge_map:
            final_sequence.append(bridge_map[scene_num])
    
    # 3. Alle Szenen mit Crossfade zusammenfügen
    if len(final_sequence) > 1:
        final = self._concat_with_crossfades(final_sequence, output_path)
    elif final_sequence:
        final = self._copy_video(final_sequence[0], output_path)
    else:
        return None
    
    # 4. Frame-Interpolation (8fps → 24fps)
    if fps > 8:
        interpolated = self._interpolate_frames(str(final), fps)
        if interpolated:
            final = interpolated
    
    return str(final) if Path(final).exists() else None


def _concat_videos(self, video_paths: list[str],
                   output_name: str) -> Optional[str]:
    """
    Fügt mehrere Videos via FFmpeg Concat zusammen.
    
    Erzeugt eine temporäre Concat-Datei und führt FFmpeg aus.
    """
    output_path = self.output_dir / output_name
    
    # Concat-Liste erstellen
    concat_file = self.output_dir / f"concat_{int(time.time())}.txt"
    with open(concat_file, "w") as f:
        for vp in video_paths:
            resolved = Path(vp).resolve()
            if resolved.exists():
                f.write(f"file '{resolved}'\n")
    
    if not concat_file.stat().st_size:
        return None
    
    cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-an",
        str(output_path)
    ]
    
    try:
        subprocess.run(cmd, capture_output=True, timeout=300)
        if output_path.exists():
            return str(output_path)
    except subprocess.SubprocessError:
        pass
    
    return None


def _concat_with_crossfades(self, video_paths: list[str],
                             output_path: Path) -> Optional[Path]:
    """
    Fügt Videos mit Crossfade-Übergängen zusammen (ersetzt das alte TODO).
    
    Verwendet FFmpeg xfade-Filter für fließende Übergänge.
    Transition: 'fade' (0.5s Überblendung)
    """
    if len(video_paths) == 1:
        return self._copy_video(video_paths[0], output_path)
    
    # Baue komplexen Filtergraph
    inputs = []
    for v in video_paths:
        inputs.extend(["-i", v])
    
    # Crossfade-Filter: Für N Videos braucht man N-1 xfade-Operationen
    fade_duration = 0.5  # 0.5 Sekunden Überblendung
    
    # Hole Längen aller Videos
    durations = []
    for v in video_paths:
        dur = self._get_video_duration(v)
        durations.append(dur)
    
    # Offset berechnen
    offsets = []
    total = 0
    for i, d in enumerate(durations):
        if i == 0:
            offsets.append(0)
        else:
            offsets.append(total - fade_duration)
        total += d
    
    # Filter-String
    filter_parts = []
    for i in range(len(video_paths) - 1):
        offset = offsets[i + 1]
        if i == 0:
            filter_parts.append(
                f"[0:v][1:v]xfade=transition=fade:duration={fade_duration}:offset={offset}[v0]"
            )
        else:
            prev = f"v{i-1}"
            filter_parts.append(
                f"[{prev}][{i+1}:v]xfade=transition=fade:duration={fade_duration}:offset={offset}[v{i}]"
            )
    
    final_tag = f"v{len(video_paths) - 2}" if len(video_paths) > 2 else "v0"
    
    cmd = [
        "ffmpeg", "-y"
    ] + inputs + [
        "-filter_complex", "; ".join(filter_parts),
        "-map", f"[{final_tag}]",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(output_path)
    ]
    
    try:
        subprocess.run(cmd, capture_output=True, timeout=600)
        return output_path if output_path.exists() else None
    except subprocess.SubprocessError:
        return None


def _copy_video(self, source: str, dest: Path) -> Optional[Path]:
    """Kopiert ein Video (keine Neu-Enkodierung)."""
    cmd = [
        "ffmpeg", "-y",
        "-i", source,
        "-c:v", "copy",
        "-c:a", "copy",
        str(dest)
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=120)
        return dest if dest.exists() else None
    except:
        return None


def _interpolate_frames(self, video_path: str, target_fps: int = 24) -> Optional[str]:
    """
    Interpoliert Frames auf Ziel-Framerate via RIFE oder FFmpeg minterpolate.
    
    Von 8fps → 24fps (3x mehr Frames)
    Von 12fps → 24fps (2x mehr Frames)
    
    Verwendet FFmpeg minterpolate-Filter (Motion-Interpolation).
    """
    p = Path(video_path)
    output = str(p.parent / f"{p.stem}_interpolated{p.suffix}")
    
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-vf", f"minterpolate=mi_mode=mci:mc_mode=aobmc:me_mode=bidir:fps={target_fps}",
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", "20",
        "-c:a", "copy",
        output
    ]
    
    try:
        subprocess.run(cmd, capture_output=True, timeout=300)
        return output if Path(output).exists() else video_path
    except:
        return video_path


def _get_video_duration(self, video_path: str) -> float:
    """Ermittelt die Länge eines Videos in Sekunden via FFprobe."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return float(result.stdout.strip())
    except:
        return 5.0  # Fallback
```

### 3.5 `modules/prompt_generator.py` – Erweiterungen

```python
# NEUE METHODE

def generate_temporal_prompts(self, scene: dict,
                               previous_context: Optional[dict] = None) -> dict:
    """
    Erzeugt Prompts mit explizitem Bezug zur vorherigen Szene.
    
    Wenn previous_context vorhanden:
    - Extrahiert Style-Vektor aus vorheriger Szene
    - Fügt "gleiche [Eigenschaft]" vor wichtige Prompt-Teile
    - Ersetzt Kamerabeschreibung durch "Fortsetzung der [vorherigen Bewegung]"
    
    Ohne Context:
    → "junger Abenteurer rote Mütze dunkler Wald, cinematic lighting"
    
    MIT Context:
    → "gleiche warme Beleuchtung, gleiche satte Farben, fortsetzung der
        langsamen Kamerafahrt, junger Abenteurer rote Mütze dunkler Wald"
    
    Args:
        scene: Szenen-Beschreibung
        previous_context: Dict mit style_vector, camera, characters
        
    Returns:
        Dict mit prompt_positive, prompt_negative (temporal erweitert)
    """
    prompts = self.generate_prompts(scene)
    
    if not previous_context:
        return prompts
    
    style_vec = previous_context.get("style_vector", {})
    if style_vec:
        style_hints = []
        
        # Helligkeit
        value = style_vec.get("value_mean", 128)
        if value > 150:
            style_hints.append("gleiche helle Beleuchtung")
        elif value < 80:
            style_hints.append("gleiche dunkle Atmosphäre")
        
        # Farbsättigung
        saturation = style_vec.get("saturation_mean", 50)
        if saturation > 100:
            style_hints.append("gleiche satte Farben")
        elif saturation < 50:
            style_hints.append("gleiche gedeckte Farbpalette")
        
        # Farbtemperatur
        if style_vec.get("is_warm"):
            style_hints.append("gleiche warme Farbtöne")
        
        if style_hints:
            prompts["prompt_positive"] = ", ".join(style_hints) + ", " + prompts["prompt_positive"]
    
    # Kamera-Kontinuität
    camera = previous_context.get("camera", "")
    if camera:
        camera_hint = f"fortsetzung der {camera}"
        prompts["prompt_positive"] = camera_hint + ", " + prompts["prompt_positive"]
    
    return prompts
```

### 3.6 `config.yaml` – Neue Blöcke

```yaml
# NEU: 60s-Video-Modus
long_video:
  enabled: false                    # Globaler Schalter
  target_duration: 60               # Ziel-Länge in Sekunden
  max_iterations: 20                # Maximale Anzahl Iterationen
  interactive: true                 # Pause zwischen Szenen (Qualitätskontrolle)
  auto_retry: true                  # Automatisch wiederholen bei Fehlern
  max_scene_duration: 10            # Max Sekunden pro Szene (CogVideoX)
  frame_overlap: 8                  # Überlappende Frames zwischen Sub-Clips
  max_parallel_workflows: 2         # Max gleichzeitige ComfyUI-Workflows
  
temporal:
  enabled: true
  color_matching: true              # Farbangleichung zwischen Clips
  temporal_conditioning: true       # Letzte Frames als Startbedingung
  prompt_context: 1                 # Wie viele vorherige Szenen in Prompt
  smoothing_strength: 0.3           # 0.0 = kein, 1.0 = maximal
  style_inheritance: true           # Style-Vektor vererben
  
cascading:
  max_batch_size: 32                # Max Frames pro ComfyUI-Durchlauf
  target_fps: 8                     # Basis-FPS für Generierung
  output_fps: 24                    # Ziel-FPS (via RIFE-Interpolation)
  vram_headroom_gb: 2.0             # VRAM-Puffer (nicht nutzen)
  model_preference: "auto"          # auto, animatediff, cogvideox
```

### 3.7 `workflows/long_t2v.json` (NEU)

```json
{
  "Beschreibung": "Erweiterter T2V-Workflow für lange Clips mit Frame-Cascading",
  "Unterschiede zu t2v_base.json": {
    "batch_size": 32,
    "max_frames": 64,
    "motion_scale_range": [0.8, 1.2],
    "temporal_overlap": 8
  },
  "Zusätzliche Nodes": [
    "LoadImage (für temporale Konditionierung: TEMPORAL_CONDITION_PATH)",
    "IPAdapterApply (zusätzlich für Referenz-Frames, weight: 0.8)",
    "ControlNetApply (für Depth-Konsistenz zwischen Sub-Clips)"
  ],
  "3": {
    "class_type": "KSampler",
    "inputs": {
      "seed": 42,
      "steps": 25,
      "cfg": 7.5,
      "sampler_name": "euler",
      "scheduler": "normal",
      "denoise": 0.85,
      "model": ["4", 0],
      "positive": ["6", 0],
      "negative": ["7", 0],
      "latent_image": ["5", 0]
    },
    "_meta": {"title": "KSampler"}
  },
  "4": {
    "class_type": "CheckpointLoaderSimple",
    "inputs": {"ckpt_name": "sd_xl_base_1.0.safetensors"},
    "_meta": {"title": "Load Checkpoint"}
  },
  "5": {
    "class_type": "EmptyLatentImage",
    "inputs": {
      "width": 1024,
      "height": 1024,
      "batch_size": 32
    },
    "_meta": {"title": "Empty Latent Image"}
  },
  "10": {
    "class_type": "AnimateDiffLoaderV1",
    "inputs": {
      "model_name": "hotshotxl_mm_16.ckpt",
      "alpha": 0.6,
      "beta": 0.3,
      "motion_scale": 1.0,
      "apply_on": "load",
      "device": "default"
    },
    "_meta": {"title": "AnimateDiff Loader"}
  },
  "11": {
    "class_type": "AnimateDiffSampler",
    "inputs": {
      "motion_module": ["10", 0],
      "model": ["4", 0],
      "positive": ["6", 0],
      "negative": ["7", 0],
      "latent": ["5", 0],
      "seed": 42,
      "steps": 25,
      "cfg": 7.5,
      "sampler_name": "euler",
      "scheduler": "normal",
      "denoise": 0.85,
      "frame_count": 32,
      "batch_size": 1
    },
    "_meta": {"title": "AnimateDiff Sampler"}
  },
  "15": {
    "class_type": "ControlNetLoader",
    "inputs": {"control_net_name": "controlnet_depth_sdxl.safetensors"},
    "_meta": {"title": "Load ControlNet Depth"}
  },
  "16": {
    "class_type": "ControlNetApply",
    "inputs": {
      "conditioning": ["6", 0],
      "control_net": ["15", 0],
      "image": "TEMPORAL_CONDITION_PATH",
      "strength": 0.75
    },
    "_meta": {"title": "Apply ControlNet Depth"}
  },
  "12": {
    "class_type": "IPAdapterApply",
    "inputs": {
      "ipadapter": ["13", 0],
      "clip_vision": ["14", 0],
      "image": "TEMPORAL_CONDITION_PATH",
      "model": ["4", 0],
      "weight": 0.8,
      "noise": 0.2,
      "weight_type": "linear",
      "start_at": 0.0,
      "end_at": 1.0,
      "unfold_batch": false
    },
    "_meta": {"title": "IPAdapter Apply (Temporal Ref)"}
  },
  "13": {
    "class_type": "IPAdapterModelLoader",
    "inputs": {"ipadapter_name": "ip-adapter-plus_sdxl.safetensors"},
    "_meta": {"title": "Load IPAdapter Model"}
  },
  "14": {
    "class_type": "CLIPVisionLoader",
    "inputs": {"clip_name": "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"},
    "_meta": {"title": "Load CLIP Vision"}
  },
  "19": {
    "class_type": "VideoCombine",
    "inputs": {
      "frame_rate": 8,
      "loop_count": 1,
      "filename_prefix": "viedeocreation_long",
      "format": "video/h264-mp4",
      "pix_fmt": "rgb24",
      "crf": 22,
      "images": ["8", 0]
    },
    "_meta": {"title": "Video Combine"}
  }
}
```

### 3.8 `workflows/temporal_bridge.json` (NEU)

```json
{
  "Beschreibung": "Bridge-Workflow für fließende Szenenübergänge",
  "Inputs": {
    "SOURCE_FRAMES": "Letzte 8 Frames von Szene N (als Bildsequenz)",
    "TARGET_PROMPT": "Prompt für Szene N+1",
    "motion_speed": "0.5 (langsamer Übergang)"
  },
  "Nodes": {
    "load_source": {
      "class_type": "LoadImage",
      "inputs": {"image": "SOURCE_FRAMES"},
      "_meta": {"title": "Load Source Frames"}
    },
    "encode_target": {
      "class_type": "CLIPTextEncode",
      "inputs": {
        "text": "TARGET_PROMPT",
        "clip": ["load_checkpoint", 1]
      },
      "_meta": {"title": "Encode Target Prompt"}
    },
    "load_checkpoint": {
      "class_type": "CheckpointLoaderSimple",
      "inputs": {"ckpt_name": "sd_xl_base_1.0.safetensors"},
      "_meta": {"title": "Load Checkpoint"}
    },
    "animatediff_loader": {
      "class_type": "AnimateDiffLoaderV1",
      "inputs": {
        "model_name": "hotshotxl_mm_16.ckpt",
        "alpha": 0.4,
        "beta": 0.2,
        "motion_scale": 0.6,
        "apply_on": "load",
        "device": "default"
      },
      "_meta": {"title": "AnimateDiff Loader (Low Motion)"}
    },
    "ip_adapter": {
      "class_type": "IPAdapterApply",
      "inputs": {
        "ipadapter": ["load_ipadapter", 0],
        "clip_vision": ["load_clipvision", 0],
        "image": "SOURCE_FRAMES",
        "model": ["load_checkpoint", 0],
        "weight": 0.7,
        "noise": 0.2,
        "weight_type": "linear",
        "start_at": 0.0,
        "end_at": 1.0,
        "unfold_batch": false
      },
      "_meta": {"title": "IPAdapter (Style Bridge)"}
    },
    "sampler": {
      "class_type": "AnimateDiffSampler",
      "inputs": {
        "motion_module": ["animatediff_loader", 0],
        "model": ["load_checkpoint", 0],
        "positive": ["encode_target", 0],
        "negative": ["encode_negative", 0],
        "latent": ["empty_latent", 0],
        "seed": 42,
        "steps": 20,
        "cfg": 7.0,
        "sampler_name": "euler",
        "scheduler": "normal",
        "denoise": 0.7,
        "frame_count": 16,
        "batch_size": 1
      },
      "_meta": {"title": "AnimateDiff Sampler (Bridge)"}
    },
    "video_combine": {
      "class_type": "VideoCombine",
      "inputs": {
        "frame_rate": 8,
        "loop_count": 1,
        "filename_prefix": "viedeocreation_bridge",
        "format": "video/h264-mp4",
        "pix_fmt": "rgb24",
        "crf": 22
      },
      "_meta": {"title": "Video Combine"}
    }
  }
}
```

---

## 4. ComfyUI REST API Kommunikation (detailliert)

### Vollständiger API-Kommunikationsablauf

```
Orchestrator                    ComfyUI60sAPI                    ComfyUI Server
    │                                │                                │
    │  generate_60s_iterative()      │                                │
    │───────────────────────────────▶│                                │
    │                                │                                │
    │  ── Szene 1 ──                 │                                │
    │                                │                                │
    │                                │  POST /prompt (Sub-Clip 1)     │
    │                                │  {                             │
    │                                │    "prompt": {workflow},       │
    │                                │    "client_id": "viedeocreation_60s",
    │                                │    "extra_data": {             │
    │                                │      "scene": 1, "clip": 0     │
    │                                │    }                           │
    │                                │  }                             │
    │                                │───────────────────────────────▶│
    │                                │  ◄── {prompt_id: "abc123"} ───│
    │                                │                                │
    │                                │  POST /prompt (Sub-Clip 2)     │
    │                                │───────────────────────────────▶│
    │                                │  ◄── {prompt_id: "abc124"} ───│
    │                                │                                │
    │                                │  [start_monitoring Thread]     │
    │                                │                                │
    │  ── Queue-Überwachung ──       │                                │
    │                                │  GET /queue                    │
    │                                │  ────────────────────────────▶│
    │                                │  ◄── {queue_running: [...],    │
    │                                │         queue_pending: [...]}  │
    │                                │                                │
    │                                │  GET /history/abc123           │
    │                                │  ────────────────────────────▶│
    │  ◄── on_progress ─────────────│  ◄── {completed: false,        │
    │       "50% fertig"            │         progress: 0.5}          │
    │                                │                                │
    │                                │  GET /history/abc123           │
    │                                │  ────────────────────────────▶│
    │                                │  ◄── {completed: true,         │
    │                                │         outputs: {             │
    │                                │           "19": { "videos": [  │
    │                                │             {"filename":       │
    │                                │              "clip_0001.mp4"}]
    │                                │         }}                      │
    │                                │                                │
    │                                │  GET /view?filename=clip_0001  │
    │                                │    .mp4&type=output            │
    │                                │  ────────────────────────────▶│
    │  ◄── on_complete ────────────│  ◄────── [MP4 Binary] ─────────│
    │       [clip1.mp4]            │                                │
    │                                │                                │
    │  ── Bridge 1→2 ──              │                                │
    │                                │                                │
    │                                │  POST /prompt (Bridge)         │
    │                                │  {prompt: bridge_workflow,     │
    │                                │   extra_data: {priority: HIGH}}│
    │                                │───────────────────────────────▶│
    │                                │  ◄── {prompt_id: "abc125"} ───│
    │                                │                                │
    │  ── Szene 2 ──                 │                                │
    │                                │  POST /prompt (Sub-Clip 1)     │
    │                                │  {temporal_condition:          │
    │                                │   "scene_01_clip_02.mp4"}      │
    │                                │───────────────────────────────▶│
    │                                │  ◄── {prompt_id: "abc126"} ───│
    │                                │                                │
    │  ... (wiederholen für alle Szenen) ...                           │
    │                                │                                │
    │  ── Fertig ──                   │                                │
    │  ◄── [all_clips] ─────────────│                                │
    │                                │                                │
    │  → video_assembler.assemble_long_video(clips)                   │
    │  → final_60s.mp4                                                │
```

### Wichtige API-Details

| Aspekt | Implementierung |
|--------|----------------|
| **Base URL** | `http://127.0.0.1:8188` |
| **Workflow senden** | `POST /prompt` mit JSON-Body |
| **Status abfragen** | `GET /history/{prompt_id}` – liefert Output bei Fertigstellung |
| **Queue prüfen** | `GET /queue` – liefert running + pending |
| **Output downloaden** | `GET /view?filename=X&type=output` |
| **Queue leeren** | `POST /queue` mit `{"clear": true}` |
| **VRAM prüfen** | `GET /system_stats` (ComfyUI >= 0.2.0) oder nvidia-smi |
| **Client-ID** | `viedeocreation_60s` (für Queue-Zuordnung) |
| **Timeout** | 600s pro Workflow (Sub-Clip) |
| **Max parallele Workflows** | 2 (VRAM-Schutz) |
| **Retry bei Fehlern** | 3 Versuche mit exponentiellem Backoff (5s, 10s, 15s) |

### Fehlerbehandlung pro Endpunkt

| Endpunkt | Fehler | Reaktion |
|----------|--------|----------|
| `POST /prompt` | HTTP 503 (Queue voll) | Warten (10s), wiederholen, max 3x |
| `POST /prompt` | HTTP 400 (Workflow-Fehler) | Abbrechen, loggen |
| `POST /prompt` | ConnectionError | Retry 3x mit 5s/10s/15s Pause |
| `GET /history` | HTTP 404 (noch nicht fertig) | In Queue-Liste suchen |
| `GET /queue` | ConnectionError | Nächsten Poll-Zyklus abwarten |
| `GET /view` | HTTP 404 (Datei weg) | Nachricht loggen, weitermachen |
| `POST /queue` | ConnectionError | Speicher lokal leeren |

---

## 5. Risiko-Bewertung

Jedes Risiko wird bewertet mit **Eintrittswahrscheinlichkeit (1-5) × Schweregrad (1-5)** und einer konkreten Gegenmaßnahme.

| # | Risiko | Wahrsch. | Schwere | Risiko-Wert | Gegenmaßnahme |
|---|--------|----------|---------|-------------|---------------|
| 1 | **VRAM-Overflow** bei CogVideoX + SDXL gleichzeitig (14+ GB) | 5 | 5 | **25** | VRAM-Manager: Vor CogVideoX SDXL entladen, `torch.cuda.empty_cache()` nach jedem Schritt, `nvidia-smi` vor jedem Modell-Load prüfen |
| 2 | **ComfyUI stürzt während Cascading ab** (OOM) | 4 | 5 | **20** | Automatischer Restart via systemd; Queue-State aus `active_queue` wiederherstellen; letzte erfolgreiche Szene als Restart-Point |
| 3 | **Frame-Cascading erzeugt sichtbare Brüche** an Überlappungsstellen | 3 | 4 | **12** | Überlappung von 8→12 Frames erhöhen; Weighted-Blending mit Sinus-Kurve statt linear; Color-Matching via Histogram |
| 4 | **Charaktere inkonsistent** über 12+ Szenen (trotz IP-Adapter) | 4 | 4 | **16** | Face-ID-Validierung (ArcFace/InsightFace), bei <80% Ähnlichkeit automatisch neu generieren; zusätzliches Referenzbild pro Szene |
| 5 | **CogVideoX benötigt >16 GB VRAM** für lange Sequenzen | 3 | 5 | **15** | Automatischer Fallback auf AnimateDiff mit Frame-Cascading (32 Batch = sicher unter 16 GB); VRAM-Prüfung vor jedem Workflow |
| 6 | **Color-Matching via FFmpeg zu langsam** (>5 Min. pro Clip) | 3 | 3 | **9** | Nur jeden 4. Frame matchen + interpolieren; parallele Verarbeitung via ThreadPool |
| 7 | **Temporal-Konditionierung wird von ComfyUI ignoriert** (falscher Workflow-Pfad) | 3 | 4 | **12** | Fallback: Prompt-basierte Konsistenz (Style-Deskriptoren) statt Frame-basierter; validieren via Test-Workflow |
| 8 | **Gesamtgenerierungszeit > 2 Stunden** (zu lange für interaktiven Modus) | 4 | 2 | **8** | ETA-Anzeige mit Fortschrittsbalken; optionaler "Nacht-Modus" (vollautomatisch ohne Pausen); parallelisierbare Schritte erkennen |
| 9 | **RIFE Interpolation erzeugt Artefakte** bei schnellen Bewegungen | 3 | 3 | **9** | Bewegungserkennung (via FFmpeg scene detect); bei hohem Motion-Value RIFE deaktivieren, nur auf 12fps interpolieren |
| 10 | **JSON-Drehbuch (Llama 3.1) wird zu lang** für 12 Szenen (Token-Limit) | 2 | 4 | **8** | Drehbuch aufteilen: zuerst Outline (12 Szenen), dann pro Szene Detail-Prompt; Obergrenze: 4096 Token |
| 11 | **FFmpeg Concatenate reißt Audio-Spur** bei vielen Sub-Clips | 2 | 3 | **6** | Audio separat generieren und erst am Ende auf das Video legen (nicht vorher) |
| 12 | **Network-Timeout bei HTTP-Requests** (ComfyUI API) | 2 | 3 | **6** | Timeout auf 30s setzen; Retry mit Backoff; Connection-Pooling via `requests.Session()` |
| 13 | **Sub-Clip Download fehlschlägt** (ComfyUI Output gelöscht) | 2 | 4 | **8** | Download sofort nach Fertigstellung (bevor nächster Workflow startet); Fallback: ComfyUI Output-Verzeichnis lokal durchsuchen |
| 14 | **Manuelle Pausen zwischen Iterationen nerven** bei 12+ Bestätigungen | 3 | 2 | **6** | Optionaler "Auto-Modus" (`--auto`); Pausen nur bei Fehlern oder Warnungen; Default bei erfolgreicher Szene: 5s Pause + automatisch weiter |

### Top-5-Risiken mit Aktionsplan

**Risiko 1: VRAM-Overflow (25/25) – 🔴 KRITISCH**

*Aktionsplan:*
1. Vor jedem Modell-Load: `nvidia-smi` abfragen, aktuell freien VRAM ermitteln
2. Wenn < 2 GB frei: Alte Modelle entladen (ComfyUI Queue leeren, `torch.cuda.empty_cache()`)
3. CogVideoX (~8 GB) und SDXL (~6 GB) NIEMALS gleichzeitig laden
4. Reihenfolge: SDXL laden → Keyframes → entladen → CogVideoX laden → Video → entladen
5. Bei < 6 GB frei: Auf AnimateDiff (4 GB) statt CogVideoX (8 GB) ausweichen

**Risiko 2: ComfyUI Crash (20/25) – 🔴 KRITISCH**

*Aktionsplan:*
1. systemd-Service für ComfyUI (auto-restart bei Absturz)
2. In `comfyui_60s_api.py`: Heartbeat alle 30s via `GET /queue`
3. Bei 3 aufeinanderfolgenden Fehlschlägen: ComfyUI-Restart via `systemctl restart comfyui`
4. Nach Restart: Letzte erfolgreiche Szene als Startpunkt setzen (Resume-Funktion)

**Risiko 4: Charakter-Inkonsistenz (16/25) – 🟡 HOCH**

*Aktionsplan:*
1. Face-ID-Modell (InsightFace/ArcFace) optional einbinden (`pip install insightface`)
2. Nach jeder Szene: Gesichtserkennung auf den Frames, Vergleich mit Referenz
3. Bei < 80% Ähnlichkeit: Automatische Neugenerierung mit höherem IP-Adapter Weight (0.85 statt 0.7)
4. Bonus: Prompt mit "gleicher Charakter wie in Szene N" anreichern

**Risiko 5: CogVideoX VRAM (15/25) – 🟡 HOCH**

*Aktionsplan:*
1. Automatische VRAM-Prüfung vor jedem Workflow
2. Wenn CogVideoX nicht stabil läuft: Automatischer Fallback auf AnimateDiff
3. AnimateDiff: 32 Frames pro Batch, max 16 Batch (sicher unter 16 GB)
4. Bei AnimateDiff: Mehr Sub-Clips (6-8 statt 4 pro Szene), aber dafür stabil

**Risiko 3: Frame-Cascading Brüche (12/25) – 🟡 MITTEL**

*Aktionsplan:*
1. Von 8 auf 12 Frames Überlappung erhöhen (mehr Rechenzeit, aber besserer Übergang)
2. Weighted-Blending: Sinus-Kurve statt lineares Blending (weicherer Übergang)
3. Color-Matching via Histogram (gleicht Farbverschiebungen aus)
4. Temporal-Smoothing via FFmpeg `minterpolate` am Ende

---

## 6. Implementierungs-Reihenfolge (5 Iterationen)

```
ITERATION 1 (Basis – ~2 Tage):
  - [] temporal_manager.py erstellen (Grundgerüst + Frame-Cascading)
  - [] comfyui_60s_api.py erstellen (Grundgerüst + Queue-Management)
  - [] comfyui_manager.py: generate_long_scene() erweitern
  - [] Test: 1 Szene mit 8s statt 4s (Cascading 2 × 32 Frames)
  - [] Ergebnis: Einzel-Szene mit 8s Laufzeit

ITERATION 2 (Bridge – ~2 Tage):
  - [] temporal_manager.py: extract_style_vector() + build_temporal_prompt_context()
  - [] prompt_generator.py: generate_temporal_prompts()
  - [] orchestrator.py: generate_60s_iterative() Grundgerüst
  - [] workflows/temporal_bridge.json erstellen
  - [] Test: 2 Szenen mit Bridge + temporalem Context-Prompt
  - [] Ergebnis: Zwei Szenen mit fließendem Übergang

ITERATION 3 (Konsistenz – ~3 Tage):
  - [] temporal_manager.py: color_match_frames() + Histogram-Matching
  - [] comfyui_60s_api.py: _apply_color_matching() + _inject_temporal_condition()
  - [] video_assembler.py: temporal_smooth() + _merge_cascaded_clips()
  - [] workflows/long_t2v.json erstellen
  - [] Test: 3 Szenen mit Farbangleichung + Smoothing
  - [] Ergebnis: Drei Szenen, optisch konsistent

ITERATION 4 (Gesamt-Pipeline – ~3 Tage):
  - [] orchestrator.py: generate_60s_video() + _step_60s_assembly()
  - [] video_assembler.py: assemble_long_video() + Crossfade + Interpolation
  - [] Config: long_video + temporal Blöcke in config.yaml
  - [] CLI: --long-video Flag in main.py
  - [] API: long_video Parameter in routes.py
  - [] Test: 6 Szenen → 60s Gesamtvideo (10s pro Szene via CogVideoX)
  - [] Ergebnis: Erster vollständiger 60s-Durchlauf

ITERATION 5 (Optimierung – ~3 Tage):
  - [] Face-ID-Validierung (InsightFace, optional)
  - [] Auto-Fallback CogVideoX → AnimateDiff
  - [] VRAM-Profiling + Optimierung
  - [] Geschwindigkeitsoptimierung (parallele Downloads)
  - [] Risiko 1, 2, 4, 5 adressieren (Top-Risiken)
  - [] Finaler Test: Vollautomatischer 60s-Durchlauf (12 Szenen)
  - [] Ergebnis: Produktionsreife 60s-Pipeline
```

## 7. Design-Entscheidungen

### 1. CogVideoX vs. AnimateDiff als Standard?

| Kriterium | CogVideoX | AnimateDiff |
|-----------|-----------|-------------|
| **Max Clip-Länge** | ~10s (81 Frames) | ~4s (32 Frames) |
| **VRAM-Verbrauch** | ~8 GB | ~4 GB |
| **Qualität** | ⭐⭐⭐⭐ | ⭐⭐⭐ |
| **Geschwindigkeit** | ~5 Min./Clip | ~2 Min./Clip |
| **Benötigt für 60s** | 6 Szenen | 15 Szenen |

**Entscheidung: Hybrid-Auto-Modus**
- Wenn > 6 GB VRAM frei → CogVideoX (längere Clips, weniger Szenen)
- Wenn < 6 GB VRAM frei → AnimateDiff + mehr Cascading
- Config: `model_preference: "auto"`

### 2. Manuelle Pausen vs. vollautomatisch?

| Kriterium | Manuell | Automatisch |
|-----------|---------|-------------|
| **Qualitätskontrolle** | ✅ Pro Szene prüfbar | ❌ Fehlerrisiko |
| **Geschwindigkeit** | ❌ Aufwändig (12× Enter) | ✅ Kein Eingriff nötig |
| **VRAM-Erholung** | ✅ Pause zwischen Szenen | ⚠️ Kurze 2s-Pause |

**Entscheidung: Beides**
- Default: `interactive: true` (manuelle Pause mit Enter)
- Flag `--auto` für vollautomatischen Modus (2s Pause zwischen Iterationen)
- Bei Fehlern: Immer manuelles Eingreifen nötig

### 3. Face-ID-Validierung einbauen?

| Kriterium | Mit Face-ID | Ohne Face-ID |
|-----------|-------------|--------------|
| **Charakter-Konsistenz** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ |
| **VRAM-Zusatz** | ~2 GB (InsightFace) | 0 GB |
| **Geschwindigkeit** | +30s pro Szene | +0s |
| **Abhängigkeit** | insightface, onnxruntime | Keine |

**Entscheidung: Optional, standardmäßig deaktiviert**
- Config: `face_id_validation: false`
- Aktivierbar via `--high-consistency` Flag
- Nur empfehlenswert, wenn CogVideoX + AnimateDiff OHNE Face-ID läuft

### 4. Cloud-Fallback für lange Szenen?

| Kriterium | Pro | Contra |
|-----------|-----|--------|
| **Qualität** | Sora/Runway übertrifft Lokales | Abhängig von Drittanbieter |
| **Geschwindigkeit** | Deutlich schneller | Kosten pro Minute |
| **Lokalität** | ❌ Nicht mehr rein lokal | ✅ Keine Daten außer Haus |

**Entscheidung: Nicht im Baseline-Plan**
- Kein Cloud-Fallback in dieser Iteration
- Option für Phase 4 (wenn lokale Qualität nicht ausreicht)

---

## 8. Benchmark & Erwartungen

### Geschätzte Generierungszeit (RTX 5070 Ti, 16 GB VRAM)

| Szenario | Szenen | Sub-Clips | Generierung | Assembly | Gesamt |
|----------|--------|-----------|-------------|----------|--------|
| 15s (3× AnimateDiff) | 3 | 3 | 6 Min. | 2 Min. | **8 Min.** |
| 30s (6× AnimateDiff) | 6 | 6 | 12 Min. | 3 Min. | **15 Min.** |
| 60s (6× CogVideoX) | 6 | 12 (Cascading) | 35 Min. | 5 Min. | **45 Min.** |
| 60s (12× AnimateDiff) | 12 | 12 | 24 Min. | 5 Min. | **30 Min.** |
| 60s (Hybrid Auto) | 8 | 16 | 30 Min. | 5 Min. | **35 Min.** |

### Qualitätserwartung

| Aspekt | Erwartung | Begründung |
|--------|-----------|------------|
| **Charakter-Konsistenz** | ⭐⭐⭐⭐ | IP-Adapter + temporale Konditionierung + Face-ID (optional) |
| **Szenenübergänge** | ⭐⭐⭐⭐ | Temporal Bridge + Crossfade + Color-Matching |
| **Bewegungsflüssigkeit** | ⭐⭐⭐⭐ | RIFE Interpolation (8→24fps) + Temporal Smoothing |
| **Realismus (SDXL)** | ⭐⭐⭐ | SDXL ist gut, aber nicht fotorealistisch |
| **Realismus (CogVideoX)** | ⭐⭐⭐⭐ | Besser als AnimateDiff, aber nicht auf Sora-Niveau |
| **Gesamteindruck** | ⭐⭐⭐⭐ | Für lokale KI-Videogenerierung sehr gut |

### Wann ist ein manueller Eingriff nötig?

| Situation | Aktion |
|-----------|--------|
| Sub-Clip fehlgeschlagen | Automatischer Retry (3x), dann manuelle Entscheidung |
| Charakter sieht anders aus | Face-ID-Warning → manuelle Neugenerierung |
| Bridge-Übergang ruckelig | Parameter anpassen (mehr Overlap, niedrigere Motion Scale) |
| VRAM knapp (< 2 GB frei) | Automatischer Fallback auf AnimateDiff |
| ComfyUI abgestürzt | Automatischer Restart + Resume von letzter Szene |

---

<div align="center">
  <p><strong>Viedeocreation 60s-Plan</strong></p>
  <p>Erstellt am 5. Mai 2026 · Ziel: 1-Minuten-Videos auf RTX 5070 Ti</p>
  <p><a href="README.md">README</a> · <a href="ARCHITEKTUR.md">Architektur</a></p>
</div>
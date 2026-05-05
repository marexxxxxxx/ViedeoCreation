"""Viedeocreation - Modul F: Orchestrator
Zentrale Steuerung der gesamten Pipeline."""

import json
import time
import threading
from pathlib import Path
from typing import Optional

from modules.database import Database
from modules.story_engine import StoryEngine
from modules.prompt_generator import PromptGenerator
from modules.comfyui_manager import ComfyUIManager
from modules.audio_pipeline import AudioPipeline
from modules.subtitle_generator import SubtitleGenerator
from modules.video_assembler import VideoAssembler

import yaml


class Orchestrator:
    """Hauptsteuerung: Koordiniert alle Module der Pipeline."""

    # Status-Übergänge
    VALID_STATUS_TRANSITIONS = {
        "created": ["script_ready", "failed"],
        "script_ready": ["prompts_ready", "failed"],
        "prompts_ready": ["generating", "failed"],
        "generating": ["clips_ready", "assembling", "failed"],
        "clips_ready": ["assembling", "failed"],
        "assembling": ["done", "failed"],
        "done": [],
        "failed": ["created"]
    }

    def __init__(self, config_path: str = "config.yaml"):
        # Config laden
        with open(config_path, "r") as f:
            self.config = yaml.safe_load(f)

        # Module initialisieren
        self.db = Database()
        self.db.install_default_styles()

        self.story_engine = StoryEngine(
            model=self.config["ollama"]["model"],
            temperature=self.config["ollama"]["temperature"],
            host=self.config["ollama"]["host"],
            port=self.config["ollama"]["port"]
        )

        self.prompt_generator = PromptGenerator(
            default_style=self.config["defaults"]["style"]
        )

        self.comfyui = ComfyUIManager(
            host=self.config["comfyui"]["host"],
            port=self.config["comfyui"]["port"],
            timeout=self.config["comfyui"]["timeout"],
            workflows_dir=self.config["paths"]["workflows_dir"]
        )

        self.audio_pipeline = AudioPipeline(
            audio_dir=self.config["paths"]["audio_dir"]
        )

        self.subtitle_generator = SubtitleGenerator(
            subtitles_dir=self.config["paths"]["subtitles_dir"]
        )

        self.video_assembler = VideoAssembler(
            output_dir=self.config["paths"]["final_dir"],
            fps=self.config["defaults"]["fps"]
        )

    # --- Haupt-Pipeline ---

    def create_and_generate(self, idea: str, style: str = "cinematic",
                            num_scenes: int = 5, duration_per_scene: int = 5,
                            options: Optional[dict] = None) -> str:
        """
        Erstellt ein neues Projekt und startet die Generierung.

        Args:
            idea: Text-Idee für die Geschichte
            style: Stil (cinematic, anime, etc.)
            num_scenes: Anzahl der Szenen
            duration_per_scene: Dauer pro Szene in Sekunden
            options: Zusätzliche Optionen (tts, music, subtitles, upscale, etc.)

        Returns:
            project_id
        """
        if options is None:
            options = {
                "tts_enabled": self.config["defaults"]["tts_enabled"],
                "music_enabled": self.config["defaults"]["music_enabled"],
                "subtitles_enabled": self.config["defaults"]["subtitles_enabled"],
                "upscale": self.config["defaults"]["upscale"],
                "upscale_factor": self.config["defaults"]["upscale_factor"],
                "fps": self.config["defaults"]["fps"],
                "resolution": self.config["defaults"]["resolution"],
                "video_model": self.config["models"]["video_model"],
            }

        # Projekt erstellen
        project_id = self.db.create_project(
            title=idea[:50],
            idea=idea,
            style=style,
            config={
                "num_scenes": num_scenes,
                "duration_per_scene": duration_per_scene,
                **options
            }
        )

        self.db.log(project_id, "orchestrator", f"Projekt erstellt: {style}, {num_scenes} Szenen")

        # Generierung im Hintergrund starten
        thread = threading.Thread(
            target=self._run_pipeline,
            args=(project_id, idea, style, num_scenes, duration_per_scene, options),
            daemon=True
        )
        thread.start()

        return project_id

    def _run_pipeline(self, project_id: str, idea: str, style: str,
                      num_scenes: int, duration_per_scene: int,
                      options: dict):
        """Führt die gesamte Pipeline aus (in separatem Thread)."""
        try:
            # Schritt 1: Script generieren
            self._step_script_generation(project_id, idea, style, num_scenes, duration_per_scene)

            # Schritt 2: Prompts generieren
            self._step_prompt_generation(project_id, options)

            # Schritt 3: Videos generieren (ComfyUI)
            video_results = self._step_video_generation(project_id, options)

            if not video_results:
                self.db.update_project_status(project_id, "failed")
                self.db.log(project_id, "orchestrator", "Keine Videos generiert", level="error")
                return

            # Schritt 4: Audio generieren
            audio_path = self._step_audio_generation(project_id, options)

            # Schritt 5: Untertitel generieren
            subtitle_path = self._step_subtitle_generation(project_id, options)

            # Schritt 6: Finales Video zusammensetzen
            self._step_assembly(project_id, video_results, audio_path, subtitle_path, options)

            self.db.update_project_status(project_id, "done")
            self.db.log(project_id, "orchestrator", "Projekt erfolgreich abgeschlossen!")

        except Exception as e:
            self.db.update_project_status(project_id, "failed")
            self.db.log(project_id, "orchestrator", f"Fehler: {str(e)}", level="error")

    # --- Einzelschritte ---

    def _step_script_generation(self, project_id: str, idea: str, style: str,
                                num_scenes: int, duration_per_scene: int):
        """Schritt 1: Drehbuch via LLM generieren."""
        self.db.update_project_status(project_id, "script_ready")
        self.db.log(project_id, "story_engine", "Generiere Drehbuch...")

        # Vorhandene Charaktere laden
        characters = self.db.get_characters()

        script = self.story_engine.generate_script(
            idea=idea,
            style=style,
            num_scenes=num_scenes,
            duration_per_scene=duration_per_scene,
            characters=characters
        )

        # Projekt aktualisieren
        self.db.update_project_script(project_id, script)

        # Charaktere speichern
        for char in script.get("characters", []):
            self.db.add_character(
                name=char["name"],
                description=char["description"],
                voice_model=char.get("voice", "de_DE-thorsten-medium"),
                project_id=project_id
            )

        self.db.log(project_id, "story_engine", f"Drehbuch erstellt: {script.get('title', 'Unbekannt')}")

    def _step_prompt_generation(self, project_id: str, options: dict):
        """Schritt 2: Prompts aus Drehbuch generieren."""
        self.db.update_project_status(project_id, "prompts_ready")
        self.db.log(project_id, "prompt_generator", "Generiere Prompts...")

        project = self.db.get_project(project_id)
        if not project or not project.get("script_json"):
            raise ValueError("Kein Drehbuch vorhanden")

        script = json.loads(project["script_json"])
        style = project["style"]

        # Szenen-Beschreibungen extrahieren
        scene_descriptions = self.story_engine.generate_scene_descriptions(script)

        # Style-Template laden
        style_template = self.db.get_style_by_name(style)

        # Für jede Szene Prompts generieren und speichern
        for scene_desc in scene_descriptions:
            prompts = self.prompt_generator.generate_prompts(scene_desc, style_template)
            scene_id = self.db.add_scene(
                project_id=project_id,
                scene_number=scene_desc["scene_id"],
                description=scene_desc["description"],
                prompt_positive=prompts["prompt_positive"],
                prompt_negative=prompts["prompt_negative"],
                seed=prompts["seed"],
                workflow_type=prompts["workflow_type"],
                duration_seconds=prompts["duration_seconds"]
            )

        self.db.log(project_id, "prompt_generator", f"Prompts für {len(scene_descriptions)} Szenen generiert")

    def _step_video_generation(self, project_id: str, options: dict) -> list[dict]:
        """Schritt 3: Video-Clips via ComfyUI generieren."""
        self.db.update_project_status(project_id, "generating")
        self.db.log(project_id, "comfyui", "Starte Video-Generierung...")

        scenes = self.db.get_scenes(project_id)
        clips_dir = self.config["paths"]["clips_dir"]
        results = []

        for scene in scenes:
            if scene["status"] == "done":
                results.append({
                    "scene_id": scene["id"],
                    "scene_number": scene["scene_number"],
                    "video_path": scene["video_path"],
                    "duration": scene["duration_seconds"]
                })
                continue

            # Skip failed scenes (werden beim Resume übersprungen wenn nicht explizit retried)
            if scene["status"] == "failed" and not options.get("retry_failed", False):
                self.db.log(project_id, "comfyui",
                           f"Überspringe fehlgeschlagene Szene {scene['scene_number']}",
                           scene_id=scene["id"], level="warning")
                continue

            self.db.log(project_id, "comfyui", f"Generiere Szene {scene['scene_number']}...",
                       scene_id=scene["id"])
            self.db.update_scene_status(scene["id"], "processing")

            prompt_data = {
                "prompt_positive": scene["prompt_positive"],
                "prompt_negative": scene["prompt_negative"],
                "seed": scene["seed"],
                "duration_seconds": scene["duration_seconds"],
                "motion_config": {"motion_scale": 1.0, "zoom": 1.0, "translation_x": 0, "translation_y": 0}
            }

            # Retry-Logic: bis zu 3 Versuche bei Fehlern
            max_retries = 3
            last_error = None
            for attempt in range(1, max_retries + 1):
                result = self.comfyui.generate_scene(prompt_data, scene["workflow_type"])

                if result and result.get("success"):
                    # Video herunterladen
                    output_files = result.get("output_files", [])
                    downloaded_path = None

                    for file_info in output_files:
                        filename = file_info.get("filename", "")
                        if filename.endswith((".mp4", ".webm", ".gif")):
                            downloaded = self.comfyui.download_output(filename, clips_dir)
                            if downloaded:
                                downloaded_path = downloaded
                                break

                    if downloaded_path:
                        self.db.update_scene_status(scene["id"], "done", video_path=downloaded_path)
                        results.append({
                            "scene_id": scene["id"],
                            "scene_number": scene["scene_number"],
                            "video_path": downloaded_path,
                            "duration": scene["duration_seconds"]
                        })
                        self.db.log(project_id, "comfyui", f"Szene {scene['scene_number']} fertig",
                                   scene_id=scene["id"])
                        break  # Erfolg -> nächste Szene
                    else:
                        last_error = "Download fehlgeschlagen"
                        self.db.log(project_id, "comfyui",
                                   f"Download fehlgeschlagen (Versuch {attempt}/{max_retries})",
                                   scene_id=scene["id"], level="warning")
                else:
                    last_error = result.get("error", "Unbekannter Fehler") if result else "ComfyUI nicht erreichbar"
                    self.db.log(project_id, "comfyui",
                               f"Fehler bei Versuch {attempt}/{max_retries}: {last_error}",
                               scene_id=scene["id"], level="warning")

                if attempt < max_retries:
                    time.sleep(2 ** attempt)  # Exponentielles Backoff: 2s, 4s, 8s

            if not any(r["scene_id"] == scene["id"] for r in results):
                self.db.update_scene_status(scene["id"], "failed", error_message=last_error or "Alle Versuche fehlgeschlagen")
                self.db.log(project_id, "comfyui",
                           f"Szene {scene['scene_number']} endgültig fehlgeschlagen: {last_error}",
                           scene_id=scene["id"], level="error")

        return results

    def _step_audio_generation(self, project_id: str, options: dict) -> Optional[str]:
        """Schritt 4: Audio (TTS + Musik) generieren."""
        if not options.get("tts_enabled", True):
            return None

        self.db.log(project_id, "audio_pipeline", "Generiere Audio...")

        scenes = self.db.get_scenes(project_id)
        project = self.db.get_project(project_id)
        if not project or not project.get("script_json"):
            return None

        script = json.loads(project["script_json"])
        character_map = {c["id"]: c for c in script.get("characters", [])}

        # TTS für jede Szene
        speech_files = []
        for i, scene in enumerate(scenes):
            # Finde den narrative text aus dem Script
            script_scenes = script.get("scenes", [])
            narrative = ""
            if i < len(script_scenes):
                narrative = script_scenes[i].get("narrative", "")

            if not narrative:
                continue

            # Charakter-Stimme bestimmen
            voice = "male_adult"
            char_ids = script_scenes[i].get("characters_present", []) if i < len(script_scenes) else []
            if char_ids:
                char = character_map.get(char_ids[0], {})
                voice = char.get("voice", "male_adult")

            speech_path = self.audio_pipeline.generate_speech(
                text=narrative,
                voice=voice,
                output_path=f"{self.config['paths']['audio_dir']}/speech/scene_{scene['scene_number']}.wav"
            )
            if speech_path:
                speech_files.append({"scene_number": scene["scene_number"], "path": speech_path})

        if not speech_files:
            return None

        # Musik generieren (falls gewünscht)
        music_path = None
        if options.get("music_enabled", True):
            mood = "neutral"
            if script_scenes:
                moods = [s.get("mood", "neutral") for s in script.get("scenes", [])]
                mood = max(set(moods), key=moods.count) if moods else "neutral"

            total_duration = sum(s.get("duration_seconds", 5) for s in script.get("scenes", []))
            music_path = self.audio_pipeline.generate_music(
                mood=mood,
                duration=max(30, int(total_duration) + 10)
            )

        # Audio mixen (erste Szene als Basis)
        if speech_files:
            merged = self.audio_pipeline.merge_audio_tracks(
                speech_path=speech_files[0]["path"],
                music_path=music_path
            )
            return merged

        return None

    def _step_subtitle_generation(self, project_id: str, options: dict) -> Optional[str]:
        """Schritt 5: Untertitel generieren."""
        if not options.get("subtitles_enabled", True):
            return None

        self.db.log(project_id, "subtitle_generator", "Generiere Untertitel...")

        project = self.db.get_project(project_id)
        if not project or not project.get("script_json"):
            return None

        script = json.loads(project["script_json"])
        scenes = script.get("scenes", [])

        if scenes:
            return self.subtitle_generator.generate_from_text(scenes)

        return None

    def _step_assembly(self, project_id: str, video_results: list[dict],
                       audio_path: Optional[str], subtitle_path: Optional[str],
                       options: dict):
        """Schritt 6: Finales Video zusammensetzen."""
        self.db.update_project_status(project_id, "assembling")
        self.db.log(project_id, "video_assembler", "Setze finales Video zusammen...")

        if not video_results:
            self.db.log(project_id, "video_assembler",
                       "Keine Video-Clips vorhanden - überspringe Assembly",
                       level="warning")
            return

        # Sortieren nach Szenen-Nummer
        video_results.sort(key=lambda x: x["scene_number"])

        scene_videos = []
        for v in video_results:
            if v.get("video_path") and Path(v["video_path"]).exists():
                scene_videos.append({
                    "video_path": v["video_path"],
                    "duration": v.get("duration", 5),
                    "scene_id": v.get("scene_id", "")
                })

        if not scene_videos:
            self.db.log(project_id, "video_assembler",
                       "Keine validen Video-Dateien gefunden",
                       level="warning")
            return

        # Finales Video erstellen
        final_video = self.video_assembler.assemble_scenes(
            scene_videos=scene_videos,
            audio_path=audio_path if (audio_path and Path(audio_path).exists()) else None,
            output_filename=f"final_{project_id}.mp4",
            transition="fade"
        )

        if final_video:
            # Upscaling (optional)
            if options.get("upscale", False):
                upscale_factor = options.get("upscale_factor", 2)
                upscaled = self.video_assembler.upscale_video(
                    final_video,
                    scale_factor=upscale_factor
                )
                if upscaled:
                    self.db.log(project_id, "video_assembler", f"Video hochskaliert ({(Path(final_video).stat().st_size / 1024 / 1024):.1f} MB)")
                    final_video = upscaled

            # Untertitel einbrennen (optional)
            if subtitle_path:
                subtitled = self.subtitle_generator.burn_subtitles(final_video, subtitle_path)
                if subtitled:
                    final_video = subtitled
                    self.db.log(project_id, "video_assembler", "Untertitel eingebrannt")

            self.db.log(project_id, "video_assembler", f"Finales Video: {final_video}")

    # --- Hilfsfunktionen ---

    def get_project_status(self, project_id: str) -> Optional[dict]:
        """Gibt detaillierten Status eines Projekts zurück."""
        project = self.db.get_project(project_id)
        if not project:
            return None

        scenes = self.db.get_scenes(project_id)
        logs = self.db.get_logs(project_id, limit=20)

        # Scene-Statistiken
        total_scenes = len(scenes)
        done_scenes = sum(1 for s in scenes if s["status"] == "done")
        failed_scenes = sum(1 for s in scenes if s["status"] == "failed")
        pending_scenes = sum(1 for s in scenes if s["status"] in ("pending", "processing"))

        return {
            "id": project["id"],
            "title": project["title"],
            "style": project["style"],
            "status": project["status"],
            "created_at": project["created_at"],
            "scenes": {
                "total": total_scenes,
                "done": done_scenes,
                "failed": failed_scenes,
                "pending": pending_scenes
            },
            "logs": logs[:5],  # Letzte 5 Logs
            "script_exists": bool(project.get("script_json"))
        }

    def get_available_options(self) -> dict:
        """Gibt alle verfügbaren Optionen zurück."""
        return {
            "styles": self.prompt_generator.get_available_styles(),
            "models": self.prompt_generator.get_available_models(),
            "defaults": {
                "style": self.config["defaults"]["style"],
                "num_scenes": self.config["defaults"]["num_scenes"],
                "duration_per_scene": self.config["defaults"]["duration_per_scene"],
                "fps": self.config["defaults"]["fps"],
                "resolution": self.config["defaults"]["resolution"]
            }
        }

    def get_output_path(self, project_id: str) -> Optional[str]:
        """Gibt den Pfad zum finalen Video zurück."""
        final_dir = Path(self.config["paths"]["final_dir"])
        video_path = final_dir / f"final_{project_id}.mp4"
        if video_path.exists():
            return str(video_path)

        # Alternative Namen durchsuchen
        for f in final_dir.glob(f"*{project_id}*"):
            if f.suffix in (".mp4", ".webm", ".avi", ".mov"):
                return str(f)

        return None
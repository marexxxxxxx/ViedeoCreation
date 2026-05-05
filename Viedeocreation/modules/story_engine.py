"""Viedeocreation - Modul A: Story & Script Engine
Wandelt Rohtext in strukturiertes Drehbuch um via Ollama (Llama 3.1)."""

import json
import re
import ollama
from typing import Optional


class StoryEngine:
    """Generiert ein strukturiertes Drehbuch (JSON) aus einer Textidee."""

    def __init__(self, model: str = "llama3.1:8b", temperature: float = 0.8,
                 host: str = "127.0.0.1", port: int = 11434):
        self.model = model
        self.temperature = temperature
        self.client = ollama.Client(host=f"{host}:{port}")

    def generate_script(self, idea: str, style: str = "cinematic",
                        num_scenes: int = 5, duration_per_scene: int = 5,
                        characters: Optional[list[dict]] = None) -> dict:
        """
        Generiert ein vollständiges Drehbuch aus einer Textidee.

        Args:
            idea: Beschreibung der Geschichte
            style: Stil (cinematic, anime, realistic, fantasy, horror, scifi)
            num_scenes: Anzahl der Szenen
            duration_per_scene: Dauer pro Szene in Sekunden
            characters: Optional vorhandene Charaktere

        Returns:
            dict mit dem vollständigen Drehbuch
        """
        char_context = ""
        if characters:
            char_lines = []
            for c in characters:
                char_lines.append(f"- {c.get('name', 'Unbekannt')}: {c.get('description', '')}")
            char_context = "Vorhandene Charaktere:\n" + "\n".join(char_lines)

        prompt = f"""Du bist ein professioneller Drehbuchautor. Erstelle ein detailliertes Drehbuch aus der folgenden Idee.

Stil: {style}
Anzahl Szenen: {num_scenes}
Dauer pro Szene: {duration_per_scene} Sekunden

Idee: {idea}

{char_context}

Wichtige Regeln:
1. Jede Szene baut logisch auf der vorherigen auf.
2. Charaktere müssen konsistent bleiben (gleiches Aussehen, gleiche Persönlichkeit).
3. Beschreibe Kamera-Perspektive und Bildkomposition.
4. Stimme den Ton/die Atmosphäre auf den Stil ab.

Antworte AUSSCHLIESSLICH im folgenden JSON-Format, ohne zusätzlichen Text:

{{
  "title": "Titel der Geschichte",
  "genres": ["Genre1", "Genre2"],
  "characters": [
    {{
      "id": "char1",
      "name": "Name",
      "description": "Detaillierte Beschreibung (Aussehen, Kleidung, Alter, etc.)",
      "voice": "male_young|male_adult|female_young|female_adult"
    }}
  ],
  "scenes": [
    {{
      "id": 1,
      "description": "Was passiert in der Szene",
      "location": "Ort der Handlung",
      "mood": "Stimmung/Atmosphäre",
      "duration_seconds": {duration_per_scene},
      "characters_present": ["char1"],
      "camera": "Kamera-Perspektive und Bewegung",
      "narrative": "Erzähltext für Voice-Over (auf Deutsch)",
      "action": "Beschreibung der Handlung/Aktion"
    }}
  ],
  "narrative_flow": "Kurze Beschreibung des narrativen Bogens"
}}"""

        response = self.client.generate(
            model=self.model,
            prompt=prompt,
            options={
                "temperature": self.temperature,
                "num_predict": 4096,
            }
        )

        raw_text = response.get("response", "")
        script = self._parse_json_response(raw_text)

        # Fallback: Bei JSON-Fehler Standard-Struktur erzeugen
        if not script:
            script = self._fallback_script(idea, style, num_scenes, duration_per_scene)

        return script

    def generate_scene_descriptions(self, script: dict) -> list[dict]:
        """
        Verfeinert die Szenenbeschreibungen mit mehr Details für Prompt-Generator.
        """
        scenes = script.get("scenes", [])
        characters = script.get("characters", [])
        char_map = {c["id"]: c for c in characters}

        refined = []
        for scene in scenes:
            char_refs = []
            for cid in scene.get("characters_present", []):
                if cid in char_map:
                    char_refs.append(char_map[cid]["description"])

            refined.append({
                "scene_id": scene["id"],
                "description": scene.get("description", ""),
                "location": scene.get("location", ""),
                "mood": scene.get("mood", ""),
                "duration_seconds": scene.get("duration_seconds", 5),
                "characters_present": char_refs,
                "camera": scene.get("camera", "weite Einstellung"),
                "narrative": scene.get("narrative", ""),
                "action": scene.get("action", ""),
                "title": script.get("title", "Unbekannte Geschichte"),
                "style": script.get("genres", [])
            })

        return refined

    def _parse_json_response(self, text: str) -> Optional[dict]:
        """Extrahiert JSON aus der LLM-Antwort."""
        # Versuche, JSON zwischen ```json und ``` zu finden
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', text)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass

        # Versuche, JSON direkt zu parsen (finde { ... })
        brace_match = re.search(r'\{[\s\S]*\}', text)
        if brace_match:
            try:
                return json.loads(brace_match.group(0))
            except json.JSONDecodeError:
                pass

        return None

    def _fallback_script(self, idea: str, style: str, num_scenes: int,
                         duration: int) -> dict:
        """Erzeugt ein einfaches Drehbuch als Fallback."""
        return {
            "title": idea[:50] + "..." if len(idea) > 50 else idea,
            "genres": [style],
            "characters": [
                {
                    "id": "protagonist",
                    "name": "Protagonist",
                    "description": f"Hauptfigur in einer {style} Geschichte",
                    "voice": "male_adult"
                }
            ],
            "scenes": [
                {
                    "id": i + 1,
                    "description": f"Szene {i + 1}",
                    "location": "Unbekannt",
                    "mood": "neutral",
                    "duration_seconds": duration,
                    "characters_present": ["protagonist"],
                    "camera": "weite Einstellung",
                    "narrative": f"Teil {i + 1} der Geschichte: {idea}",
                    "action": "Die Handlung entwickelt sich weiter."
                }
                for i in range(num_scenes)
            ],
            "narrative_flow": f"Eine {style} Geschichte basierend auf: {idea}"
        }
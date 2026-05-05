"""Viedeocreation - Modul B: Prompt Generator
Erzeugt aus Szenen-Beschreibungen detaillierte Stable-Diffusion-Prompts."""

import hashlib
from typing import Optional


class PromptGenerator:
    """Generiert aus Szenen-Deskriptionen positive/negative Prompts + Seeds."""

    # Style-Templates (werden mit Datenbank-Einträgen gemerged)
    STYLE_TEMPLATES = {
        "cinematic": {
            "positive": "cinematic lighting, movie still, 4k, highly detailed, film grain, dramatic shadows, depth of field, epic composition",
            "negative": "cartoon, anime, illustration, painting, blurry, distorted, low quality, watermark, text, logo"
        },
        "anime": {
            "positive": "anime style, cel shaded, vibrant colors, clean lines, manga aesthetic, Studio Ghibli inspired, beautiful detailed background",
            "negative": "photorealistic, 3d render, live action, realistic, blurry, deformed, ugly, low quality"
        },
        "realistic": {
            "positive": "photorealistic, detailed texture, natural lighting, 8k, sharp focus, real life, highly detailed face, skin texture",
            "negative": "cartoon, anime, illustration, painting, blurry, distorted, low quality, deformed, extra limbs"
        },
        "fantasy": {
            "positive": "fantasy art, magical, ethereal, glowing, epic landscape, mystical, Dungeons and Dragons style, dramatic sky",
            "negative": "modern, urban, realistic, scifi, low quality, blurry, deformed, ugly"
        },
        "horror": {
            "positive": "dark, horror, gritty, terrifying, shadows, blood, dark ambient, creepy atmosphere, grim, desolate",
            "negative": "bright, cheerful, colorful, cartoon, anime, happy, sunny, cute"
        },
        "scifi": {
            "positive": "science fiction, futuristic, cyberpunk, neon, holographic, advanced technology, sleek, metallic, glowing circuits",
            "negative": "medieval, fantasy, historical, organic, nature, rustic, vintage"
        }
    }

    # Kameraperspektive -> Prompt-Erweiterung
    CAMERA_PROMPTS = {
        "weite Einstellung": "wide shot, establishing shot",
        "nahaufnahme": "close-up shot, detailed view",
        "halbnah": "medium shot",
        "vogelperspektive": "bird's eye view, top-down",
        "froschperspektive": "low angle shot, worm's eye view",
        "zoom": "zoom in, dynamic shot",
        "kamerafahrt": "camera tracking shot, motion blur",
        "schulterblick": "over the shoulder shot",
        "panorama": "panoramic view, sweeping landscape",
    }

    # Wetter/Stimmung -> Prompt-Erweiterung
    MOOD_PROMPTS = {
        "geheimnisvoll": "misty, mysterious, fog, ethereal, dark ambient",
        "düster": "dark, gloomy, ominous, shadowy, brooding",
        "fröhlich": "bright, sunny, cheerful, warm colors, golden hour",
        "traurig": "rainy, blue tones, melancholic, soft lighting",
        "bedrohlich": "storm clouds, lightning, threatening, intense shadows",
        "romantisch": "sunset, soft lighting, warm glow, pastel colors, dreamy",
        "action": "dynamic, motion blur, dramatic lighting, fast paced",
        "ruhig": "peaceful, serene, soft lighting, calm colors, morning light",
        "episch": "epic scale, dramatic lighting, grand vista, heroic",
        "neutral": "balanced lighting, clear view, natural colors",
    }

    # Motion Presets für AnimateDiff
    MOTION_PRESETS = {
        "langsamer Zoom": {
            "motion_scale": 1.0,
            "zoom": 1.02,
            "translation_x": 0,
            "translation_y": 0
        },
        "kamerafahrt": {
            "motion_scale": 1.5,
            "zoom": 1.0,
            "translation_x": 5,
            "translation_y": 0
        },
        "schwenk": {
            "motion_scale": 1.2,
            "zoom": 1.0,
            "translation_x": 0,
            "translation_y": 3
        },
        "statisch": {
            "motion_scale": 0.5,
            "zoom": 1.0,
            "translation_x": 0,
            "translation_y": 0
        }
    }

    def __init__(self, default_style: str = "cinematic"):
        self.default_style = default_style

    def generate_prompts(self, scene: dict, style_template: Optional[dict] = None) -> dict:
        """
        Erzeugt positive/negative Prompts und Konfiguration für eine Szene.

        Args:
            scene: Szenen-Beschreibung (aus StoryEngine.generate_scene_descriptions())
            style_template: Optional Style aus Datenbank

        Returns:
            dict mit prompt_positive, prompt_negative, seed, workflow_type, motion_config
        """
        # Style-Template
        styles = scene.get("style", [self.default_style])
        style_name = styles[0].lower() if isinstance(styles, list) else styles.lower() if isinstance(styles, str) else self.default_style
        style_key = style_name if style_name in self.STYLE_TEMPLATES else self.default_style

        if style_template:
            base_pos = style_template.get("positive_template", "")
            base_neg = style_template.get("negative_template", "")
        else:
            base_pos = self.STYLE_TEMPLATES.get(style_key, {}).get("positive", "")
            base_neg = self.STYLE_TEMPLATES.get(style_key, {}).get("negative", "")

        # Einzelteile
        description = scene.get("description", "")
        location = scene.get("location", "")
        mood = scene.get("mood", "neutral")
        camera = scene.get("camera", "weite Einstellung")
        characters = scene.get("characters_present", [])
        action = scene.get("action", "")

        # Character-Beschreibungen
        char_descriptions = ", ".join(characters) if characters else ""

        # Kamera-Prompt
        camera_prompt = ""
        for key, prompt in self.CAMERA_PROMPTS.items():
            if key.lower() in camera.lower() or camera.lower() in key.lower():
                camera_prompt = prompt
                break
        if not camera_prompt:
            camera_prompt = camera

        # Mood-Prompt
        mood_prompt = ""
        for key, prompt in self.MOOD_PROMPTS.items():
            if key.lower() in mood.lower():
                mood_prompt = prompt
                break
        if not mood_prompt:
            mood_prompt = mood

        # Positive Prompt zusammenbauen
        pos_parts = [
            description,
            location,
            char_descriptions,
            action,
            camera_prompt,
            mood_prompt,
            base_pos
        ]
        positive_prompt = ", ".join(p for p in pos_parts if p)

        # Negative Prompt
        negative_prompt = base_neg

        # Workflow-Typ bestimmen
        workflow_type = self._determine_workflow_type(scene)

        # Seed berechnen (deterministisch aus Scene-ID)
        seed = self._calculate_seed(scene.get("scene_id", 1))

        # Motion Config
        motion_config = self._get_motion_config(camera)

        return {
            "prompt_positive": positive_prompt,
            "prompt_negative": negative_prompt,
            "seed": seed,
            "workflow_type": workflow_type,
            "motion_config": motion_config,
            "duration_seconds": scene.get("duration_seconds", 5)
        }

    def _determine_workflow_type(self, scene: dict) -> str:
        """Bestimmt den Workflow-Typ basierend auf Szenen-Inhalt."""
        has_characters = len(scene.get("characters_present", [])) > 0
        has_action = bool(scene.get("action", ""))

        if has_characters and has_action:
            return "full"  # T2I + ControlNet + IP-Adapter + I2V
        elif has_characters:
            return "i2v"  # Image-to-Video (Charakter-Referenz)
        else:
            return "t2v"  # Text-to-Video (reine Umgebung)

    def _calculate_seed(self, scene_id: int) -> int:
        """Berechnet deterministischen Seed aus Scene-ID."""
        hash_obj = hashlib.sha256(str(scene_id).encode())
        return int(hash_obj.hexdigest()[:8], 16) % (2**31)

    def _get_motion_config(self, camera_description: str) -> dict:
        """Bestimmt Motion-Konfiguration aus Kamerabeschreibung."""
        for key, config in self.MOTION_PRESETS.items():
            if key.lower() in camera_description.lower():
                return config
        return self.MOTION_PRESETS["statisch"]

    def get_available_styles(self) -> list[str]:
        """Gibt Liste der verfügbaren Styles zurück."""
        return list(self.STYLE_TEMPLATES.keys())

    def get_available_models(self) -> dict:
        """Gibt verfügbare Modelle/Modi zurück."""
        return {
            "base_models": ["sdxl", "sd3.5", "flux"],
            "video_models": ["animatediff", "cogvideox", "hybrid"],
            "styles": self.get_available_styles(),
            "resolutions": [
                {"width": 512, "height": 512},
                {"width": 768, "height": 768},
                {"width": 1024, "height": 1024},
                {"width": 1088, "height": 832},
                {"width": 1216, "height": 832}
            ],
            "fps_options": [8, 12, 16, 24],
            "duration_options": [3, 5, 8, 10]
        }
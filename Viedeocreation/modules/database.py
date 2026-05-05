"""Viedeocreation - SQLite Datenbank-Modul"""

import sqlite3
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional


class Database:
    """Verwaltet SQLite-Datenbank für Projekte, Szenen, Charaktere und Styles."""

    def __init__(self, db_path: str = "viedeocreation.db"):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        """Erstellt alle Tabellen falls nicht vorhanden."""
        conn = self._get_connection()
        cursor = conn.cursor()

        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                idea TEXT NOT NULL,
                style TEXT NOT NULL DEFAULT 'cinematic',
                config_json TEXT,
                script_json TEXT,
                status TEXT DEFAULT 'created',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY,
                project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
                scene_number INTEGER NOT NULL,
                description TEXT,
                prompt_positive TEXT,
                prompt_negative TEXT,
                seed INTEGER,
                workflow_type TEXT DEFAULT 't2v',
                status TEXT DEFAULT 'pending',
                video_path TEXT,
                duration_seconds REAL DEFAULT 5.0,
                error_message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS characters (
                id TEXT PRIMARY KEY,
                project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
                name TEXT NOT NULL,
                description TEXT,
                reference_image_path TEXT,
                voice_model TEXT DEFAULT 'de_DE-thorsten-medium',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS styles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                base_model TEXT DEFAULT 'sdxl',
                positive_template TEXT,
                negative_template TEXT,
                lora_name TEXT,
                reference_image_path TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS generation_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                scene_id TEXT,
                module TEXT NOT NULL,
                message TEXT,
                level TEXT DEFAULT 'info',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.commit()
        conn.close()

    # --- Projekte ---

    def create_project(self, title: str, idea: str, style: str = "cinematic",
                       config: Optional[dict] = None) -> str:
        project_id = str(uuid.uuid4())[:8]
        conn = self._get_connection()
        conn.execute(
            "INSERT INTO projects (id, title, idea, style, config_json) VALUES (?, ?, ?, ?, ?)",
            (project_id, title, idea, style, json.dumps(config or {}))
        )
        conn.commit()
        conn.close()
        return project_id

    def get_project(self, project_id: str) -> Optional[dict]:
        conn = self._get_connection()
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        conn.close()
        if row:
            return dict(row)
        return None

    def get_all_projects(self) -> list[dict]:
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT id, title, style, status, created_at FROM projects ORDER BY created_at DESC"
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def update_project_status(self, project_id: str, status: str):
        conn = self._get_connection()
        conn.execute(
            "UPDATE projects SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, project_id)
        )
        conn.commit()
        conn.close()

    def update_project_script(self, project_id: str, script_json: dict):
        conn = self._get_connection()
        conn.execute(
            "UPDATE projects SET script_json = ?, status = 'script_ready', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(script_json, ensure_ascii=False), project_id)
        )
        conn.commit()
        conn.close()

    # --- Szenen ---

    def add_scene(self, project_id: str, scene_number: int, description: str,
                  prompt_positive: str = "", prompt_negative: str = "",
                  seed: int = 0, workflow_type: str = "t2v",
                  duration_seconds: float = 5.0) -> str:
        scene_id = str(uuid.uuid4())[:8]
        conn = self._get_connection()
        conn.execute(
            """INSERT INTO scenes 
               (id, project_id, scene_number, description, prompt_positive,
                prompt_negative, seed, workflow_type, duration_seconds)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (scene_id, project_id, scene_number, description,
             prompt_positive, prompt_negative, seed, workflow_type, duration_seconds)
        )
        conn.commit()
        conn.close()
        return scene_id

    def get_scenes(self, project_id: str) -> list[dict]:
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT * FROM scenes WHERE project_id = ? ORDER BY scene_number",
            (project_id,)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def update_scene_status(self, scene_id: str, status: str,
                            video_path: Optional[str] = None,
                            error_message: Optional[str] = None):
        conn = self._get_connection()
        if video_path:
            conn.execute(
                "UPDATE scenes SET status = ?, video_path = ? WHERE id = ?",
                (status, video_path, scene_id)
            )
        elif error_message:
            conn.execute(
                "UPDATE scenes SET status = ?, error_message = ? WHERE id = ?",
                (status, error_message, scene_id)
            )
        else:
            conn.execute(
                "UPDATE scenes SET status = ? WHERE id = ?",
                (status, scene_id)
            )
        conn.commit()
        conn.close()

    def update_scene_prompts(self, scene_id: str, prompt_positive: str,
                             prompt_negative: str, seed: int, workflow_type: str):
        conn = self._get_connection()
        conn.execute(
            "UPDATE scenes SET prompt_positive = ?, prompt_negative = ?, seed = ?, workflow_type = ? WHERE id = ?",
            (prompt_positive, prompt_negative, seed, workflow_type, scene_id)
        )
        conn.commit()
        conn.close()

    # --- Charaktere ---

    def add_character(self, name: str, description: str,
                      reference_image_path: str = "",
                      voice_model: str = "de_DE-thorsten-medium",
                      project_id: Optional[str] = None) -> str:
        char_id = str(uuid.uuid4())[:8]
        conn = self._get_connection()
        conn.execute(
            "INSERT INTO characters (id, project_id, name, description, reference_image_path, voice_model) VALUES (?, ?, ?, ?, ?, ?)",
            (char_id, project_id, name, description, reference_image_path, voice_model)
        )
        conn.commit()
        conn.close()
        return char_id

    def get_characters(self, project_id: Optional[str] = None) -> list[dict]:
        conn = self._get_connection()
        if project_id:
            rows = conn.execute(
                "SELECT * FROM characters WHERE project_id = ? OR project_id IS NULL",
                (project_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM characters").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # --- Styles ---

    def add_style(self, name: str, base_model: str = "sdxl",
                  positive_template: str = "", negative_template: str = "",
                  lora_name: str = "", reference_image_path: str = "") -> str:
        style_id = str(uuid.uuid4())[:8]
        conn = self._get_connection()
        conn.execute(
            """INSERT INTO styles 
               (id, name, base_model, positive_template, negative_template, lora_name, reference_image_path)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (style_id, name, base_model, positive_template, negative_template, lora_name, reference_image_path)
        )
        conn.commit()
        conn.close()
        return style_id

    def get_styles(self) -> list[dict]:
        conn = self._get_connection()
        rows = conn.execute("SELECT * FROM styles").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_style_by_name(self, name: str) -> Optional[dict]:
        conn = self._get_connection()
        row = conn.execute("SELECT * FROM styles WHERE name = ?", (name,)).fetchone()
        conn.close()
        if row:
            return dict(row)
        return None

    # --- Default Styles installieren ---

    def install_default_styles(self):
        """Erstellt Standard-Styles falls nicht vorhanden."""
        defaults = [
            {
                "name": "cinematic",
                "base_model": "sdxl",
                "positive_template": "cinematic lighting, movie still, 4k, highly detailed, film grain, dramatic shadows, depth of field",
                "negative_template": "cartoon, anime, illustration, painting, blurry, distorted, low quality, watermark"
            },
            {
                "name": "anime",
                "base_model": "sdxl",
                "positive_template": "anime style, cel shaded, vibrant colors, clean lines, manga aesthetic, Studio Ghibli inspired",
                "negative_template": "photorealistic, 3d render, live action, realistic, blurry, deformed"
            },
            {
                "name": "realistic",
                "base_model": "sdxl",
                "positive_template": "photorealistic, detailed texture, natural lighting, 8k, sharp focus, real life",
                "negative_template": "cartoon, anime, illustration, painting, blurry, distorted, low quality"
            },
            {
                "name": "fantasy",
                "base_model": "sdxl",
                "positive_template": "fantasy art, magical, ethereal, glowing, epic landscape, mystical, Dungeons and Dragons style",
                "negative_template": "modern, urban, realistic, scifi, low quality, blurry"
            },
            {
                "name": "horror",
                "base_model": "sdxl",
                "positive_template": "dark, horror, gritty, terrifying, shadows, blood, dark ambient, creepy atmosphere",
                "negative_template": "bright, cheerful, colorful, cartoon, anime, happy"
            },
            {
                "name": "scifi",
                "base_model": "sdxl",
                "positive_template": "science fiction, futuristic, cyberpunk, neon, holographic, advanced technology, sleek",
                "negative_template": "medieval, fantasy, historical, organic, nature"
            },
        ]
        for s in defaults:
            existing = self.get_style_by_name(s["name"])
            if not existing:
                self.add_style(**s)

    # --- Logging ---

    def log(self, project_id: str, module: str, message: str,
            scene_id: Optional[str] = None, level: str = "info"):
        conn = self._get_connection()
        conn.execute(
            "INSERT INTO generation_log (project_id, scene_id, module, message, level) VALUES (?, ?, ?, ?, ?)",
            (project_id, scene_id, module, message, level)
        )
        conn.commit()
        conn.close()

    def get_logs(self, project_id: str, limit: int = 100) -> list[dict]:
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT * FROM generation_log WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
            (project_id, limit)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
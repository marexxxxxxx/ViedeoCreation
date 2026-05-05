"""Viedeocreation - Modul D(2): Subtitle Generator
Erzeugt Untertitel via Whisper und generiert SRT-Dateien."""

import subprocess
import re
from pathlib import Path
from typing import Optional


class SubtitleGenerator:
    """Erzeugt SRT-Untertiteldateien aus Text oder Audio."""

    def __init__(self, subtitles_dir: str = "output/subtitles"):
        self.subtitles_dir = Path(subtitles_dir)
        self.subtitles_dir.mkdir(parents=True, exist_ok=True)
        self._whisper_available = self._check_whisper()

    def _check_whisper(self) -> bool:
        """Prüft ob Whisper verfügbar ist."""
        try:
            import whisper
            return True
        except ImportError:
            return False

    def generate_from_text(self, scenes: list[dict],
                           fps: int = 24) -> str:
        """
        Erzeugt eine SRT-Datei aus Szenen-Texten.
        Verwendet die Erzähltexte (narrative) aus dem Drehbuch.

        Args:
            scenes: Liste von Szenen mit narrative und duration_seconds
            fps: Frames pro Sekunde

        Returns:
            Pfad zur SRT-Datei
        """
        srt_path = self.subtitles_dir / "subtitles.srt"
        start_time = 0.0

        with open(srt_path, "w", encoding="utf-8") as f:
            for i, scene in enumerate(scenes, 1):
                text = scene.get("narrative", scene.get("description", ""))
                if not text:
                    continue

                duration = scene.get("duration_seconds", 5.0)
                end_time = start_time + duration

                # SRT-Eintrag
                f.write(f"{i}\n")
                f.write(f"{self._format_time(start_time)} --> {self._format_time(end_time)}\n")
                f.write(f"{text}\n\n")

                start_time = end_time

        return str(srt_path)

    def generate_from_audio(self, audio_path: str,
                            language: str = "de") -> Optional[str]:
        """
        Erzeugt SRT aus einer Audio-Datei via Whisper.

        Args:
            audio_path: Pfad zur Audio-Datei
            language: Sprachcode (de, en, etc.)

        Returns:
            Pfad zur SRT-Datei oder None
        """
        if not self._whisper_available:
            return None

        try:
            import whisper

            model = whisper.load_model("base")
            result = model.transcribe(
                audio_path,
                language=language,
                task="transcribe",
                verbose=False
            )

            # SRT generieren
            srt_path = self.subtitles_dir / "whisper_subtitles.srt"
            with open(srt_path, "w", encoding="utf-8") as f:
                for i, segment in enumerate(result.get("segments", []), 1):
                    start = segment.get("start", 0)
                    end = segment.get("end", start + 1)
                    text = segment.get("text", "").strip()

                    if not text:
                        continue

                    f.write(f"{i}\n")
                    f.write(f"{self._format_time(start)} --> {self._format_time(end)}\n")
                    f.write(f"{text}\n\n")

            return str(srt_path)

        except Exception:
            return None

    def generate_simple_srt(self, text: str, duration: float = 5.0) -> str:
        """
        Erzeugt eine einfache SRT-Datei mit einem Eintrag.

        Args:
            text: Text für den Untertitel
            duration: Dauer in Sekunden

        Returns:
            Pfad zur SRT-Datei
        """
        srt_path = self.subtitles_dir / "simple_subtitle.srt"
        with open(srt_path, "w", encoding="utf-8") as f:
            f.write("1\n")
            f.write(f"00:00:00,000 --> {self._format_time(duration)}\n")
            f.write(f"{text}\n")

        return str(srt_path)

    def _format_time(self, seconds: float) -> str:
        """Formatiert Sekunden in SRT-Zeitformat (HH:MM:SS,mmm)."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds - int(seconds)) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

    def burn_subtitles(self, video_path: str, srt_path: str,
                       output_path: Optional[str] = None) -> Optional[str]:
        """
        Brennt Untertitel in ein Video ein (via FFmpeg).

        Args:
            video_path: Pfad zum Video
            srt_path: Pfad zur SRT-Datei
            output_path: Optional Ausgabepfad

        Returns:
            Pfad zum Video mit eingebrannten Untertiteln oder None
        """
        if not Path(srt_path).exists():
            return video_path

        if output_path is None:
            p = Path(video_path)
            output_path = str(p.parent / f"{p.stem}_subtitled{p.suffix}")

        try:
            cmd = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-vf", f"subtitles={srt_path}",
                "-c:a", "copy",
                output_path
            ]
            subprocess.run(cmd, capture_output=True, timeout=120)

            if Path(output_path).exists():
                return output_path
        except subprocess.SubprocessError:
            pass

        return video_path
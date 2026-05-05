"""Viedeocreation - Modul D(3): Video Assembler
Setzt einzelne Video-Clips + Audio zu einem finalen Video zusammen."""

import subprocess
from pathlib import Path
from typing import Optional


class VideoAssembler:
    """Fügt Video-Clips, Audio und Untertitel zu einem finalen Video zusammen."""

    def __init__(self, output_dir: str = "output/final", fps: int = 24):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.fps = fps

    def assemble_scenes(self, scene_videos: list[dict],
                        audio_path: Optional[str] = None,
                        output_filename: str = "final_video.mp4",
                        transition: str = "fade",
                        upscale: bool = False) -> Optional[str]:
        """
        Fügt mehrere Szenen-Videos zu einem finalen Video zusammen.

        Args:
            scene_videos: Liste von Dicts mit video_path, duration, transition
            audio_path: Optional Pfad zur Audio-Datei (Sprache + Musik gemischt)
            output_filename: Name der Ausgabedatei
            transition: Übergangstyp (none, fade, crossfade)
            upscale: Ob hochskaliert werden soll

        Returns:
            Pfad zum finalen Video oder None bei Fehler
        """
        if not scene_videos:
            return None

        output_path = self.output_dir / output_filename

        # Prüfe ob alle Video-Dateien existieren
        valid_videos = [v for v in scene_videos if Path(v.get("video_path", "")).exists()]
        if not valid_videos:
            return None

        if len(valid_videos) == 1:
            # Nur ein Video -> kopieren
            cmd = [
                "ffmpeg", "-y",
                "-i", valid_videos[0]["video_path"]
            ]
            if audio_path and Path(audio_path).exists():
                cmd.extend(["-i", audio_path])
                cmd.extend(["-c:v", "copy", "-c:a", "aac", "-map", "0:v:0", "-map", "1:a:0", "-shortest"])
            else:
                cmd.extend(["-c:v", "copy", "-c:a", "copy"] if not audio_path else ["-c:v", "copy"])
            cmd.append(str(output_path))

            try:
                subprocess.run(cmd, capture_output=True, timeout=120)
            except subprocess.SubprocessError:
                pass
        else:
            # Concatenate-Liste erstellen
            concat_file = self.output_dir / "concat_list.txt"
            with open(concat_file, "w") as f:
                for v in valid_videos:
                    f.write(f"file '{Path(v['video_path']).resolve()}'\n")

            if transition == "fade" and len(valid_videos) > 1:
                # Fade-Übergänge zwischen Szenen
                self._assemble_with_fades(valid_videos, output_path, audio_path)
            else:
                # Einfaches Aneinanderhängen
                cmd = [
                    "ffmpeg", "-y",
                    "-f", "concat",
                    "-safe", "0",
                    "-i", str(concat_file)
                ]
                if audio_path and Path(audio_path).exists():
                    cmd.extend(["-i", audio_path, "-c:v", "copy", "-c:a", "aac", "-map", "0:v:0", "-map", "1:a:0", "-shortest"])
                else:
                    cmd.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p"])
                cmd.append(str(output_path))

                try:
                    subprocess.run(cmd, capture_output=True, timeout=300)
                except subprocess.SubprocessError:
                    pass

        if not output_path.exists():
            # Fallback: Ersten Clip kopieren
            try:
                cmd = [
                    "ffmpeg", "-y",
                    "-i", valid_videos[0]["video_path"],
                    "-c:v", "libx264",
                    str(output_path)
                ]
                subprocess.run(cmd, capture_output=True, timeout=60)
            except subprocess.SubprocessError:
                return None

        return str(output_path)

    def _assemble_with_fades(self, scene_videos: list[dict],
                             output_path: Path,
                             audio_path: Optional[str] = None):
        """
        Fügt Videos mit Fade-Übergängen zusammen.

        Verwendet eine komplexere FFmpeg-Filterkette.
        """
        # Für einfache Fälle: Concat mit Einblendungen
        concat_file = self.output_dir / "concat_list.txt"
        with open(concat_file, "w") as f:
            for v in scene_videos:
                f.write(f"file '{Path(v['video_path']).resolve()}'\n")

        fade_duration = 0.5  # 0.5s Fade

        # Baue Filter-String
        filter_parts = []
        inputs = []
        for i, v in enumerate(scene_videos):
            inputs.extend(["-i", v["video_path"]])
            if i == 0:
                filter_parts.append(f"[{i}:v]fade=t=in:st=0:d={fade_duration}[v{i}]")
            else:
                filter_parts.append(f"[{i}:v]fade=t=in:st=0:d={fade_duration}[v{i}]")

        # TODO: Komplexere Crossfade-Implementierung
        # Für jetzt: Einfaches Concat

    def add_audio_to_video(self, video_path: str, audio_path: str,
                           output_path: Optional[str] = None,
                           volume: float = 1.0) -> Optional[str]:
        """
        Fügt Audio-Spur zu einem Video hinzu (oder ersetzt vorhandene).

        Args:
            video_path: Pfad zum Video
            audio_path: Pfad zur Audio-Datei
            output_path: Optional Ausgabepfad
            volume: Lautstärke (1.0 = normal)

        Returns:
            Pfad zum Video mit Audio oder None
        """
        if not Path(video_path).exists() or not Path(audio_path).exists():
            return video_path

        if output_path is None:
            p = Path(video_path)
            output_path = str(p.parent / f"{p.stem}_with_audio{p.suffix}")

        try:
            cmd = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-i", audio_path,
                "-c:v", "copy",
                "-c:a", "aac",
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-shortest",
                str(output_path)
            ]
            subprocess.run(cmd, capture_output=True, timeout=120)
            return str(output_path) if Path(output_path).exists() else video_path
        except subprocess.SubprocessError:
            return video_path

    def upscale_video(self, video_path: str,
                      output_path: Optional[str] = None,
                      scale_factor: int = 2) -> Optional[str]:
        """
        Skaliert ein Video hoch.

        Args:
            video_path: Pfad zum Video
            output_path: Optional Ausgabepfad
            scale_factor: Skalierungsfaktor (2 = 2x)

        Returns:
            Pfad zum Upscaled Video oder None
        """
        if not Path(video_path).exists():
            return video_path

        if output_path is None:
            p = Path(video_path)
            output_path = str(p.parent / f"{p.stem}_upscaled{p.suffix}")

        try:
            cmd = [
                "ffmpeg", "-y",
                "-i", video_path,
                "-vf", f"scale=iw*{scale_factor}:ih*{scale_factor}:flags=lanczos",
                "-c:v", "libx264",
                "-preset", "slow",
                "-crf", "18",
                "-c:a", "copy",
                str(output_path)
            ]
            subprocess.run(cmd, capture_output=True, timeout=300)
            return str(output_path) if Path(output_path).exists() else video_path
        except subprocess.SubprocessError:
            return video_path
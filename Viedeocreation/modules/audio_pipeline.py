"""Viedeocreation - Modul D(1): Audio Pipeline
TTS + Musik + Soundeffekte via Piper TTS und MusicGen."""

import subprocess
import json
from pathlib import Path
from typing import Optional


class AudioPipeline:
    """Erzeugt Sprachausgabe (TTS), Hintergrundmusik und Soundeffekte."""

    # Piper TTS Stimmen (deutsch)
    AVAILABLE_VOICES = {
        "male_young": "de_DE-thorsten-medium",
        "male_adult": "de_DE-ramona-medium",
        "female_young": "de_DE-eva-medium-x",
        "female_adult": "de_DE-kerstin-medium",
    }

    # Soundeffekte die per FFmpeg generiert werden können
    SFX_GENERATORS = {
        "wind": "anoisesrc color=pink seed=42 duration={duration}",
        "rain": "anoisesrc color=brown seed=42 duration={duration}",
        "thunder": "anoisesrc color=white seed=42 duration={duration}",
        "steps": "anoisesrc color=pink seed=42 duration={duration}",
        "water": "anoisesrc color=brown seed=42 duration={duration}",
        "fire": "anoisesrc color=white seed=42 duration={duration}",
        "heartbeat": "anoisesrc color=brown seed=42 duration={duration}",
        "silence": "anullsrc duration={duration}",
    }

    def __init__(self, audio_dir: str = "output/audio",
                 piper_path: str = "piper"):
        self.audio_dir = Path(audio_dir)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.piper_path = piper_path

        # Prüfe ob Piper installiert ist
        self._piper_available = self._check_piper()

    def _check_piper(self) -> bool:
        """Prüft ob Piper TTS verfügbar ist."""
        try:
            result = subprocess.run(
                [self.piper_path, "--help"],
                capture_output=True, timeout=5
            )
            return result.returncode == 0
        except (subprocess.SubprocessError, FileNotFoundError):
            return False

    def piper_available(self) -> bool:
        return self._piper_available

    def generate_speech(self, text: str, voice: str = "male_adult",
                        output_path: Optional[str] = None) -> Optional[str]:
        """
        Generiert Sprachausgabe via Piper TTS.

        Args:
            text: Text der vorgelesen werden soll
            voice: Stimme (male_young, male_adult, female_young, female_adult)
            output_path: Optional spezifischer Pfad

        Returns:
            Pfad zur WAV-Datei oder None bei Fehler
        """
        if not self._piper_available:
            return self._fallback_silence(text, output_path)

        voice_model = self.AVAILABLE_VOICES.get(voice, "de_DE-thorsten-medium")

        if output_path is None:
            output_path = str(self.audio_dir / "speech" / f"speech_{hash(text) % 10000}.wav")

        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Suche Piper-Modell
        model_path = self._find_piper_model(voice_model)
        if not model_path:
            return self._fallback_silence(text, output_path)

        try:
            cmd = [
                self.piper_path, "--model", model_path,
                "--output-file", str(out_path)
            ]
            proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
            proc.wait(timeout=60)

            if out_path.exists() and out_path.stat().st_size > 100:
                return str(out_path)

        except (subprocess.SubprocessError, FileNotFoundError) as e:
            pass

        return self._fallback_silence(text, output_path)

    def _find_piper_model(self, voice_model: str) -> Optional[str]:
        """Sucht nach Piper-Modell-Datei an bekannten Pfaden."""
        search_paths = [
            Path.home() / ".local/share/piper" / f"{voice_model}.onnx",
            Path.home() / ".local/share/piper-tts" / f"{voice_model}.onnx",
            Path("/usr/share/piper") / f"{voice_model}.onnx",
            Path("/usr/local/share/piper") / f"{voice_model}.onnx",
        ]
        for p in search_paths:
            if p.exists():
                return str(p)

        # Suche auch .json-Dateien für Voice-Mapping
        json_path = Path.home() / f".local/share/piper/{voice_model}.json"
        if not json_path.exists():
            json_path = Path(f"/usr/share/piper/voices.json")
            if json_path.exists():
                try:
                    with open(json_path) as f:
                        voices = json.load(f)
                    if voice_model in voices:
                        return str(Path.home() / ".local/share/piper" / voices[voice_model]["model"])
                except (json.JSONDecodeError, KeyError):
                    pass

        return None

    def _fallback_silence(self, text: str, output_path: str) -> str:
        """Erzeugt eine Stille-Datei als Fallback wenn Piper nicht verfügbar."""
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Dauer aus Text grob schätzen (~5 Zeichen pro Sekunde)
        duration = max(1.0, len(text) / 10)

        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", f"anullsrc=r=22050:cl=mono",
            "-t", str(duration),
            "-acodec", "pcm_s16le",
            str(out_path)
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=10)
        except subprocess.SubprocessError:
            pass

        return str(out_path)

    def generate_music(self, mood: str = "neutral", duration: int = 30,
                       output_path: Optional[str] = None) -> Optional[str]:
        """
        Generiert Hintergrundmusik.
        Verwendet MusicGen wenn verfügbar, sonst FFmpeg-Ton.

        Args:
            mood: Stimmung (neutral, happy, sad, epic, dark, tense)
            duration: Länge in Sekunden
            output_path: Optional spezifischer Pfad

        Returns:
            Pfad zur Musikdatei oder None
        """
        if output_path is None:
            output_path = str(self.audio_dir / "music" / f"music_{mood}_{duration}s.wav")

        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # MusicGen Beschreibungen pro Stimmung
        mood_prompts = {
            "happy": "upbeat cheerful happy melody",
            "sad": "sad melancholic piano slow emotional",
            "epic": "epic orchestral dramatic cinematic",
            "dark": "dark ambient mysterious suspenseful",
            "tense": "tense suspense thriller dark ambient",
            "romantic": "romantic gentle warm strings piano",
            "neutral": "ambient calm background peaceful",
            "action": "intense action fast paced drums",
        }

        prompt = mood_prompts.get(mood, "ambient background music")

        # Versuche MusicGen via audiocraft
        try:
            import torch
            from audiocraft.models import MusicGen
            from audiocraft.data.audio import audio_write

            model = MusicGen.get_pretrained("facebook/musicgen-small")
            model.set_generation_params(duration=duration)

            wav = model.generate([prompt], progress=False)
            for idx, one_wav in enumerate(wav):
                audio_write(
                    str(out_path.with_suffix("")),
                    one_wav.cpu(),
                    model.sample_rate,
                    strategy="loudness",
                    loudness_compressor=True
                )

            # MusicGen speichert als .wav
            wav_path = str(out_path.with_suffix(".wav"))
            if Path(wav_path).exists():
                return wav_path

        except ImportError:
            # MusicGen nicht installiert -> Fallback
            pass
        except Exception:
            # Andere Fehler (z.B. OOM) -> Fallback
            pass

        # Fallback: Einfaches generisches Ambient via FFmpeg
        try:
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi",
                "-i", f"anoisesrc=color=pink:duration={duration}:seed=42",
                "-af", "lowpass=f=400,volume=0.3",
                "-t", str(duration),
                "-acodec", "pcm_s16le",
                str(out_path)
            ]
            subprocess.run(cmd, capture_output=True, timeout=duration + 10)
        except subprocess.SubprocessError:
            return None

        return str(out_path) if out_path.exists() else None

    def add_sound_effect(self, sfx_type: str, duration: float = 2.0,
                         output_path: Optional[str] = None) -> Optional[str]:
        """
        Generiert einen Soundeffekt.

        Args:
            sfx_type: Typ (wind, rain, thunder, steps, water, fire, heartbeat, silence)
            duration: Dauer in Sekunden
            output_path: Optional spezifischer Pfad

        Returns:
            Pfad zur Soundeffekt-Datei oder None
        """
        if output_path is None:
            output_path = str(self.audio_dir / "sfx" / f"{sfx_type}_{int(duration)}s.wav")

        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        src = self.SFX_GENERATORS.get(sfx_type, "anullsrc")
        src_cmd = src.format(duration=duration)

        try:
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi",
                "-i", src_cmd,
                "-t", str(duration),
                "-acodec", "pcm_s16le",
                str(out_path)
            ]
            subprocess.run(cmd, capture_output=True, timeout=10)

            if out_path.exists():
                return str(out_path)
        except subprocess.SubprocessError:
            pass

        return None

    def merge_audio_tracks(self, speech_path: str, music_path: Optional[str] = None,
                           sfx_paths: Optional[list[str]] = None,
                           output_path: Optional[str] = None) -> Optional[str]:
        """
        Mischt Sprachaufnahme, Musik und Soundeffekte.

        Args:
            speech_path: Pfad zur Sprachaufnahme
            music_path: Optional Pfad zur Musik
            sfx_paths: Optional Liste von Soundeffekt-Pfaden
            output_path: Optional Ausgabepfad

        Returns:
            Pfad zur gemischten Audio-Datei oder None
        """
        if output_path is None:
            output_path = str(self.audio_dir / "merged_audio.wav")

        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Komplexeres Mixing via FFmpeg
        if music_path and Path(music_path).exists():
            # Speech + Music: Music als Hintergrund (~20% Lautstärke)
            cmd = [
                "ffmpeg", "-y",
                "-i", speech_path,
                "-i", music_path,
                "-filter_complex",
                "[1:a]volume=0.2[music];[0:a][music]amix=inputs=2:duration=first:dropout_transition=2",
                "-acodec", "pcm_s16le",
                str(out_path)
            ]
        else:
            # Nur Speech
            cmd = [
                "ffmpeg", "-y",
                "-i", speech_path,
                "-acodec", "pcm_s16le",
                str(out_path)
            ]

        try:
            subprocess.run(cmd, capture_output=True, timeout=30)
        except subprocess.SubprocessError:
            # Fallback: Einfach Speech kopieren
            try:
                cmd = [
                    "ffmpeg", "-y",
                    "-i", speech_path,
                    "-acodec", "copy",
                    str(out_path)
                ]
                subprocess.run(cmd, capture_output=True, timeout=10)
            except subprocess.SubprocessError:
                return speech_path

        return str(out_path) if out_path.exists() else speech_path
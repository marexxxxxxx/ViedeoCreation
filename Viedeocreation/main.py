#!/usr/bin/env python3
"""Viedeocreation - Automatische Videogeschichten-Generierung
CLI + API Server

Usage:
    python main.py api           # Startet den API-Server
    python main.py create "Idee" # Erstellt ein Projekt via CLI
    python main.py status <id>   # Status abfragen
    python main.py list          # Alle Projekte auflisten
"""

import sys
import json
import argparse
import uvicorn
from pathlib import Path

# Stelle sicher, dass wir im richtigen Verzeichnis sind
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

from modules.orchestrator import Orchestrator


def main():
    parser = argparse.ArgumentParser(
        description="Viedeocreation - Automatische Videogeschichten-Generierung",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Beispiele:
  python main.py api
  python main.py create "Ein mutiger Fuchs rettet seinen Freund" --style anime --scenes 5
  python main.py status abc12345
  python main.py list
  python main.py result abc12345
  python main.py options
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="Verfügbare Kommandos")

    # api
    parser_api = subparsers.add_parser("api", help="Startet den API-Server")
    parser_api.add_argument("--host", default="127.0.0.1", help="Host (default: 127.0.0.1)")
    parser_api.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser_api.add_argument("--reload", action="store_true", help="Auto-Reload bei Änderungen")

    # create
    parser_create = subparsers.add_parser("create", help="Erstellt ein neues Projekt")
    parser_create.add_argument("idea", type=str, help="Die Grundidee für die Geschichte")
    parser_create.add_argument("--style", default="cinematic",
                              choices=["cinematic", "anime", "realistic", "fantasy", "horror", "scifi"],
                              help="Visueller Stil")
    parser_create.add_argument("--scenes", type=int, default=5, help="Anzahl Szenen (1-20)")
    parser_create.add_argument("--duration", type=int, default=5, help="Dauer pro Szene (3-10s)")
    parser_create.add_argument("--no-tts", action="store_true", help="TTS deaktivieren")
    parser_create.add_argument("--no-music", action="store_true", help="Musik deaktivieren")
    parser_create.add_argument("--no-subtitles", action="store_true", help="Untertitel deaktivieren")
    parser_create.add_argument("--no-upscale", action="store_true", help="Upscaling deaktivieren")
    parser_create.add_argument("--video-model", default="hybrid",
                              choices=["animatediff", "cogvideox", "hybrid"],
                              help="Video-Modell")

    # status
    parser_status = subparsers.add_parser("status", help="Status eines Projekts abfragen")
    parser_status.add_argument("project_id", type=str, help="Projekt-ID")

    # list
    parser_list = subparsers.add_parser("list", help="Alle Projekte auflisten")

    # result
    parser_result = subparsers.add_parser("result", help="Finales Video ausgeben")
    parser_result.add_argument("project_id", type=str, help="Projekt-ID")

    # options
    parser_options = subparsers.add_parser("options", help="Verfügbare Optionen anzeigen")

    # logs
    parser_logs = subparsers.add_parser("logs", help="Logs eines Projekts anzeigen")
    parser_logs.add_argument("project_id", type=str, help="Projekt-ID")
    parser_logs.add_argument("--limit", type=int, default=20, help="Anzahl Logs")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return

    orchestrator = Orchestrator()

    if args.command == "api":
        print(f"🚀 Starte Viedeocreation API Server auf http://{args.host}:{args.port}")
        print(f"📚 API Docs: http://{args.host}:{args.port}/docs")
        uvicorn.run(
            "api.routes:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
            app_dir=str(BASE_DIR),
        )

    elif args.command == "create":
        options = {
            "tts_enabled": not args.no_tts,
            "music_enabled": not args.no_music,
            "subtitles_enabled": not args.no_subtitles,
            "upscale": not args.no_upscale,
            "upscale_factor": 2,
            "fps": 24,
            "video_model": args.video_model,
        }

        print(f"📝 Erstelle Projekt: {args.idea[:50]}...")
        print(f"   Style: {args.style}")
        print(f"   Szenen: {args.scenes}")
        print(f"   Dauer/Szene: {args.duration}s")
        print(f"   Video-Modell: {args.video_model}")
        print()

        project_id = orchestrator.create_and_generate(
            idea=args.idea,
            style=args.style,
            num_scenes=args.scenes,
            duration_per_scene=args.duration,
            options=options
        )

        print(f"✅ Projekt erstellt: {project_id}")
        print(f"   Status: {orchestrator.get_project_status(project_id)['status']}")
        print(f"   `python main.py status {project_id}` für Updates")

    elif args.command == "status":
        status = orchestrator.get_project_status(args.project_id)
        if not status:
            print(f"❌ Projekt {args.project_id} nicht gefunden")
            return

        print(f"📊 Projekt: {status['title']}")
        print(f"   ID: {status['id']}")
        print(f"   Status: {status['status']}")
        print(f"   Style: {status['style']}")
        print(f"   Szenen: {status['scenes']['done']}/{status['scenes']['total']} fertig")
        if status['scenes']['failed'] > 0:
            print(f"   ⚠️  Fehlgeschlagen: {status['scenes']['failed']}")
        print(f"   Script vorhanden: {'✅' if status['script_exists'] else '❌'}")

        output = orchestrator.get_output_path(args.project_id)
        if output:
            print(f"   📁 Output: {output}")

        if status['logs']:
            print(f"\n   Letzte Logs:")
            for log in status['logs'][:5]:
                print(f"     [{log['module']}] {log['message']}")

    elif args.command == "list":
        projects = orchestrator.db.get_all_projects()
        if not projects:
            print("📭 Keine Projekte vorhanden")
            return

        print(f"📋 Projekte ({len(projects)}):")
        for p in projects:
            status_icon = {
                "created": "🆕",
                "script_ready": "📝",
                "prompts_ready": "🎯",
                "generating": "⚙️",
                "clips_ready": "🎬",
                "assembling": "🔧",
                "done": "✅",
                "failed": "❌"
            }.get(p["status"], "❓")
            print(f"   {status_icon} {p['id']} - {p['title'][:40]} [{p['style']}] ({p['status']})")

    elif args.command == "result":
        output = orchestrator.get_output_path(args.project_id)
        if output:
            print(f"📁 Finales Video: {output}")
            print(f"   Größe: {Path(output).stat().st_size / 1024 / 1024:.1f} MB")
        else:
            print(f"❌ Kein fertiges Video für Projekt {args.project_id} gefunden")

    elif args.command == "options":
        options = orchestrator.get_available_options()
        print("🎨 Verfügbare Optionen:")
        print(f"   Styles: {', '.join(options['styles'])}")
        print(f"   Base Models: {', '.join(options['models']['base_models'])}")
        print(f"   Video Models: {', '.join(options['models']['video_models'])}")
        print(f"   Auflösungen:")
        for res in options['models']['resolutions']:
            print(f"     - {res['width']}x{res['height']}")
        print(f"   FPS: {options['models']['fps_options']}")
        print(f"   Dauer: {options['models']['duration_options']}s")
        print(f"\n   Standard:")
        print(f"     Style: {options['defaults']['style']}")
        print(f"     Szenen: {options['defaults']['num_scenes']}")
        print(f"     Dauer: {options['defaults']['duration_per_scene']}s")
        print(f"     FPS: {options['defaults']['fps']}")
        print(f"     Auflösung: {options['defaults']['resolution']}")

    elif args.command == "logs":
        logs = orchestrator.db.get_logs(args.project_id, limit=args.limit)
        if not logs:
            print(f"📭 Keine Logs für Projekt {args.project_id}")
            return

        print(f"📜 Logs für {args.project_id} ({len(logs)} Einträge):")
        for log in logs:
            level_icon = {
                "info": "ℹ️",
                "warning": "⚠️",
                "error": "❌"
            }.get(log["level"], "ℹ️")
            print(f"   {level_icon} [{log['module']}] {log['message']}")


if __name__ == "__main__":
    main()
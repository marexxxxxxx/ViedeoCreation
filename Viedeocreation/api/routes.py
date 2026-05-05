"""Viedeocreation - FastAPI Routen
REST API für Projektverwaltung und Videogenerierung."""

import json
import threading
from fastapi import FastAPI, APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Optional

from modules.orchestrator import Orchestrator

# FastAPI App erstellen
app = FastAPI(
    title="Viedeocreation API",
    description="Automatische Videogeschichten-Generierung",
    version="1.0.0"
)

router = APIRouter(prefix="/api")
orchestrator = Orchestrator()


# --- Pydantic Models ---

class ProjectCreate(BaseModel):
    idea: str = Field(..., min_length=3, max_length=2000,
                      description="Die Grundidee für die Geschichte")
    style: str = Field("cinematic",
                       description="Visueller Stil: cinematic, anime, realistic, fantasy, horror, scifi")
    num_scenes: int = Field(5, ge=1, le=20,
                            description="Anzahl der Szenen (1-20)")
    duration_per_scene: int = Field(5, ge=3, le=10,
                                    description="Dauer pro Szene in Sekunden (3-10)")
    tts_enabled: bool = Field(True, description="Sprachausgabe aktivieren")
    music_enabled: bool = Field(True, description="Hintergrundmusik aktivieren")
    subtitles_enabled: bool = Field(True, description="Untertitel aktivieren")
    upscale: bool = Field(True, description="Video hochskalieren")
    upscale_factor: int = Field(2, ge=1, le=4, description="Skalierungsfaktor (1-4)")
    fps: int = Field(24, ge=8, le=30, description="Bilder pro Sekunde (8-30)")
    video_model: str = Field("hybrid",
                             description="Video-Modell: animatediff, cogvideox, hybrid")


class ProjectResponse(BaseModel):
    id: str
    title: str
    status: str
    style: str
    created_at: str
    message: str = ""


class StatusResponse(BaseModel):
    id: str
    title: str
    style: str
    status: str
    created_at: str
    scenes: dict
    logs: list
    script_exists: bool
    output_path: Optional[str] = None


class AvailableOptions(BaseModel):
    styles: list[str]
    models: dict
    defaults: dict


# --- Routen ---

@router.get("/")
async def root():
    """API-Info."""
    return {
        "name": "Viedeocreation API",
        "version": "1.0.0",
        "description": "Automatische Videogeschichten-Generierung",
        "endpoints": {
            "POST /api/projects": "Neues Projekt erstellen",
            "GET  /api/projects": "Alle Projekte auflisten",
            "GET  /api/projects/{id}": "Projektstatus abfragen",
            "POST /api/projects/{id}/generate": "Generierung starten",
            "GET  /api/projects/{id}/result": "Fertiges Video herunterladen",
            "GET  /api/options": "Verfügbare Optionen abfragen",
            "GET  /api/characters": "Charaktere auflisten",
            "GET  /api/styles": "Styles auflisten",
        }
    }


@router.post("/projects", response_model=ProjectResponse)
async def create_project(data: ProjectCreate):
    """Erstellt ein neues Projekt und startet die Generierung."""
    try:
        options = {
            "tts_enabled": data.tts_enabled,
            "music_enabled": data.music_enabled,
            "subtitles_enabled": data.subtitles_enabled,
            "upscale": data.upscale,
            "upscale_factor": data.upscale_factor,
            "fps": data.fps,
            "video_model": data.video_model,
        }

        project_id = orchestrator.create_and_generate(
            idea=data.idea,
            style=data.style,
            num_scenes=data.num_scenes,
            duration_per_scene=data.duration_per_scene,
            options=options
        )

        project = orchestrator.db.get_project(project_id)
        return ProjectResponse(
            id=project_id,
            title=project["title"],
            status=project["status"],
            style=project["style"],
            created_at=project["created_at"],
            message="Projekt wurde erstellt. Die Generierung läuft im Hintergrund."
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects")
async def list_projects():
    """Listet alle Projekte auf."""
    projects = orchestrator.db.get_all_projects()
    return {"projects": projects, "count": len(projects)}


@router.get("/projects/{project_id}", response_model=StatusResponse)
async def get_project_status(project_id: str):
    """Gibt detaillierten Status eines Projekts zurück."""
    status = orchestrator.get_project_status(project_id)
    if not status:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden")

    status["output_path"] = orchestrator.get_output_path(project_id)
    return status


@router.post("/projects/{project_id}/generate")
async def start_generation(project_id: str):
    """Startet die Generierung für ein bestehendes Projekt."""
    project = orchestrator.db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden")

    if project["status"] not in ("created", "failed"):
        return {
            "status": project["status"],
            "message": "Projekt läuft bereits oder ist bereits abgeschlossen"
        }

    # Projekt zurücksetzen und neustarten
    orchestrator.db.update_project_status(project_id, "created")

    config = json.loads(project.get("config_json", "{}"))
    idea = project.get("idea", "")
    style = project.get("style", "cinematic")

    # Im Hintergrund starten
    thread = threading.Thread(
        target=orchestrator._run_pipeline,
        args=(project_id, idea, style,
              config.get("num_scenes", 5),
              config.get("duration_per_scene", 5),
              config),
        daemon=True
    )
    thread.start()

    return {
        "status": "started",
        "message": "Generierung wurde (neu) gestartet"
    }


@router.get("/projects/{project_id}/result")
async def get_result(project_id: str):
    """Liefert das fertige Video zum Download."""
    project = orchestrator.db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden")

    if project["status"] != "done":
        raise HTTPException(status_code=400, detail="Projekt ist noch nicht fertig")

    output_path = orchestrator.get_output_path(project_id)
    if not output_path:
        raise HTTPException(status_code=404, detail="Video-Datei nicht gefunden")

    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"viedeocreation_{project_id}.mp4"
    )


@router.get("/options", response_model=AvailableOptions)
async def get_options():
    """Gibt alle verfügbaren Optionen zurück."""
    return orchestrator.get_available_options()


@router.get("/characters")
async def list_characters():
    """Listet alle gespeicherten Charaktere."""
    characters = orchestrator.db.get_characters()
    return {"characters": characters, "count": len(characters)}


@router.get("/styles")
async def list_styles():
    """Listet alle verfügbaren Styles auf."""
    styles = orchestrator.db.get_styles()
    return {"styles": styles, "count": len(styles)}


# Router in App mounten
app.include_router(router)


# Direkter Einstieg für uvicorn
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
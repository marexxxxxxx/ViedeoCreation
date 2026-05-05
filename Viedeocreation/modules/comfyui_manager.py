"""Viedeocreation - Modul C: ComfyUI Workflow Manager
Steuert ComfyUI via REST API für T2V, I2V und Full-Pipeline-Workflows."""

import json
import time
import requests
import uuid
from pathlib import Path
from typing import Optional


class ComfyUIManager:
    """Kommuniziert mit ComfyUI REST API (Port 8188)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8188,
                 timeout: int = 600, workflows_dir: str = "workflows"):
        self.base_url = f"http://{host}:{port}"
        self.timeout = timeout
        self.workflows_dir = Path(workflows_dir)
        self.client_id = str(uuid.uuid4())[:8]

    def _check_connection(self) -> bool:
        """Prüft ob ComfyUI erreichbar ist."""
        try:
            r = requests.get(f"{self.base_url}/queue", timeout=5)
            return r.status_code == 200
        except requests.RequestException:
            return False

    def _load_workflow(self, workflow_type: str) -> Optional[dict]:
        """Lädt einen Workflow aus der JSON-Datei."""
        workflow_map = {
            "t2v": "t2v_base.json",
            "i2v": "i2v_base.json",
            "full": "full_pipeline.json"
        }
        filename = workflow_map.get(workflow_type, "t2v_base.json")
        path = self.workflows_dir / filename

        if not path.exists():
            return None

        with open(path, "r") as f:
            return json.load(f)

    def _inject_prompts(self, workflow: dict, prompt_data: dict) -> dict:
        """
        Injiziert Prompts und Parameter in den Workflow-Graphen.
        Die genauen Node-IDs hängen vom Workflow-JSON ab.
        """
        workflow_copy = json.loads(json.dumps(workflow))

        for node_id, node in workflow_copy.items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs", {})

            # CLIP Text Encode (Positive)
            if "positive" in str(node.get("_meta", {}).get("title", "")).lower() or \
               (inputs.get("text", "") == "PROMPT_POSITIVE"):
                inputs["text"] = prompt_data.get("prompt_positive", "")

            # CLIP Text Encode (Negative)
            if "negative" in str(node.get("_meta", {}).get("title", "")).lower() or \
               (inputs.get("text", "") == "PROMPT_NEGATIVE"):
                inputs["text"] = prompt_data.get("prompt_negative", "")

            # KSampler Seed
            if "seed" in inputs and isinstance(inputs.get("seed"), int):
                inputs["seed"] = prompt_data.get("seed", 42)

            # AnimateDiff Motion Settings
            motion_config = prompt_data.get("motion_config", {})
            if "motion_scale" in inputs:
                inputs["motion_scale"] = motion_config.get("motion_scale", 1.0)

            # Duration -> Frame count (8fps als Basis)
            duration = prompt_data.get("duration_seconds", 5)
            fps = 8  # AnimateDiff Basis-FPS
            target_frames = duration * fps
            if "frame_count" in inputs or "max_frames" in inputs:
                inputs["frames"] = min(int(target_frames), 32)

            # Character Ref (IP-Adapter)
            if "image" in inputs and "reference" in str(inputs.get("image", "")).lower():
                char_ref = prompt_data.get("character_ref", "")
                if char_ref:
                    inputs["image"] = char_ref

        return workflow_copy

    def queue_prompt(self, workflow: dict) -> Optional[str]:
        """Sendet einen Workflow an die ComfyUI Queue."""
        payload = {
            "prompt": workflow,
            "client_id": self.client_id
        }

        try:
            r = requests.post(
                f"{self.base_url}/prompt",
                json=payload,
                timeout=30
            )
            if r.status_code == 200:
                data = r.json()
                return data.get("prompt_id")
        except requests.RequestException as e:
            pass

        return None

    def get_progress(self, prompt_id: str) -> Optional[dict]:
        """Prüft den Status eines Prompts."""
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
                        "outputs": outputs,
                        "queue_remaining": status.get("queue_remaining", 0)
                    }

            # Noch in Queue
            r2 = requests.get(f"{self.base_url}/queue", timeout=5)
            if r2.status_code == 200:
                queue_data = r2.json()
                for item in queue_data.get("queue_running", []):
                    if item[1]["prompt_id"] == prompt_id:
                        return {
                            "completed": False,
                            "error": False,
                            "progress": item[2].get("progress", 0),
                            "queue_remaining": len(queue_data.get("queue_pending", []))
                        }
                for item in queue_data.get("queue_pending", []):
                    if item[1]["prompt_id"] == prompt_id:
                        return {
                            "completed": False,
                            "error": False,
                            "progress": 0,
                            "queue_remaining": len(queue_data.get("queue_pending", []))
                        }

        except requests.RequestException:
            pass

        return {
            "completed": False,
            "error": True,
            "error_message": "Connection failed"
        }

    def wait_for_completion(self, prompt_id: str, timeout: Optional[int] = None) -> dict:
        """Wartet, bis ein Prompt fertig ist, und gibt das Result zurück."""
        timeout = timeout or self.timeout
        start = time.time()

        while time.time() - start < timeout:
            result = self.get_progress(prompt_id)
            if result is None:
                time.sleep(1)
                continue

            if result.get("completed"):
                return result

            if result.get("error"):
                return result

            time.sleep(2)

        return {
            "completed": False,
            "error": True,
            "error_message": f"Timeout after {timeout}s"
        }

    def download_output(self, filename: str, output_dir: str) -> Optional[str]:
        """
        Lädt ein generiertes Video aus dem ComfyUI Output herunter.
        ComfyUI speichert unter ComfyUI/output/
        """
        try:
            # ComfyUI speichert standardmäßig in ComfyUI/output/
            r = requests.get(
                f"{self.base_url}/view",
                params={"filename": filename, "type": "output"},
                timeout=30
            )
            if r.status_code == 200:
                out_path = Path(output_dir) / filename
                out_path.parent.mkdir(parents=True, exist_ok=True)
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return str(out_path)
        except requests.RequestException:
            pass
        return None

    def generate_scene(self, prompt_data: dict, workflow_type: str = "t2v") -> Optional[dict]:
        """
        Generiert ein Video für eine Szene via ComfyUI.

        Args:
            prompt_data: Dict mit prompt_positive, prompt_negative, seed, etc.
            workflow_type: t2v, i2v, oder full

        Returns:
            Optional[dict] mit Ergebnis oder None bei Fehler
        """
        if not self._check_connection():
            return {"error": "ComfyUI ist nicht erreichbar. Stelle sicher dass ComfyUI auf Port 8188 läuft."}

        workflow = self._load_workflow(workflow_type)
        if workflow is None:
            return {"error": f"Workflow '{workflow_type}' nicht gefunden in workflows/"}

        workflow = self._inject_prompts(workflow, prompt_data)

        prompt_id = self.queue_prompt(workflow)
        if prompt_id is None:
            return {"error": "Konnte Prompt nicht in Queue stellen"}

        result = self.wait_for_completion(prompt_id)

        if result.get("error"):
            return {
                "error": result.get("error_message", "Unbekannter Fehler bei Generierung")
            }

        # Output-Dateien sammeln
        output_files = []
        for node_id, node_out in result.get("outputs", {}).items():
            for key, value in node_out.items():
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and "filename" in item:
                            output_files.append(item)
                elif isinstance(value, dict) and "filename" in value:
                    output_files.append(value)

        return {
            "success": True,
            "prompt_id": prompt_id,
            "output_files": output_files,
            "generation_time": f"{result.get('generation_time', 'Unknown')}s"
        }
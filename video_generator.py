
import os
import uuid
import base64
import logging
from pathlib import Path

import requests

MODEL = "gemini-omni-1.2-flash"
API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
ROOT = Path(__file__).parent
VIDEO_DIR = ROOT / "static" / "videos"
IMAGE_PATH = ROOT / "static" / "images" / "astro-tete-clair-transparent.png"

def generer_video(prompt, duree=5, format_video="paysage",
                  mode="normal", intensite=60, vitesse=50,
                  rotation=35, tremblement=10):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return {"error": "Clé GEMINI_API_KEY absente. Configure-la dans Render."}

    if not IMAGE_PATH.exists():
        return {"error": "Image ASTRO introuvable sur le serveur."}

    try:
        duree = int(duree)
        intensite = max(0, min(100, int(intensite)))
        vitesse = max(0, min(100, int(vitesse)))
        rotation = max(0, min(100, int(rotation)))
        tremblement = max(0, min(100, int(tremblement)))
    except (TypeError, ValueError):
        return {"error": "Réglages vidéo invalides."}

    if duree not in (3, 5, 8, 10, 15):
        return {"error": "Choisis une durée de 3, 5, 8, 10 ou 15 secondes."}
    if format_video not in ("paysage", "portrait"):
        return {"error": "Format vidéo invalide."}

    ratio = "16:9" if format_video == "paysage" else "9:16"
    prompt = str(prompt).strip()[:1000]
    if not prompt:
        return {"error": "Décris la vidéo à créer."}

    if mode == "headbop":
        instructions = (
            "Animate the provided ASTRO character image as a clean character "
            "head-bobbing animation. Preserve the exact identity, face, colors, "
            "silhouette and transparent/clean visual style. Keep the character "
            "centered and visible. No redesign, no extra characters, no text. "
            f"Head movement intensity {intensite}/100, movement speed {vitesse}/100, "
            f"head rotation amplitude {rotation}/100, shake intensity {tremblement}/100. "
            "Create rhythmic, smooth, expressive head bobs with natural easing. "
            "Do not distort the face."
        )
    else:
        instructions = (
            "Use the provided image as the visual reference. Preserve the subject's "
            "identity and appearance. Create a coherent cinematic video. "
        )

    full_prompt = instructions + "\nScene description: " + prompt

    try:
        image_data = base64.b64encode(IMAGE_PATH.read_bytes()).decode("ascii")
        payload = {
            "model": MODEL,
            "background": False,
            "store": False,
            "stream": False,
            "input": [
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": image_data
                },
                {
                    "type": "text",
                    "text": full_prompt
                }
            ],
            "response_format": {
                "type": "video",
                "delivery": "inline",
                "aspect_ratio": ratio,
                "resolution": "360p",
                "duration": f"{duree}s"
            },
            "generation_config": {
                "video_config": {
                    "task": "image_to_video"
                }
            }
        }

        headers = {
            "x-goog-api-key": key,
            "Content-Type": "application/json"
        }

        response = requests.post(
            API_URL, headers=headers, json=payload, timeout=(30, 900)
        )

        if not response.ok:
            logging.error("Gemini API %s: %s", response.status_code, response.text[:1500])
            if response.status_code in (401, 403):
                return {"error": "Accès Gemini refusé. Vérifie la clé API et l'accès Paid Tier 1."}
            if response.status_code == 429:
                return {"error": "Quota Gemini atteint. Réessaie plus tard."}
            return {"error": f"Gemini a refusé la génération (HTTP {response.status_code}). Vérifie ton accès au modèle."}

        result = response.json()
        video_bytes = None

        def chercher_video(obj):
            nonlocal video_bytes
            if isinstance(obj, dict):
                if obj.get("type") == "video":
                    data = obj.get("data")
                    if isinstance(data, str) and data:
                        video_bytes = base64.b64decode(data)
                        return
                for value in obj.values():
                    chercher_video(value)
            elif isinstance(obj, list):
                for value in obj:
                    chercher_video(value)

        chercher_video(result)

        if not video_bytes:
            logging.error("Réponse Gemini sans vidéo exploitable : %s", str(result)[:2500])
            return {"error": "Gemini n'a pas renvoyé de fichier vidéo exploitable."}

        if len(video_bytes) > 100 * 1024 * 1024:
            return {"error": "La vidéo dépasse la limite de 100 Mo."}

        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        name = f"astro_{uuid.uuid4().hex}.mp4"
        destination = VIDEO_DIR / name
        destination.write_bytes(video_bytes)

        return {
            "video": f"/static/videos/{name}",
            "message": "Vidéo créée avec Gemini Omni 1.2 Flash."
        }

    except requests.Timeout:
        return {"error": "Gemini met trop de temps à répondre. Réessaie."}
    except requests.RequestException:
        logging.exception("Erreur de communication Gemini")
        return {"error": "Impossible de joindre Gemini."}
    except Exception:
        logging.exception("Erreur génération Gemini")
        return {"error": "Erreur pendant la génération vidéo Gemini."}

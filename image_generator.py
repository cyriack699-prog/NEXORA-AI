import os
import logging
import uuid
import base64
import requests
from pathlib import Path
from urllib.parse import quote
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).parent / ".env")

MODEL_POLLI = "tongyi-mai/z-image-turbo"
MODEL_CLOUDFLARE = "@cf/black-forest-labs/flux-2-dev"


MAX_IMAGE_BYTES = 10 * 1024 * 1024


def sauvegarder_image(contenu):
    if not isinstance(contenu, bytes) or not contenu:
        return None

    if len(contenu) > MAX_IMAGE_BYTES:
        raise ValueError("IMAGE_TOO_LARGE")

    if contenu.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = "png"
    elif contenu.startswith(b"\xff\xd8\xff"):
        extension = "jpg"
    else:
        return None

    dossier = Path(__file__).parent / "static" / "images"
    dossier.mkdir(parents=True, exist_ok=True)

    nom = str(uuid.uuid4()) + "." + extension
    destination = dossier / nom
    destination.write_bytes(contenu)

    return "/static/images/" + nom


def generer_pollinations(prompt):
    cle = os.getenv("POLLINATIONS_API_KEY")
    if not cle:
        raise Exception("Clé Pollinations absente.")

    url = "https://gen.pollinations.ai/image/" + quote(prompt[:3000], safe="")

    contenu = bytearray()

    with requests.get(
        url,
        headers={"Authorization": f"Bearer {cle}"},
        params={
            "model": MODEL_POLLI,
            "width": 1024,
            "height": 1024
        },
        timeout=(20, 300),
        stream=True
    ) as r:
        if not r.ok:
            raise requests.HTTPError(
                f"Pollinations HTTP {r.status_code}"
            )

        longueur = r.headers.get("Content-Length")

        if longueur is not None:
            try:
                longueur = int(longueur)
            except (TypeError, ValueError):
                raise ValueError("Taille Pollinations invalide.")

            if longueur < 0 or longueur > MAX_IMAGE_BYTES:
                raise ValueError("IMAGE_TOO_LARGE")

        for bloc in r.iter_content(chunk_size=64 * 1024):
            if not bloc:
                continue

            contenu.extend(bloc)

            if len(contenu) > MAX_IMAGE_BYTES:
                raise ValueError("IMAGE_TOO_LARGE")

    resultat = sauvegarder_image(bytes(contenu))

    if not resultat:
        raise Exception("Image Pollinations invalide.")

    return resultat


def generer_cloudflare(prompt):
    account = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")

    if not account or not token:
        raise Exception("Configuration Cloudflare manquante.")

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account}"
        f"/ai/run/{MODEL_CLOUDFLARE}"
    )

    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "prompt": (None, prompt[:3000]),
            "steps": (None, "25"),
            "width": (None, "1024"),
            "height": (None, "1024"),
            "guidance": (None, "4")
        },
        timeout=300
    )

    if not r.ok:
        raise Exception(f"Cloudflare HTTP {r.status_code}: {r.text[:300]}")

    image_base64 = r.json().get("result", {}).get("image")
    if not image_base64:
        raise Exception("Aucune image reçue de Cloudflare.")

    try:
        if not isinstance(image_base64, str):
            raise ValueError("Format Base64 invalide.")

        taille_max_base64 = ((MAX_IMAGE_BYTES + 2) // 3) * 4

        if len(image_base64) > taille_max_base64:
            raise ValueError("IMAGE_TOO_LARGE")

        contenu = base64.b64decode(image_base64, validate=True)

    except ValueError as erreur:
        if str(erreur) == "IMAGE_TOO_LARGE":
            raise
        raise ValueError("Cloudflare a renvoyé une image Base64 invalide.")
    except TypeError:
        raise ValueError("Cloudflare a renvoyé une image Base64 invalide.")
    resultat = sauvegarder_image(contenu)

    if not resultat:
        raise Exception("Format Cloudflare non reconnu.")

    return resultat


def ameliorer_prompt(prompt):
    cle = os.getenv("GROQ_API_KEY")
    if not cle:
        return prompt

    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {cle}",
                "Content-Type": "application/json"
            },
            json={
                "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Tu es un directeur artistique professionnel. "
                            "Transforme la demande en un prompt visuel précis, "
                            "détaillé et professionnel pour un générateur d'images. "
                            "Respecte strictement le sujet, les couleurs, le style "
                            "et les détails demandés. Conserve exactement les noms, "
                            "numéros, slogans et textes entre guillemets. "
                            "N'invente aucune information. "
                            "Décris la composition, la lumière, le cadrage et "
                            "l'ambiance lorsque c'est utile. "
                            "Réponds uniquement avec le prompt final, sans explication."
                        )
                    },
                    {
                        "role": "user",
                        "content": prompt[:3000]
                    }
                ],
                "max_completion_tokens": 800,
                "reasoning_effort": "low",
                "include_reasoning": False
            },
            timeout=45
        )

        if not r.ok:
            return prompt

        choix = r.json().get("choices", [])
        resultat = (
            choix[0].get("message", {}).get("content")
            if choix else None
        )

        if isinstance(resultat, str) and resultat.strip():
            return resultat.strip()[:5000]

    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
        pass

    return prompt


def generer_ai_horde(prompt):
    import time

    base = "https://aihorde.net/api/v2"
    headers = {
        "apikey": "0000000000",
        "Client-Agent": "ASTRO-AI:1.0:https://github.com/cyriack699-prog/NEXORA-AI",
        "Content-Type": "application/json"
    }

    payload = {
        "prompt": prompt[:3000],
        "models": ["AlbedoBase XL (SDXL)", "Z-Image-Turbo"],
        "params": {
            "width": 512,
            "height": 512,
            "steps": 20,
            "n": 1
        },
        "nsfw": False,
        "censor_nsfw": True,
        "r2": True
    }

    r = requests.post(
        base + "/generate/async",
        headers=headers,
        json=payload,
        timeout=40
    )
    r.raise_for_status()

    request_id = r.json().get("id")
    if not request_id:
        raise Exception("AI Horde : identifiant absent.")

    limite = time.monotonic() + 540

    while time.monotonic() < limite:
        time.sleep(15)

        statut = requests.get(
            f"{base}/generate/check/{request_id}",
            headers=headers,
            timeout=30
        )

        if statut.status_code == 404:
            raise Exception(
                "AI Horde : demande introuvable. "
                + statut.text[:300]
            )

        statut.raise_for_status()
        donnees = statut.json()

        if donnees.get("faulted"):
            raise Exception(
                "AI Horde : " + str(donnees)[:500]
            )

        if donnees.get("done"):
            resultat = requests.get(
                f"{base}/generate/status/{request_id}",
                headers=headers,
                timeout=30
            )
            resultat.raise_for_status()

            generations = resultat.json().get("generations", [])

            if not generations or not generations[0].get("img"):
                raise Exception("AI Horde : aucune image reçue.")

            image = requests.get(
                generations[0]["img"],
                timeout=60
            )
            image.raise_for_status()

            chemin = sauvegarder_image(image.content)
            if chemin:
                return chemin

            raise Exception("AI Horde : image invalide.")

    raise TimeoutError("AI Horde : attente maximale dépassée.")


def generer_gemini(prompt):
    cle = os.getenv("GEMINI_API_KEY")
    if not cle:
        raise Exception("GEMINI_API_KEY absente.")

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"

    r = requests.post(
        url,
        headers={
            "x-goog-api-key": cle,
            "Content-Type": "application/json"
        },
        json={
            "model": "gemini-3.1-flash-image",
            "input": [
                {
                    "type": "text",
                    "text": prompt[:4000]
                }
            ],
            "response_format": {
                "type": "image",
                "mime_type": "image/png",
                "aspect_ratio": "1:1",
                "image_size": "1K"
            }
        },
        timeout=(20, 300)
    )

    if not r.ok:
        raise Exception(
            f"Gemini HTTP {r.status_code}: {r.text[:500]}"
        )

    donnees = r.json()
    image = donnees.get("output_image")

    if isinstance(image, dict) and image.get("data"):
        contenu = base64.b64decode(image["data"], validate=True)
        resultat = sauvegarder_image(contenu)
        if resultat:
            return resultat

    for etape in donnees.get("steps", []):
        if etape.get("type") == "model_output":
            for bloc in etape.get("content", []):
                if bloc.get("type") == "image" and bloc.get("data"):
                    contenu = base64.b64decode(
                        bloc["data"], validate=True
                    )
                    resultat = sauvegarder_image(contenu)
                    if resultat:
                        return resultat

    raise Exception("Gemini n'a retourné aucune image exploitable.")


def generer_image(prompt):
    if not isinstance(prompt, str) or not prompt.strip():
        return "Erreur image : décris l'image souhaitée."

    prompt = ameliorer_prompt(prompt.strip())

    try:
        return generer_ai_horde(prompt)
    except Exception as erreur_horde:
        logging.warning(
            "AI Horde image indisponible : %s",
            str(erreur_horde)[:500]
        )

    try:
        return generer_gemini(prompt)
    except Exception as erreur_gemini:
        logging.warning(
            "Gemini image indisponible : %s",
            str(erreur_gemini)[:500]
        )

    try:
        return generer_cloudflare(prompt)
    except Exception as erreur_cloud:
        logging.warning(
            "Cloudflare image indisponible : %s",
            str(erreur_cloud)[:500]
        )

    try:
        return generer_pollinations(prompt)
    except Exception as erreur_polli:
        logging.error(
            "Pollinations image indisponible : %s",
            str(erreur_polli)[:500]
        )
        return (
            "Impossible de générer l'image pour le moment. "
            "Vérifie la disponibilité du moteur Gemini sur Render."
        )

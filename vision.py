import os
import base64
import logging
import requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

MODEL = "gemini-3.5-flash-lite"
MAX_IMAGE_BYTES = 8 * 1024 * 1024


def analyser_photo(image, question=None):
    if not isinstance(image, bytes) or not image:
        return "Aucune image valide reçue."

    if len(image) > MAX_IMAGE_BYTES:
        return "Image trop volumineuse : limite de 8 Mo."

    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif image.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif image.startswith(b"RIFF") and image[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        return "Format d'image non reconnu. Utilise PNG, JPEG ou WEBP."

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return "Configuration Gemini manquante : clé API non configurée."

    demande = question.strip() if isinstance(question, str) else ""
    if not demande:
        demande = "Décris cette image et explique ses éléments importants."

    prompt = (
        "Tu es le système de vision de NEXORA AI. "
        "Analyse l'image avec précision et réponds en français naturel, clair et professionnel.\n\n"
        "RÈGLES :\n"
        "- Commence par l'information essentielle.\n"
        "- Décris uniquement les éléments réellement visibles.\n"
        "- Signale clairement les détails incertains.\n"
        "- Recopie fidèlement les textes lisibles dans l'image.\n"
        "- Ne présente jamais une supposition comme un fait.\n"
        "- Réponds précisément à la demande, sans répétitions inutiles.\n\n"
        "DEMANDE DE L'UTILISATEUR :\n"
        + demande[:3000]
    )

    try:
        image_base64 = base64.b64encode(image).decode("ascii")

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{MODEL}:generateContent"
        )

        reponse = requests.post(
            url,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json"
            },
            json={
                "contents": [{
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": mime,
                                "data": image_base64
                            }
                        },
                        {"text": prompt}
                    ]
                }],
                "generationConfig": {
                    "maxOutputTokens": 1500,
                    "temperature": 0.4
                }
            },
            timeout=(15, 120)
        )

        if not reponse.ok:
            try:
                donnees_erreur = reponse.json()
                detail = donnees_erreur.get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                detail = ""

            logging.warning("Gemini Vision HTTP %s", reponse.status_code)

            return (
                f"Gemini HTTP {reponse.status_code} : "
                f"{str(detail)[:250] or 'Erreur API'}"
            )

        donnees = reponse.json()
        candidats = donnees.get("candidates", [])

        if not isinstance(candidats, list) or not candidats:
            return "Gemini n'a fourni aucune réponse."

        contenu = candidats[0].get("content", {})
        parties = contenu.get("parts", [])

        texte = "\n".join(
            partie["text"]
            for partie in parties
            if isinstance(partie, dict)
            and isinstance(partie.get("text"), str)
            and partie["text"].strip()
        )

        return texte or "Aucune réponse textuelle reçue de Gemini."

    except requests.exceptions.Timeout:
        return "Délai dépassé : Gemini met trop de temps à répondre."
    except requests.exceptions.ConnectionError:
        return "Connexion impossible à Gemini."
    except requests.exceptions.RequestException:
        logging.exception("Erreur de communication avec Gemini Vision")
        return "Erreur de communication avec le moteur de vision."
    except (ValueError, TypeError, AttributeError, KeyError):
        logging.exception("Réponse Gemini Vision invalide")
        return "Gemini a renvoyé une réponse invalide."
    except Exception:
        logging.exception("Erreur inattendue dans le moteur de vision")
        return "Une erreur inattendue est survenue pendant l'analyse."

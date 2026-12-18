import os
import logging
import json
import requests

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
CLOUDFLARE_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
POLLINATIONS_URL = "https://gen.pollinations.ai/v1/chat/completions"
ASTRO_DEFAULT_URL = "https://nexa-ia-astro-neural-core.hf.space"


def _extraire_openai(data):
    try:
        contenu = data["choices"][0]["message"]["content"]
        if isinstance(contenu, str) and contenu.strip():
            return contenu.strip()
    except (KeyError, IndexError, TypeError):
        pass

    raise RuntimeError("Réponse du fournisseur invalide.")


def _appeler_groq(messages, max_tokens, temperature, timeout=90):
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("Clé Groq non configurée.")

    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

    response = requests.post(
        GROQ_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "max_completion_tokens": max_tokens,
            "reasoning_effort": "low",
            "include_reasoning": False,
        },
        timeout=timeout,
    )

    response.raise_for_status()
    return _extraire_openai(response.json())


class CloudflareSafetyError(RuntimeError):
    """Blocage par le filtre de sécurité Cloudflare."""


def _appeler_cloudflare(messages, max_tokens, temperature, timeout=90):
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    api_token = os.getenv("CLOUDFLARE_API_TOKEN")

    if not account_id or not api_token:
        raise RuntimeError("Cloudflare non configuré.")

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{CLOUDFLARE_MODEL}"
    )

    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        },
        json={
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        timeout=timeout,
    )

    try:
        data = response.json()
    except ValueError:
        data = {}

    if data.get("success") is False:
        codes = [
            str(item.get("code", ""))
            for item in data.get("errors", [])
            if isinstance(item, dict)
        ]

        if "8007" in codes:
            raise CloudflareSafetyError(
                "Cloudflare a bloqué ce message avec son filtre de sécurité."
            )

    response.raise_for_status()

    if data.get("success") is False:
        raise RuntimeError("Cloudflare a refusé la requête.")

    contenu = data.get("result", {}).get("response")

    if not isinstance(contenu, str) or not contenu.strip():
        raise RuntimeError("Réponse Cloudflare invalide.")

    return contenu.strip()


def _appeler_astro_core(messages, max_tokens, temperature, timeout=120):
    token = os.getenv("HF_TOKEN")

    if not token:
        raise RuntimeError("HF_TOKEN non configuré.")

    base_url = os.getenv(
        "ASTRO_NEURAL_CORE_URL",
        ASTRO_DEFAULT_URL
    ).rstrip("/")

    if "huggingface.co/spaces/" in base_url:
        chemin = urlparse(base_url).path.strip("/")
        parties = chemin.split("/")

        if len(parties) >= 3 and parties[0] == "spaces":
            base_url = (
                f"https://{parties[1].lower()}-"
                f"{parties[2].lower()}.hf.space"
            )

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    contexte = []

    for item in messages[-8:]:
        if not isinstance(item, dict):
            continue

        role = item.get("role", "user")
        contenu = item.get("content", "")

        if isinstance(contenu, str) and contenu.strip():
            contexte.append(f"{role.upper()} : {contenu}")

    message = "\n\n".join(contexte)

    if not message:
        raise RuntimeError("Message ASTRO vide.")

    response = requests.post(
        f"{base_url}/gradio_api/call/v2/astro_reponse",
        headers=headers,
        json={"message": message},
        timeout=(15, timeout),
    )

    response.raise_for_status()

    event_id = response.json().get("event_id")

    if not event_id:
        raise RuntimeError("Identifiant API ASTRO absent.")

    with requests.get(
        f"{base_url}/gradio_api/call/astro_reponse/{event_id}",
        headers=headers,
        stream=True,
        timeout=(15, timeout),
    ) as resultat:

        resultat.raise_for_status()
        evenement = None

        for ligne in resultat.iter_lines(decode_unicode=True):
            if not ligne:
                continue

            if ligne.startswith("event:"):
                evenement = ligne[6:].strip()

            elif ligne.startswith("data:"):
                donnees = ligne[5:].strip()

                if evenement == "error":
                    raise RuntimeError(
                        f"Erreur ASTRO : {donnees}"
                    )

                if evenement == "complete":
                    sortie = json.loads(donnees)

                    if (
                        isinstance(sortie, list)
                        and sortie
                        and isinstance(sortie[0], str)
                        and sortie[0].strip()
                    ):
                        return sortie[0].strip()

                    raise RuntimeError("Réponse ASTRO invalide.")

    raise RuntimeError("ASTRO NEURAL CORE n'a pas terminé.")


def _appeler_pollinations(messages, max_tokens, temperature, timeout=90):
    api_key = os.getenv("POLLINATIONS_API_KEY")

    if (
        not api_key
        or os.getenv("NEXORA_ALLOW_PAID_POLLINATIONS") != "1"
    ):
        raise RuntimeError("Pollinations non autorisé.")

    response = requests.post(
        POLLINATIONS_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": "openai/gpt-5.4-nano",
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        timeout=timeout,
    )

    response.raise_for_status()
    return _extraire_openai(response.json())


def generer_texte(
    messages,
    max_tokens=800,
    temperature=0.7,
    mode="rapide",
    timeout=90
):
    if not isinstance(messages, list) or not messages:
        raise ValueError("Les messages transmis sont invalides.")

    if mode not in ("rapide", "collaboratif"):
        raise ValueError("Mode de fonctionnement inconnu.")

    max_tokens = max(1, min(int(max_tokens), 12000))
    temperature = max(0.0, min(float(temperature), 2.0))

    if mode == "collaboratif":
        return _generer_collaboratif(
            messages, max_tokens, temperature, timeout
        )

    fournisseurs = [
        ("Groq", _appeler_groq),
        ("Cloudflare", _appeler_cloudflare),
        ("ASTRO NEURAL CORE", _appeler_astro_core),
    ]

    erreurs = []

    for nom, fonction in fournisseurs:
        try:
            resultat = fonction(
                messages, max_tokens, temperature, timeout
            )

            logger.info(
                "ASTRO IA : réponse obtenue avec %s.",
                nom
            )

            return resultat

        except Exception as erreur:
            logger.warning(
                "ASTRO IA : %s indisponible (%s).",
                nom,
                type(erreur).__name__
            )
            erreurs.append(erreur)

    if os.getenv("NEXORA_ALLOW_PAID_POLLINATIONS") == "1":
        try:
            resultat = _appeler_pollinations(
                messages, max_tokens, temperature, timeout
            )

            logger.info(
                "ASTRO IA : réponse obtenue avec Pollinations."
            )

            return resultat

        except Exception as erreur:
            logger.warning(
                "ASTRO IA : Pollinations indisponible (%s).",
                type(erreur).__name__
            )
            erreurs.append(erreur)

    cause = next(
        (e for e in erreurs if isinstance(e, CloudflareSafetyError)),
        erreurs[-1] if erreurs else None
    )
    raise RuntimeError(
        "Aucun fournisseur de texte n'a pu répondre."
    ) from cause


def _generer_collaboratif(
    messages, max_tokens, temperature, timeout=90
):
    fournisseurs = {
        "Groq": _appeler_groq,
        "Cloudflare": _appeler_cloudflare,
        "ASTRO NEURAL CORE": _appeler_astro_core,
    }

    resultats = {}
    erreurs = {}

    # Appels séquentiels : évite les pointes de requêtes simultanées.
    # Deux résultats suffisent pour effectuer une comparaison.
    for nom, fonction in fournisseurs.items():
        try:
            resultat = fonction(
                messages, max_tokens, temperature, timeout
            )

            if isinstance(resultat, str) and resultat.strip():
                resultats[nom] = resultat.strip()
                logger.info(
                    "COLLABORATION : %s a répondu.",
                    nom
                )

            if len(resultats) >= 2:
                break

        except Exception as erreur:
            logger.warning(
                "COLLABORATION : %s indisponible (%s).",
                nom,
                type(erreur).__name__
            )
            erreurs[nom] = erreur

    if not resultats:
        cause = next(
            (
                e for e in erreurs.values()
                if isinstance(e, CloudflareSafetyError)
            ),
            next(iter(erreurs.values()), None)
        )
        raise RuntimeError(
            "Aucun modèle n'a pu participer à la collaboration."
        ) from cause

    premier_nom = next(iter(resultats))
    premiere_reponse = resultats[premier_nom]

    # Un seul résultat exploitable : aucun appel de synthèse inutile.
    if len(resultats) == 1:
        logger.info(
            "COLLABORATION : un seul moteur disponible (%s).",
            premier_nom
        )
        return premiere_reponse

    derniere_demande = messages[-1].get("content", "")

    synthese = [
        {
            "role": "system",
            "content": (
                "Tu es le synthétiseur central d'ASTRO AI. "
                "Compare les réponses, corrige les contradictions "
                "lorsque possible et produis une réponse claire. "
                "N'invente aucune information. "
                "Termine toutes tes phrases et ta réponse."
            )
        },
        {
            "role": "user",
            "content": (
                "Demande initiale :\\n"
                f"{derniere_demande}\\n\\n"
                "Réponses à comparer :\\n"
                + "\\n\\n".join(
                    f"{nom} :\\n{texte}"
                    for nom, texte in resultats.items()
                )
            )
        }
    ]

    # Une seule tentative de synthèse, sans boucle de fournisseurs.
    syntheseur = fournisseurs[premier_nom]

    try:
        resultat = syntheseur(
            synthese, max_tokens, temperature, timeout
        )

        if isinstance(resultat, str) and resultat.strip():
            logger.info(
                "COLLABORATION : synthèse réalisée par %s.",
                premier_nom
            )
            return resultat.strip()

    except Exception as erreur:
        logger.warning(
            "COLLABORATION : synthèse indisponible (%s).",
            type(erreur).__name__
        )

    logger.warning(
        "COLLABORATION : retour au premier résultat disponible."
    )
    return premiere_reponse

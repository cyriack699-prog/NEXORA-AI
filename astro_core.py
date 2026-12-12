import os
import logging
import requests

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

CLOUDFLARE_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"

POLLINATIONS_URL = "https://gen.pollinations.ai/v1/chat/completions"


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
    """Blocage d'une requête par le filtre de sécurité Cloudflare."""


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
        erreurs_api = data.get("errors", [])
        codes = [
            str(item.get("code", ""))
            for item in erreurs_api
            if isinstance(item, dict)
        ]

        if "8007" in codes:
            raise CloudflareSafetyError(
                "Cloudflare a bloqué ce message avec son filtre "
                "de sécurité. Essaie de reformuler ta demande."
            )

    response.raise_for_status()

    if data.get("success") is False:
        raise RuntimeError("Le service Cloudflare a refusé la requête.")

    contenu = data.get("result", {}).get("response")

    if not isinstance(contenu, str) or not contenu.strip():
        raise RuntimeError("Réponse Cloudflare invalide.")

    return contenu.strip()



def _appeler_pollinations(messages, max_tokens, temperature, timeout=90):
    api_key = os.getenv("POLLINATIONS_API_KEY")

    if not api_key or os.getenv("NEXORA_ALLOW_PAID_POLLINATIONS") != "1":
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


def generer_texte(messages, max_tokens=800, temperature=0.7, mode="rapide", timeout=90):
    """
    Point d'entrée central d'ASTRO NEURAL CORE.

    mode="rapide" :
        Groq puis Cloudflare en secours.

    mode="collaboratif" :
        Groq et Cloudflare travaillent indépendamment.
        Leurs réponses sont ensuite synthétisées.
    """

    if not isinstance(messages, list) or not messages:
        raise ValueError("Les messages transmis sont invalides.")

    if mode not in ("rapide", "collaboratif"):
        raise ValueError("Mode de fonctionnement inconnu.")

    max_tokens = max(1, min(int(max_tokens), 12000))
    temperature = max(0.0, min(float(temperature), 2.0))

    if mode == "collaboratif":
        return _generer_collaboratif(
            messages,
            max_tokens,
            temperature,
            timeout=timeout,
        )

    erreurs = []

    try:
        return _appeler_groq(messages, max_tokens, temperature, timeout=timeout)
    except Exception as erreur:
        logger.warning("Groq indisponible : %s", type(erreur).__name__)
        erreurs.append(erreur)

    try:
        return _appeler_cloudflare(messages, max_tokens, temperature, timeout=timeout)
    except requests.HTTPError as erreur:
        erreurs.append(erreur)

        if erreur.response is not None and erreur.response.status_code == 429:
            try:
                return _appeler_pollinations(
                    messages,
                    max_tokens,
                    temperature,
                    timeout=timeout,
                )
            except Exception as polli_erreur:
                logger.warning(
                    "Pollinations indisponible : %s",
                    type(polli_erreur).__name__,
                )

    except Exception as erreur:
        logger.warning(
            "Cloudflare indisponible : %s",
            type(erreur).__name__,
        )
        erreurs.append(erreur)

    raise RuntimeError(
        "Aucun fournisseur de texte n'a pu répondre."
    ) from erreurs[-1]


def _generer_collaboratif(messages, max_tokens, temperature, timeout=90):
    resultats = {}
    erreurs = {}

    fournisseurs = {
        "Groq": _appeler_groq,
        "Cloudflare": _appeler_cloudflare,
    }

    with ThreadPoolExecutor(max_workers=2) as executor:
        travaux = {
            nom: executor.submit(
                fonction,
                messages,
                max_tokens,
                temperature,
                timeout=timeout,
            )
            for nom, fonction in fournisseurs.items()
        }

        for nom, travail in travaux.items():
            try:
                resultats[nom] = travail.result()
            except Exception as erreur:
                logger.warning(
                    "%s indisponible pour la collaboration : %s",
                    nom,
                    type(erreur).__name__,
                )
                erreurs[nom] = erreur

    if not resultats:
        securite = next(
            (
                erreur
                for erreur in erreurs.values()
                if isinstance(erreur, CloudflareSafetyError)
            ),
            None,
        )

        if securite:
            raise RuntimeError(
                "Échec de la collaboration."
            ) from securite

        cause = next(iter(erreurs.values()), None)

        raise RuntimeError(
            "Aucun modèle n'a pu participer à la collaboration."
        ) from cause

    if len(resultats) == 1:
        return next(iter(resultats.values()))

    synthese = [
        {
            "role": "system",
            "content": (
                "Tu es le synthétiseur central d'ASTRO NEURAL CORE. "
                "Tu reçois plusieurs réponses produites indépendamment "
                "par des modèles d'intelligence artificielle. "
                "Compare-les, repère les points communs, corrige les "
                "contradictions lorsque c'est possible et conserve "
                "les informations utiles. Ne mentionne pas les noms "
                "des fournisseurs. Produis une seule réponse finale, "
                "claire, cohérente et naturelle. "
                "N'invente aucune information."
            ),
        },
        {
            "role": "user",
            "content": (
                "Voici la demande initiale :\n"
                f"{messages[-1].get('content', '')}\n\n"
                "Réponses des modèles :\n"
                + "\n\n".join(
                    f"Réponse {index} :\n{texte}"
                    for index, texte in enumerate(
                        resultats.values(),
                        start=1,
                    )
                )
            ),
        },
    ]

    try:
        return _appeler_groq(synthese, max_tokens, temperature, timeout=timeout)
    except Exception as erreur:
        logger.warning(
            "Synthèse Groq impossible : %s",
            type(erreur).__name__,
        )

    try:
        return _appeler_cloudflare(synthese, max_tokens, temperature, timeout=timeout)
    except Exception as erreur:
        logger.warning(
            "Synthèse Cloudflare impossible : %s",
            type(erreur).__name__,
        )

    return next(iter(resultats.values()))


import logging
import time
import re

from astro_omega4 import raisonner_omega4, omega4_diagnostic

logger = logging.getLogger("ASTRO_OMEGA5")

VERSION = "ASTRO OMEGA 5.0"

TERMINAISONS_SUSPECTES = (
    "et", "ou", "mais", "donc", "car",
    "avec", "pour", "parce que", "notamment",
    "par exemple", "ainsi que", "comme",
    "cependant", "en raison de"
)


def evaluer_reponse(reponse):
    """Contrôle structurel heuristique de la réponse."""
    if not isinstance(reponse, str) or not reponse.strip():
        return {
            "valide": False,
            "statut": "REPONSE_VIDE",
            "motif": "Aucun contenu exploitable."
        }

    texte = reponse.rstrip()
    minuscule = texte.lower()
    raisons = []

    fin_nettoyee = minuscule.rstrip(" .!?;:,()[]{}")
    import re
    correspondance = re.search(r"([a-zà-ÿ-]+)$", fin_nettoyee)
    mot_final = correspondance.group(1) if correspondance else ""

    terminaisons = (
        "et", "ou", "mais", "donc", "car", "avec",
        "pour", "notamment", "comme", "cependant"
    )

    fragments = (
        "gouver", "développ", "environnemen",
        "notammen", "configur", "optimis",
        "sécuris", "fonctionnemen"
    )

    if texte.count("```") % 2:
        raisons.append("Bloc de code potentiellement non terminé.")

    if texte.endswith((":", ",", ";", "—", "–")):
        raisons.append("Ponctuation de continuation.")

    if any(minuscule.endswith(x) for x in terminaisons):
        raisons.append("Expression de continuation.")

    if mot_final in fragments:
        raisons.append("Dernier mot potentiellement tronqué.")

    if len(texte) >= 250 and texte[-1] not in ".!?":
        raisons.append("Réponse longue sans ponctuation finale.")

    return {
        "valide": True,
        "statut": "A_VERIFIER" if raisons else "CONTENU_PRESENT",
        "motif": " ".join(dict.fromkeys(raisons)) if raisons
                 else "Aucune anomalie structurelle détectée.",
        "longueur": len(texte)
    }


def raisonner_omega5(
    messages,
    max_tokens=800,
    temperature=0.7,
    mode="rapide"
):
    debut = time.monotonic()

    resultat = raisonner_omega4(
        messages,
        max_tokens=max_tokens,
        temperature=temperature,
        mode=mode
    )

    controle = evaluer_reponse(resultat)

    if not controle["valide"]:
        raise RuntimeError(
            "ASTRO OMEGA 5.0 : réponse invalide."
        )

    if controle["statut"] == "A_VERIFIER":
        logger.warning(
            "%s : réponse potentiellement incomplète : %s",
            VERSION,
            controle["motif"]
        )
    else:
        logger.info("%s : contrôle structurel réussi.", VERSION)

    logger.info(
        "%s : traitement terminé en %.2f secondes.",
        VERSION,
        time.monotonic() - debut
    )

    return resultat


def omega5_diagnostic():
    try:
        precedent = omega4_diagnostic()
    except Exception as erreur:
        precedent = {"erreur": str(erreur)}

    return {
        "nom": VERSION,
        "statut": "OPERATIONNEL",
        "moteur_precedent": precedent,
        "controle_structurel": True,
        "detection_reponse_potentiellement_incomplete": True,
        "verification_semantique_automatique": False,
        "appels_api_supplementaires": 0,
        "moteur_utilise": "ASTRO OMEGA 4.0"
    }

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from astro_core import generer_texte

logger = logging.getLogger("ASTRO_COGNITION")

MOTS_COMPLEXES = (
    "analyse approfondie", "architecture", "algorithme",
    "optimisation", "stratégie", "stratégique",
    "développe", "construis", "compare", "diagnostic",
    "mathématique", "scientifique", "raisonnement",
    "résous", "résolution", "sécurité", "recherche",
    "projet complet", "intelligence artificielle"
)

def est_complexe(messages):
    """
    Analyse le dernier message utilisateur uniquement.
    Les longues instructions système ne doivent pas déclencher
    artificiellement le raisonnement collaboratif.
    """
    if not isinstance(messages, list):
        return False

    dernier_message = ""

    for element in reversed(messages):
        if not isinstance(element, dict):
            continue

        if element.get("role") == "user":
            contenu = element.get("content", "")
            if isinstance(contenu, str):
                dernier_message = contenu.strip().lower()
            break

    if not dernier_message:
        return False

    return (
        len(dernier_message) > 450
        or any(mot in dernier_message for mot in MOTS_COMPLEXES)
    )

def contexte_messages(messages):
    return "\n\n".join(
        f"{m.get('role', 'user').upper()} : "
        f"{str(m.get('content', ''))[:10000]}"
        for m in messages
        if isinstance(m, dict)
    )[-24000:]

def agent_expert(contexte, max_tokens, temperature):
    messages = [
        {
            "role": "system",
            "content": (
                "Tu es l'AGENT EXPERT d'ASTRO. "
                "Analyse la demande, identifie les contraintes, "
                "construis une solution précise et vérifiable. "
                "Explique les hypothèses importantes. "
                "Ne révèle pas de raisonnement interne détaillé."
            )
        },
        {"role": "user", "content": contexte}
    ]
    return generer_texte(
        messages, max_tokens, temperature, mode="rapide"
    )

def agent_critique(contexte, max_tokens, temperature):
    messages = [
        {
            "role": "system",
            "content": (
                "Tu es l'AGENT CRITIQUE indépendant d'ASTRO. "
                "Examine la demande, recherche les erreurs possibles, "
                "les hypothèses fragiles, les contradictions et les "
                "informations manquantes. Propose des corrections. "
                "Ne valide pas une affirmation sans justification."
            )
        },
        {"role": "user", "content": contexte}
    ]
    return generer_texte(
        messages, max_tokens, temperature, mode="rapide"
    )

def agent_jugement(contexte, expert, critique,
                   max_tokens, temperature, mode):
    messages = [
        {
            "role": "system",
            "content": (
                "Tu es le JUGE FINAL d'ASTRO. Tu dois comparer "
                "une analyse experte et une critique indépendante. "
                "Élimine les erreurs, corrige les contradictions "
                "et produis la meilleure réponse utile à l'utilisateur. "
                "Ne prétends pas avoir vérifié des faits externes "
                "si aucune source ne les confirme. "
                "Ne révèle pas de raisonnement interne détaillé."
            )
        },
        {
            "role": "user",
            "content": (
                "DEMANDE ET CONTEXTE :\n" + contexte
                + "\n\nANALYSE EXPERTE :\n" + expert
                + "\n\nANALYSE CRITIQUE :\n" + critique
                + "\n\nProduis maintenant la réponse finale."
            )
        }
    ]
    return generer_texte(
        messages, max_tokens, temperature, mode=mode
    )

def raisonner(messages, max_tokens=800,
              temperature=0.7, mode="rapide"):

    if not isinstance(messages, list) or not messages:
        raise ValueError("Contexte invalide.")

    if not est_complexe(messages):
        return generer_texte(
            messages, max_tokens, temperature, mode=mode
        )

    contexte = contexte_messages(messages)
    resultats = {}
    fonctions = {
        "expert": agent_expert,
        "critique": agent_critique
    }

    logger.info("ASTRO COGNITION : analyse approfondie activée.")

    with ThreadPoolExecutor(max_workers=2) as executor:
        travaux = {
            executor.submit(
                fonction, contexte, max_tokens, temperature
            ): nom
            for nom, fonction in fonctions.items()
        }

        for travail in as_completed(travaux):
            nom = travaux[travail]
            try:
                texte = travail.result()
                if isinstance(texte, str) and texte.strip():
                    resultats[nom] = texte
            except Exception:
                logger.exception(
                    "ASTRO COGNITION : agent %s indisponible.", nom
                )

    if not resultats:
        logger.warning(
            "ASTRO COGNITION : retour au moteur central."
        )
        return generer_texte(
            messages, max_tokens, temperature, mode=mode
        )

    if len(resultats) == 1:
        return next(iter(resultats.values()))

    try:
        resultat = agent_jugement(
            contexte,
            resultats["expert"],
            resultats["critique"],
            max_tokens,
            temperature,
            mode
        )
        if isinstance(resultat, str) and resultat.strip():
            logger.info("ASTRO COGNITION : synthèse validée.")
            return resultat
    except Exception:
        logger.exception(
            "ASTRO COGNITION : synthèse finale indisponible."
        )

    return resultats["expert"]

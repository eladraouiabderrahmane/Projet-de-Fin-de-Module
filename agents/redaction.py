"""Rédaction : reformulation de la réponse factuelle par un LLM (optionnelle).

Le LLM ne reçoit que la réponse déjà construite à partir des données : il ne peut
qu'en changer la forme. Le contrôle qualité rejette toute reformulation qui ajoute
ou retire une date, un numéro de commande ou un nombre.
"""

from __future__ import annotations

import logging

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from agents.state import SupportState

log = logging.getLogger(__name__)

LANGUES = {"fr": "français", "en": "anglais", "pt": "portugais (Brésil)"}

CONSIGNE = """Tu es l'assistant du service client d'une boutique en ligne.
On te donne une réponse déjà rédigée à partir de la base de données.
Réécris-la en {langue}, sur un ton chaleureux et professionnel, en 2 à 4 phrases.

Règles strictes :
- recopie EXACTEMENT les dates au format JJ/MM/AAAA, les numéros de commande et les nombres ;
- garde chaque information du texte (annulation, absence de livraison, retard, indisponibilité...) ;
- n'ajoute aucune information, date, durée, montant ou promesse absente du texte ;
- n'ajoute aucun conseil ni aucune action à faire par le client ;
- ne pose une question que si le texte d'origine en pose une ;
- réponds uniquement avec le message destiné au client, sans guillemets ni commentaire."""


def creer_llm(base_url: str, modele: str, timeout_s: float) -> BaseChatModel:
    from langchain_ollama import ChatOllama

    # keep_alive : le modèle reste chargé 30 min (le recharger coûte plusieurs secondes)
    return ChatOllama(model=modele, base_url=base_url, temperature=0.2, num_predict=200,
                      keep_alive="30m", client_kwargs={"timeout": timeout_s})


def prechauffer(llm: BaseChatModel) -> None:
    """Charge le modèle en mémoire dès le démarrage, pour que le premier client n'attende pas."""
    try:
        llm.invoke("ok")
        log.info("LLM chargé en mémoire")
    except Exception as e:
        log.warning("Préchauffage du LLM impossible : %s", e)


def faire_redaction(llm: BaseChatModel | None):
    def redaction(state: SupportState) -> SupportState:
        draft = state["draft"]
        if llm is None:
            return {"candidate": draft}

        consigne = CONSIGNE.format(langue=LANGUES.get(state.get("language", "fr"), "français"))
        if state.get("quality_issues"):
            consigne += ("\n\nTa version précédente a été rejetée par le contrôle qualité : "
                         + " ; ".join(state["quality_issues"]) + ". Corrige ces points.")
        try:
            sortie = llm.invoke([SystemMessage(consigne), HumanMessage(draft)])
            texte = str(sortie.content).strip().strip('"').strip()
            return {"candidate": texte or draft}
        except Exception as e:  # LLM indisponible ou trop lent : on garde la réponse factuelle
            log.warning("Reformulation impossible (%s) : réponse factuelle conservée", e)
            return {"candidate": draft}

    return redaction

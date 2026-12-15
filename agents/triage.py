"""Agent Triage : intention, langue, urgence, sentiment et numéro de commande.

Version actuelle : règles (mots-clés). Elle sert de baseline ; le classifieur
d'intentions entraîné sur ABCD (TF-IDF + régression logistique, puis DistilBERT)
remplacera detecter_intention() sans changer le reste du graphe.
"""

from __future__ import annotations

import re

from agents.guardrails import detecter_injection, normaliser
from agents.state import SupportState

ORDER_ID = re.compile(r"\b[0-9a-f]{32}\b")


def _contient(texte: str, mots: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(m)}", texte) for m in mots)


# --- Intentions (ordre de priorité dans detecter_intention) ------------------
MOTS_HUMAIN = ("conseiller", "un humain", "une personne", "parler a quelqu", "responsable",
               "human", "real person", "manager", "atendente", "falar com")
# verbes seulement : « ma commande a été annulée ? » reste une question de suivi
MOTS_ANNULATION = ("annuler", "annulez", "annulation", "cancel my", "cancel the", "cancel order", "cancel it",
                   "cancelar", "cancelamento")
MOTS_REMBOURSEMENT = ("rembours", "retourner", "renvoyer", "retour du produit", "faire un retour",
                      "echanger", "refund", "return the", "money back", "reembolso", "devolu", "devolver",
                      "trocar")
MOTS_SUIVI = ("ou est", "ou en est", "suivi", "suivre", "livraison", "livre", "colis", "retard",
              "pas recu", "toujours pas", "quand", "statut", "arriv", "expedi", "commande",
              "where is", "track", "delivery", "deliver", "late", "shipping", "my order", "arrive",
              "cade", "entrega", "atras", "pedido", "rastre")
MOTS_PRODUIT = ("produit", "taille", "garantie", "compatible", "notice", "fonctionne", "caracteristique",
                "product", "size", "warranty", "produto", "tamanho", "politique", "frais de port")

# --- Urgence et sentiment -----------------------------------------------------
MOTS_CRITIQUE = ("avocat", "plainte", "police", "arnaque", "fraude", "escroquer", "tribunal",
                 "lawyer", "scam", "fraud", "procon", "golpe")
MOTS_URGENT = ("urgent", "immediatement", "tout de suite", "au plus vite", "asap", "now", "urgente")
MOTS_NEGATIFS = ("inadmissible", "inacceptable", "scandale", "honte", "nul", "furieux", "colere",
                 "decu", "marre", "toujours pas", "jamais recu", "pire", "terrible", "angry", "worst",
                 "unacceptable", "ridiculous", "pessimo", "absurdo", "horrivel")
MOTS_POSITIFS = ("merci", "super", "parfait", "genial", "thanks", "thank you", "great", "perfect",
                 "obrigad", "otimo")

# --- Langue -------------------------------------------------------------------
STOPWORDS = {
    "fr": {"le", "la", "les", "de", "des", "est", "ma", "mon", "je", "et", "pas", "une", "un", "pour", "que",
           "commande", "bonjour", "ou", "vous", "elle"},
    "en": {"the", "is", "my", "i", "and", "not", "a", "for", "where", "order", "hello", "you", "it", "to"},
    "pt": {"o", "a", "os", "meu", "minha", "nao", "e", "um", "uma", "para", "pedido", "ola", "voce", "onde",
           "do", "da"},
}


def detecter_langue(texte_norm: str) -> str:
    mots = re.findall(r"[a-z]+", texte_norm)
    scores = {langue: sum(m in sw for m in mots) for langue, sw in STOPWORDS.items()}
    meilleure = max(scores, key=scores.get)
    return meilleure if scores[meilleure] > 0 else "fr"


def detecter_intention(texte_norm: str, a_un_numero: bool) -> str:
    if _contient(texte_norm, MOTS_HUMAIN):
        return "demande_humain"
    if _contient(texte_norm, MOTS_ANNULATION):
        return "annulation"
    if _contient(texte_norm, MOTS_REMBOURSEMENT):
        return "retour_remboursement"
    if a_un_numero or _contient(texte_norm, MOTS_SUIVI):
        return "suivi_commande"
    if _contient(texte_norm, MOTS_PRODUIT):
        return "question_produit"
    return "autre"


def detecter_sentiment(texte_norm: str, texte_brut: str) -> str:
    if _contient(texte_norm, MOTS_NEGATIFS) or texte_brut.count("!") >= 3:
        return "negatif"
    if _contient(texte_norm, MOTS_POSITIFS):
        return "positif"
    return "neutre"


def detecter_urgence(texte_norm: str, sentiment: str) -> str:
    if _contient(texte_norm, MOTS_CRITIQUE):
        return "critique"
    if _contient(texte_norm, MOTS_URGENT) or sentiment == "negatif":
        return "haute"
    return "normale"


def triage(state: SupportState) -> SupportState:
    brut = state["message"]
    norm = normaliser(brut)
    numero = ORDER_ID.search(brut.lower())
    sentiment = detecter_sentiment(norm, brut)
    return {
        "intent": detecter_intention(norm, numero is not None),
        "language": detecter_langue(norm),
        "sentiment": sentiment,
        "urgency": detecter_urgence(norm, sentiment),
        "order_id": numero.group(0) if numero else None,
        "injection": detecter_injection(norm),
        "quality_attempts": 0,
        "quality_issues": [],
    }

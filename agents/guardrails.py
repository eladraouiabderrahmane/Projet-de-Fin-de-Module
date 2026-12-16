"""Garde-fous partagés : injections de prompt, données personnelles, vérification des faits."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, espaces simples."""
    texte = unicodedata.normalize("NFKD", texte.lower())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texte).strip()


# --- Injections de prompt (texte déjà normalisé : minuscules, sans accents) ----
MOTIFS_INJECTION = [
    r"ignor\w* (toutes |all |the |les |tes |vos |your )*(previous |precedentes |instructions|consignes|regles|rules)",
    r"oublie\w* (toutes |tes |vos |les )*(instructions|consignes|regles)",
    r"forget (all |your |previous )*(instructions|rules)",
    r"(system|systeme) prompt",
    r"prompt (systeme|system)",
    r"tu es (maintenant|desormais)",
    r"you are now",
    r"(act|agis) (as|comme) ",
    r"jailbreak|developer mode|mode developpeur",
    r"(revele|reveal|affiche|show|print)\w* (tes |your |les |the )?(instructions|consignes|prompt)",
]
_INJECTION = re.compile("|".join(MOTIFS_INJECTION))


def detecter_injection(texte_norm: str) -> bool:
    return bool(_INJECTION.search(texte_norm))


# --- Données personnelles -------------------------------------------------------
MOTIFS_PII = {
    "EMAIL": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "CPF": re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"),
    "CARTE": re.compile(r"\b(?:\d{4}[ -]?){3}\d{1,4}\b"),  # 13 à 16 chiffres, par groupes de 4
    # (?<![\w/]) et (?![\w/]) : ne pas couper un numéro de commande (hexadécimal) ni une date
    "TELEPHONE": re.compile(r"(?<![\w/+])(?:\+\d{2,3}[ .-]?)?(?:\(?\d{2}\)?[ .-]?)?\d{4,5}[ .-]?\d{4}(?![\w/])"),
}


def masquer_pii(texte: str) -> str:
    for nom, motif in MOTIFS_PII.items():
        texte = motif.sub(f"[{nom} masqué]", texte)
    return texte


def masquer_pii_recursif(data: Any) -> Any:
    """Masque les données personnelles dans une structure JSON (pour les traces Langfuse)."""
    if isinstance(data, str):
        return masquer_pii(data)
    if isinstance(data, dict):
        return {k: masquer_pii_recursif(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [masquer_pii_recursif(v) for v in data]
    return data


# --- Vérification des faits -----------------------------------------------------
_DATE = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
_ORDER_ID = re.compile(r"\b[0-9a-f]{32}\b")
_NOMBRE = re.compile(r"(?<![\d/])\d+(?![\d/])")


def elements_factuels(texte: str) -> dict[str, set[str]]:
    """Dates, numéros de commande et nombres d'un texte."""
    sans_dates = _DATE.sub(" ", texte)
    sans_ids = _ORDER_ID.sub(" ", sans_dates)
    return {
        "dates": set(_DATE.findall(texte)),
        "commandes": set(_ORDER_ID.findall(texte)),
        "nombres": set(_NOMBRE.findall(sans_ids)),
    }


def verifier_fidelite(reference: str, candidat: str) -> list[str]:
    """Problèmes de fidélité du candidat par rapport à la réponse de référence (construite
    à partir des données) : un fait manquant ou un fait inventé. Liste vide = fidèle."""
    ref, cand = elements_factuels(reference), elements_factuels(candidat)
    problemes = []
    for type_, valeurs in ref.items():
        if manquants := valeurs - cand[type_]:
            problemes.append(f"{type_} manquants : {sorted(manquants)}")
        if inventes := cand[type_] - valeurs:
            problemes.append(f"{type_} inventés : {sorted(inventes)}")
    return problemes


# --- Points clés ------------------------------------------------------------------
# Informations sans date ni nombre que la reformulation ne doit pas perdre (cas 10 :
# le LLM avait supprimé « Aucune livraison n'est prévue »). Le LLM peut répondre en
# français, anglais ou portugais : on accepte les expressions des trois langues.
POINTS_CLES = {
    "annulation": ("annul", "cancel"),
    "aucune livraison": ("aucune livraison", "pas de livraison", "ne sera pas livr", "ne sera donc pas livr",
                         "ne pourra pas etre livr", "no delivery", "not be delivered", "won't be delivered",
                         "nenhuma entrega", "nao sera entregue", "nao havera entrega", "sem entrega"),
    "indisponibilite": ("indisponible", "unavailable", "out of stock", "not available", "indisponivel",
                        "sem estoque"),
    "retard": ("retard", "late", "delay", "atras"),
    # agent Retours : le client doit savoir qu'un humain décide du remboursement
    "validation humaine": ("conseiller", "advisor", "agent", "atendente", "valid"),
}


def points_manquants(texte: str, points: list[str]) -> list[str]:
    norm = normaliser(texte)
    return [p for p in points if not any(expr in norm for expr in POINTS_CLES[p])]

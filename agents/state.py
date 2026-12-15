"""État partagé entre les nœuds du graphe."""

from __future__ import annotations

from typing import Any, TypedDict


class SupportState(TypedDict, total=False):
    # Entrée
    message: str
    customer_unique_id: str | None
    conversation_id: str | None

    # Triage
    intent: str          # suivi_commande, annulation, retour_remboursement, question_produit, demande_humain, autre
    language: str        # fr, en, pt
    urgency: str         # basse, normale, haute, critique
    sentiment: str       # negatif, neutre, positif
    order_id: str | None
    injection: bool      # tentative d'injection de prompt détectée

    # Agent métier
    agent: str                  # dernier agent ayant produit la réponse
    facts: dict[str, Any]       # données sur lesquelles la réponse s'appuie (sources)
    draft: str                  # réponse factuelle construite à partir des données
    key_points: list[str]       # informations que la reformulation doit garder (voir guardrails.POINTS_CLES)
    candidate: str              # réponse reformulée, en attente du contrôle qualité
    needs_escalation: bool
    escalation_reason: str

    # Qualité
    quality_attempts: int
    quality_issues: list[str]

    # Sortie
    response: str
    escalated: bool
    ticket_id: str | None

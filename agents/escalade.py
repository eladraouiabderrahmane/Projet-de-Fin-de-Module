"""Agent Escalade, et réponses simples sans agent métier (clarification, refus)."""

from __future__ import annotations

from agents.guardrails import masquer_pii
from agents.ports import TicketRepository
from agents.qualite import MAX_TENTATIVES
from agents.state import SupportState

RAISONS = {
    "demande_humain": "Le client demande à parler à un conseiller",
    "annulation": "Demande d'annulation de commande (action réservée à un conseiller)",
    "retour_remboursement": "Demande de retour / remboursement (agent Retours pas encore disponible)",
    "question_produit": "Question produit (agent FAQ pas encore disponible)",
}
PRIORITES = {"critique": "critique", "haute": "haute", "basse": "basse"}

# Messages fixes, dans la langue détectée par le Triage (français par défaut)
MESSAGES = {
    "transfert": {
        "fr": "J'ai transmis votre demande à un conseiller (ticket {ticket}). Il reviendra vers vous rapidement.",
        "en": "I have passed your request on to an advisor (ticket {ticket}). They will get back to you shortly.",
        "pt": "Encaminhei sua solicitação a um atendente (chamado {ticket}). Ele retornará em breve.",
    },
    "clarifier": {
        "fr": ("Je suis l'assistant du service client. Je peux vous renseigner sur vos commandes "
               "(où en est la livraison, retard éventuel). Pouvez-vous préciser votre demande ?"),
        "en": ("I am the customer service assistant. I can help you with your orders "
               "(delivery status, possible delays). Could you tell me more about your request?"),
        "pt": ("Sou o assistente do atendimento ao cliente. Posso informar sobre seus pedidos "
               "(andamento da entrega, possíveis atrasos). Pode detalhar sua solicitação?"),
    },
    "bloquer": {
        "fr": ("Je ne peux pas donner suite à cette demande. Je peux en revanche vous aider "
               "pour le suivi de vos commandes."),
        "en": "I cannot act on this request. I can, however, help you track your orders.",
        "pt": "Não posso atender a esta solicitação. Posso, porém, ajudar no acompanhamento dos seus pedidos.",
    },
}


def message(cle: str, state: SupportState, **valeurs) -> str:
    textes = MESSAGES[cle]
    return textes.get(state.get("language", "fr"), textes["fr"]).format(**valeurs)


def _raison(state: SupportState) -> str:
    if state.get("escalation_reason"):
        return state["escalation_reason"]
    if state.get("quality_issues") and state.get("quality_attempts", 0) >= MAX_TENTATIVES:
        return "Contrôle qualité échoué deux fois : " + " ; ".join(state["quality_issues"])
    if state.get("urgency") == "critique":
        return "Message critique (menace juridique, fraude...)"
    return RAISONS.get(state.get("intent", ""), "Demande urgente hors périmètre des agents")


def faire_escalade(tickets: TicketRepository):
    def escalade(state: SupportState) -> SupportState:
        priorite = PRIORITES.get(state.get("urgency", ""), "normale")
        if state.get("facts", {}).get("is_stuck") and priorite == "normale":
            priorite = "haute"
        ticket_id = tickets.create_ticket(
            conversation_id=state.get("conversation_id"),
            order_id=state.get("order_id"),
            priority=priorite,
            reason=_raison(state),
        )
        # Réponse validée par la qualité si elle existe, sinon la réponse factuelle (fidèle par construction)
        base = state.get("response") or state.get("draft") or ""
        transfert = message("transfert", state, ticket=ticket_id[:8])
        return {
            "agent": "escalade",
            "response": masquer_pii(f"{base}\n\n{transfert}".strip()),
            "escalated": True,
            "ticket_id": ticket_id,
        }

    return escalade


def clarifier(state: SupportState) -> SupportState:
    return {"agent": "triage", "response": message("clarifier", state)}


def bloquer(state: SupportState) -> SupportState:
    return {"agent": "qualite", "response": message("bloquer", state)}

"""Graphe LangGraph du support client.

    message -> triage -> commande -> redaction -> qualite -> (fin | escalade)
                      -> retours  ---^              ^   |
                      -> escalade                   |   |
                      -> clarifier                  +---+  reformulation rejetée (2 essais max)
                      -> bloquer  (injection de prompt)

L'agent Retours n'est branché que si un dépôt de retours est fourni. Les agents
Produit/FAQ et Analyste ne sont pas encore branchés : leurs demandes partent vers
l'escalade.
"""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from agents.commande import faire_agent_commande
from agents.escalade import bloquer, clarifier, faire_escalade
from agents.ports import OrderRepository, ReturnRepository, TicketRepository
from agents.qualite import qualite, router_qualite
from agents.redaction import faire_redaction
from agents.retours import faire_agent_retours
from agents.state import SupportState
from agents.triage import triage


def router_triage(state: SupportState, avec_retours: bool = False) -> str:
    if state.get("injection"):
        return "bloquer"
    # une annulation modifie la commande : action réservée à un conseiller
    if state.get("urgency") == "critique" or state.get("intent") in ("demande_humain", "annulation"):
        return "escalade"
    if state.get("intent") == "suivi_commande":
        return "commande"
    if state.get("intent") == "retour_remboursement" and avec_retours:
        return "retours"
    if state.get("intent") in ("retour_remboursement", "question_produit"):
        return "escalade"
    if state.get("urgency") == "haute":
        return "escalade"
    return "clarifier"


def construire_graphe(orders: OrderRepository, tickets: TicketRepository, llm: BaseChatModel | None = None,
                      retours: ReturnRepository | None = None):
    g = StateGraph(SupportState)
    g.add_node("triage", triage)
    g.add_node("commande", faire_agent_commande(orders))
    destinations = ["commande", "escalade", "clarifier", "bloquer"]
    if retours is not None:
        g.add_node("retours", faire_agent_retours(orders, retours, tickets))
        g.add_edge("retours", "redaction")
        destinations.append("retours")
    g.add_node("redaction", faire_redaction(llm))
    g.add_node("qualite", qualite)
    g.add_node("escalade", faire_escalade(tickets))
    g.add_node("clarifier", clarifier)
    g.add_node("bloquer", bloquer)

    g.add_edge(START, "triage")
    g.add_conditional_edges("triage", lambda s: router_triage(s, retours is not None), destinations)
    g.add_edge("commande", "redaction")
    g.add_edge("redaction", "qualite")
    g.add_conditional_edges("qualite", router_qualite, {"redaction": "redaction", "escalade": "escalade", "fin": END})
    for noeud in ("escalade", "clarifier", "bloquer"):
        g.add_edge(noeud, END)
    return g.compile()

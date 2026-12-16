"""Agent Retours & Remboursement : éligibilité, demande « en_attente », jamais de remboursement automatique."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from agents.graph import construire_graphe
from agents.ports import RefundRequest
from agents.retours import detecter_motif, faire_agent_retours
from tests.conftest import CLIENT, FakeOrders, commande

NUMERO = "a" * 32


class FakeRetours:
    def __init__(self, existantes=None):
        self.existantes = existantes or []
        self.creees: list[dict] = []

    def policies(self):
        return {"retractation": 7, "defaut": 90}

    def order_amount(self, order_id):
        return Decimal("149.90")

    def refund_requests(self, order_id):
        return [d for d in self.existantes if d.order_id == order_id]

    def create_refund_request(self, **kwargs):
        self.creees.append(kwargs)
        return "demande-1"


def livree(jours_avant_aujourd_hui: int, **kw):
    """Commande livrée il y a n jours (aujourd'hui = 10/12/2026 dans les tests)."""
    livraison = datetime(2026, 12, 10, 15, 0) - timedelta(days=jours_avant_aujourd_hui)
    return commande(status="delivered", delay_days=-2, delivered=livraison, **kw)


def agent(commandes, retours, tickets):
    return faire_agent_retours(FakeOrders({CLIENT: commandes}), retours, tickets)


@pytest.mark.parametrize("message, motif", [
    ("Je veux être remboursé", "retractation"),
    ("La taille ne me va pas", "retractation"),
    ("Le produit est arrivé cassé", "defaut"),
    ("The item is broken", "defaut"),
    ("O produto chegou quebrado", "defaut"),
])
def test_motif(message, motif):
    assert detecter_motif(message) == motif


def test_retour_eligible_cree_une_demande_en_attente_et_un_ticket(tickets):
    retours = FakeRetours()
    etat = agent([livree(1)], retours, tickets)({"customer_unique_id": CLIENT, "message": "Je veux être remboursé",
                                                 "conversation_id": "conv-1"})
    assert etat["escalated"] and etat["ticket_id"]
    assert retours.creees[0]["amount"] == Decimal("149.90") and retours.creees[0]["order_id"] == NUMERO
    assert "status" not in retours.creees[0]  # l'agent ne choisit jamais le statut : toujours « en_attente »
    assert "149,90 R$" in etat["draft"] and "conseiller doit la valider" in etat["draft"]
    assert tickets.crees[0]["reason"].startswith("Remboursement à valider")


def test_retractation_hors_delai_refusee_sans_demande(tickets):
    retours = FakeRetours()
    etat = agent([livree(20)], retours, tickets)({"customer_unique_id": CLIENT, "message": "Je veux être remboursé"})
    assert retours.creees == [] and tickets.crees == [] and not etat.get("escalated")
    assert "délai de retour" in etat["draft"] and "90 jours" in etat["draft"]


def test_produit_defectueux_delai_de_90_jours(tickets):
    retours = FakeRetours()
    agent([livree(20)], retours, tickets)({"customer_unique_id": CLIENT, "message": "Le produit est cassé"})
    assert retours.creees and "défectueux" in retours.creees[0]["reason"]


def test_commande_pas_encore_livree(tickets):
    retours = FakeRetours()
    etat = agent([commande()], retours, tickets)({"customer_unique_id": CLIENT, "message": "Je veux renvoyer"})
    assert retours.creees == [] and "pas encore été livrée" in etat["draft"]


def test_demande_existante_pas_de_doublon(tickets):
    deja = RefundRequest("d-1", NUMERO, "en_attente", Decimal("149.90"), datetime(2026, 12, 9, 10, 0))
    retours = FakeRetours([deja])
    etat = agent([livree(1)], retours, tickets)({"customer_unique_id": CLIENT, "message": "Où en est mon remboursement ?"})
    assert retours.creees == [] and "existe déjà" in etat["draft"] and "en attente de validation" in etat["draft"]


def test_graphe_avec_agent_retours(tickets):
    retours = FakeRetours()
    g = construire_graphe(FakeOrders({CLIENT: [livree(1)]}), tickets, retours=retours)
    etat = g.invoke({"message": "Je veux être remboursé", "customer_unique_id": CLIENT, "conversation_id": "conv-1"})
    assert etat["agent"] == "retours" and etat["escalated"] and len(retours.creees) == 1
    assert len(tickets.crees) == 1  # pas de second ticket créé par le nœud d'escalade

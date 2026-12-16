"""Agent Retours & Remboursement : éligibilité d'un retour, puis demande soumise à un humain.

L'agent ne rembourse jamais : il vérifie l'éligibilité avec les règles de retour
(table return_policies), puis enregistre une demande « en_attente » et un ticket.
Un conseiller valide ou refuse la demande (contrainte SQL sur refund_requests).

Comme l'agent Commande, il construit une réponse factuelle (draft) que le LLM peut
reformuler ; le contrôle qualité vérifie ensuite dates, numéros et points clés.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from agents.guardrails import normaliser
from agents.ports import Order, OrderRepository, ReturnRepository, TicketRepository
from agents.state import SupportState

# motif « defaut » si le client parle d'un produit abîmé, sinon rétractation
MOTS_DEFAUT = ("casse", "abime", "defectueux", "defaut", "ne fonctionne pas", "marche pas", "endommage", "panne",
               "broken", "damaged", "defective", "not working", "doesn't work", "faulty",
               "quebrad", "defeito", "danificad", "nao funciona", "estragad")
LIBELLES_MOTIF = {"retractation": "changement d'avis", "defaut": "produit défectueux ou abîmé"}
LIBELLES_STATUT = {"en_attente": "en attente de validation par un conseiller",
                   "valide": "validée par un conseiller", "refuse": "refusée par un conseiller"}


def _d(valeur: date | datetime) -> str:
    return valeur.strftime("%d/%m/%Y")


def _montant(valeur: Decimal) -> str:
    return f"{valeur:.2f}".replace(".", ",") + " R$"


def detecter_motif(message: str) -> str:
    texte = normaliser(message)
    return "defaut" if any(m in texte for m in MOTS_DEFAUT) else "retractation"


def choisir_commande(commandes: list[Order]) -> Order | None:
    """Sans numéro : la commande livrée la plus récente, sinon la plus récente."""
    livrees = [c for c in commandes if c.status == "delivered"]
    return livrees[0] if livrees else (commandes[0] if commandes else None)


def faire_agent_retours(orders: OrderRepository, retours: ReturnRepository, tickets: TicketRepository):
    def agent_retours(state: SupportState) -> SupportState:
        client = state.get("customer_unique_id")
        if not client:
            return {"agent": "retours", "facts": {},
                    "draft": "Pour une demande de retour, merci de vous connecter à votre compte client."}

        numero = state.get("order_id")
        commande = orders.get_order(numero, client) if numero else choisir_commande(orders.list_orders(client))
        if commande is None:
            message = (f"Je ne trouve pas de commande n° {numero} associée à votre compte. Pouvez-vous vérifier le numéro ?"
                       if numero else "Je ne trouve aucune commande associée à votre compte.")
            return {"agent": "retours", "facts": {"trouvee": False}, "draft": message}

        n = f"la commande n° {commande.order_id}"
        base: SupportState = {"agent": "retours", "order_id": commande.order_id}

        # une demande existe déjà : on donne son état au lieu d'en créer une deuxième
        existantes = retours.refund_requests(commande.order_id)
        if existantes:
            d = existantes[0]
            return base | {"facts": {"demande": d.id, "statut": d.status},
                           "draft": f"Une demande de remboursement existe déjà pour {n} : elle est {LIBELLES_STATUT[d.status]}."}

        if commande.status in ("canceled", "unavailable"):
            return base | {"facts": {"status": commande.status}, "needs_escalation": True,
                           "escalation_reason": "Question de remboursement sur une commande annulée",
                           "draft": f"Pour {n}, qui a été annulée, un conseiller va vérifier votre remboursement."}
        if commande.status != "delivered":
            return base | {"facts": {"status": commande.status},
                           "draft": (f"Un retour n'est possible qu'après la livraison : {n} n'a pas encore été livrée. "
                                     "Vous pouvez me demander où elle en est.")}

        motif = detecter_motif(state.get("message", ""))
        delai = retours.policies()[motif]
        livree_le = commande.delivered_customer_at.date()
        ecoules = (orders.today() - livree_le).days
        faits = {"order_id": commande.order_id, "motif": motif, "delai_jours": delai,
                 "livree_le": livree_le.isoformat(), "jours_depuis_livraison": ecoules, "source": "return_policies"}

        if ecoules > delai:
            texte = (f"La commande n° {commande.order_id} a été livrée le {_d(livree_le)}, il y a {ecoules} jours. Le délai de retour "
                     f"pour un {LIBELLES_MOTIF[motif]} est de {delai} jours : il est dépassé, je ne peux donc pas "
                     "enregistrer de retour.")
            if motif == "retractation":
                texte += f" Si le produit est défectueux, le délai est de {retours.policies()['defaut']} jours : précisez-le."
            return base | {"facts": faits | {"eligible": False}, "draft": texte}

        montant = retours.order_amount(commande.order_id)
        raison = f"Retour ({LIBELLES_MOTIF[motif]}), livrée il y a {ecoules} jours, délai {delai} jours"
        ticket_id = tickets.create_ticket(conversation_id=state.get("conversation_id"), order_id=commande.order_id,
                                          priority="normale", reason=f"Remboursement à valider : {raison}")
        demande_id = retours.create_refund_request(order_id=commande.order_id, conversation_id=state.get("conversation_id"),
                                                   ticket_id=ticket_id, amount=montant, reason=raison)
        return base | {
            "facts": faits | {"eligible": True, "montant": str(montant), "demande": demande_id},
            "draft": (f"Votre demande de retour pour {n} ({LIBELLES_MOTIF[motif]}) est enregistrée. "
                      f"Montant concerné : {_montant(montant)}. Un conseiller doit la valider avant tout "
                      "remboursement : vous recevrez sa réponse par e-mail."),
            "key_points": ["validation humaine"],
            "escalated": True,
            "ticket_id": ticket_id,
        }

    return agent_retours

"""Agent Commande : statut et retard d'une commande, à partir de la base uniquement.

La réponse est d'abord construite par un gabarit à partir des données (draft) : elle est
fidèle par construction. Le nœud de rédaction peut ensuite la reformuler avec un LLM ;
le contrôle qualité vérifie que la reformulation n'a rien ajouté ni retiré.
"""

from __future__ import annotations

from datetime import date, datetime

from agents.ports import Order, OrderRepository, ShipmentEvent
from agents.state import SupportState

STATUTS_EN_COURS = {"created", "approved", "invoiced", "processing", "shipped"}
SEUIL_RETARD_ESCALADE_J = 7  # au-delà, un humain est prévenu (cf. notebook : les notes chutent dès 4 jours)


def _d(valeur: date | datetime | None) -> str:
    return valeur.strftime("%d/%m/%Y") if valeur else ""


# Étapes intermédiaires du suivi (les étapes réelles sont déjà dans la réponse)
LIBELLES_SUIVI = {
    "centre_tri": "arrivée au centre de tri de {lieu}",
    "en_transit": "en transit vers l'État {uf}",
    "centre_distribution": "arrivée au centre de distribution de {lieu}",
    "en_cours_livraison": "en cours de livraison à {lieu}",
}


def etape_suivi(e: ShipmentEvent | None) -> str:
    """Phrase sur la dernière étape du suivi, ou "" si elle n'apporte rien de plus."""
    if e is None or e.event not in LIBELLES_SUIVI:
        return ""
    lieu = f"{e.city.title()} ({e.state})" if e.city else (e.state or "")
    return f" Dernière étape du suivi, le {_d(e.event_at)} : {LIBELLES_SUIVI[e.event].format(lieu=lieu, uf=e.state)}."


def _jours(n: int) -> str:
    return f"{n} jour" + ("s" if n > 1 else "")


def choisir_commande(commandes: list[Order]) -> tuple[Order | None, list[Order]]:
    """Sans numéro : la commande en cours si elle est unique, sinon la plus récente.
    Renvoie (commande choisie, commandes en cours si plusieurs -> à faire préciser)."""
    en_cours = [c for c in commandes if c.status in STATUTS_EN_COURS]
    if len(en_cours) > 1:
        return None, en_cours
    if en_cours:
        return en_cours[0], []
    return (commandes[0] if commandes else None), []


def rediger_statut(c: Order, aujourd_hui: date, dernier_suivi: ShipmentEvent | None = None) -> str:
    n = f"Votre commande n° {c.order_id}"
    estimee = _d(c.estimated_delivery_date)
    retard = c.delay_days or 0

    if c.status == "delivered":
        texte = f"{n} a été livrée le {_d(c.delivered_customer_at)}"
        if retard > 0:
            return (f"{texte}, avec {_jours(retard)} de retard par rapport à la date prévue ({estimee}). "
                    "Nous vous prions de nous excuser pour ce retard.")
        return f"{texte}, dans les délais (date prévue : {estimee})."

    if c.status == "canceled":
        return f"{n} a été annulée. Aucune livraison n'est prévue."
    if c.status == "unavailable":
        return f"{n} n'a pas pu être préparée car le produit est indisponible."

    if c.status == "shipped":
        texte = f"{n} a été remise au transporteur le {_d(c.delivered_carrier_at)}." + etape_suivi(dernier_suivi)
        if retard > 0:
            return (f"{texte} Elle devait être livrée au plus tard le {estimee} : "
                    f"elle a donc {_jours(retard)} de retard. Nous vous prions de nous excuser.")
        restant = (c.estimated_delivery_date - aujourd_hui).days
        if restant == 0:
            return f"{texte} Elle doit vous être livrée au plus tard aujourd'hui ({estimee})."
        return f"{texte} Elle doit vous être livrée au plus tard le {estimee}, soit dans {_jours(restant)}."

    # created / approved / invoiced / processing : pas encore expédiée
    texte = f"{n}, passée le {_d(c.purchased_at)}, est en cours de préparation et n'a pas encore été expédiée"
    if retard > 0:
        return (f"{texte}. Elle devait être livrée au plus tard le {estimee} : "
                f"elle a donc {_jours(retard)} de retard. Nous vous prions de nous excuser.")
    return f"{texte}. La livraison est prévue au plus tard le {estimee}."


def points_cles(c: Order) -> list[str]:
    """Informations de la réponse que le contrôle qualité vérifie après reformulation."""
    if c.status == "canceled":
        return ["annulation", "aucune livraison"]
    if c.status == "unavailable":
        return ["indisponibilite"]
    if (c.delay_days or 0) > 0:
        return ["retard"]
    return []


def faits(c: Order, aujourd_hui: date) -> dict:
    return {
        "source": "v_orders",
        "date_courante": aujourd_hui.isoformat(),
        "order_id": c.order_id,
        "status": c.status,
        "purchased_at": c.purchased_at.isoformat(),
        "delivered_carrier_at": c.delivered_carrier_at.isoformat() if c.delivered_carrier_at else None,
        "delivered_customer_at": c.delivered_customer_at.isoformat() if c.delivered_customer_at else None,
        "estimated_delivery_date": c.estimated_delivery_date.isoformat(),
        "delay_days": c.delay_days,
        "is_late": c.is_late,
        "is_stuck": c.is_stuck,
    }


def faire_agent_commande(orders: OrderRepository):
    def agent_commande(state: SupportState) -> SupportState:
        client = state.get("customer_unique_id")
        if not client:
            return {"agent": "commande", "facts": {},
                    "draft": "Pour suivre une commande, merci de vous connecter à votre compte client."}

        aujourd_hui = orders.today()
        numero = state.get("order_id")
        if numero:
            commande = orders.get_order(numero, client)
            if commande is None:
                # même message que la commande existe ou non : aucune fuite d'information
                return {"agent": "commande", "facts": {"order_id": numero, "trouvee": False},
                        "draft": (f"Je ne trouve pas de commande n° {numero} associée à votre compte. "
                                  "Pouvez-vous vérifier le numéro ?")}
        else:
            commande, plusieurs = choisir_commande(orders.list_orders(client))
            if plusieurs:
                liste = "\n".join(f"- n° {c.order_id}, passée le {_d(c.purchased_at)}" for c in plusieurs)
                return {"agent": "commande",
                        "facts": {"commandes_en_cours": [c.order_id for c in plusieurs]},
                        "draft": f"Vous avez plusieurs commandes en cours :\n{liste}\nDe laquelle s'agit-il ?"}
            if commande is None:
                return {"agent": "commande", "facts": {"commandes": 0},
                        "draft": "Je ne trouve aucune commande associée à votre compte."}

        suivi = orders.shipment_events(commande.order_id) if commande.status == "shipped" else []
        dernier = suivi[-1] if suivi else None
        infos = faits(commande, aujourd_hui)
        if dernier:
            infos["dernier_suivi"] = {"event": dernier.event, "event_at": dernier.event_at.isoformat(),
                                      "city": dernier.city, "state": dernier.state, "simulated": dernier.simulated}
        retour: SupportState = {
            "agent": "commande",
            "facts": infos,
            "draft": rediger_statut(commande, aujourd_hui, dernier),
            "key_points": points_cles(commande),
            "order_id": commande.order_id,
        }
        retard = commande.delay_days or 0
        if commande.is_stuck:
            retour |= {"needs_escalation": True,
                       "escalation_reason": "Commande bloquée depuis plus de 60 jours (colis probablement perdu)"}
        elif commande.is_late and commande.status != "delivered" and (
                retard > SEUIL_RETARD_ESCALADE_J or state.get("sentiment") == "negatif"):
            retour |= {"needs_escalation": True,
                       "escalation_reason": f"Commande non livrée avec {retard} jours de retard"}
        return retour

    return agent_commande

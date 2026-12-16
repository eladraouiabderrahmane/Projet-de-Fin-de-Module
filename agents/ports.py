"""Interfaces (ports) entre les agents et les données.

Les agents n'accèdent jamais directement aux bases : ils reçoivent des objets qui
respectent ces interfaces. Implémentations : PostgreSQL dans backend/repositories.py,
ChromaDB dans backend/base_connaissances.py ;
un adaptateur Odoo pourra être ajouté plus tard sans toucher aux agents.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class Order:
    """État d'une commande à la date courante (vue v_orders)."""

    order_id: str
    status: str  # created, approved, invoiced, processing, shipped, delivered, canceled, unavailable
    purchased_at: datetime
    approved_at: datetime | None
    delivered_carrier_at: datetime | None
    delivered_customer_at: datetime | None
    estimated_delivery_date: date
    delay_days: int | None  # > 0 : jours de retard ; <= 0 : à l'heure / jours restants
    is_late: bool | None
    is_stuck: bool | None


@dataclass(frozen=True)
class ShipmentEvent:
    """Étape du suivi d'un colis (vue v_shipment_events)."""

    event: str  # remis_transporteur, centre_tri, en_transit, centre_distribution, en_cours_livraison, livre
    event_at: datetime
    city: str | None
    state: str | None
    simulated: bool  # étape simulée par data/simuler_suivi.py (pas une donnée Olist)


class OrderRepository(Protocol):
    def today(self) -> date:
        """Date courante du support (simulée)."""

    def get_order(self, order_id: str, customer_unique_id: str) -> Order | None:
        """La commande si elle appartient à ce client, sinon None (pas de fuite d'information)."""

    def list_orders(self, customer_unique_id: str, limit: int = 5) -> list[Order]:
        """Commandes du client, de la plus récente à la plus ancienne."""

    def shipment_events(self, order_id: str) -> list[ShipmentEvent]:
        """Étapes du suivi visibles à la date courante, de la plus ancienne à la plus récente.
        À n'appeler qu'avec une commande déjà vérifiée comme appartenant au client."""


class TicketRepository(Protocol):
    def create_ticket(self, *, conversation_id: str | None, order_id: str | None,
                      priority: str, reason: str) -> str:
        """Crée un ticket pour le support humain et renvoie son identifiant."""


@dataclass(frozen=True)
class Passage:
    """Extrait retrouvé dans la base de connaissances (ChromaDB), avec sa source."""

    id: str
    texte: str
    source: dict  # métadonnées : type de document, produit, note...
    distance: float  # distance cosinus : plus elle est petite, plus le passage est proche


class KnowledgeBase(Protocol):
    def rechercher(self, collection: str, question: str, n: int = 5,
                   filtre: dict | None = None) -> list[Passage]:
        """Passages les plus proches de la question (recherche sémantique)."""


@dataclass(frozen=True)
class RefundRequest:
    """Demande de remboursement (table refund_requests). Seul un humain la valide ou la refuse."""

    id: str
    order_id: str
    status: str  # en_attente, valide, refuse
    amount: Decimal
    created_at: datetime


class ReturnRepository(Protocol):
    def policies(self) -> dict[str, int]:
        """Délai de retour en jours après la livraison, par motif (retractation, defaut)."""

    def order_amount(self, order_id: str) -> Decimal:
        """Montant payé pour la commande (articles + frais de port)."""

    def refund_requests(self, order_id: str) -> list[RefundRequest]:
        """Demandes déjà faites pour cette commande, de la plus récente à la plus ancienne."""

    def create_refund_request(self, *, order_id: str, conversation_id: str | None, ticket_id: str | None,
                              amount: Decimal, reason: str) -> str:
        """Enregistre une demande « en_attente ». Aucune méthode ne permet à un agent de la valider."""

"""Interfaces (ports) entre les agents et les données.

Les agents n'accèdent jamais directement à la base : ils reçoivent des objets qui
respectent ces interfaces. L'implémentation PostgreSQL est dans backend/repositories.py ;
un adaptateur Odoo pourra être ajouté plus tard sans toucher aux agents.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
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


class OrderRepository(Protocol):
    def today(self) -> date:
        """Date courante du support (simulée)."""

    def get_order(self, order_id: str, customer_unique_id: str) -> Order | None:
        """La commande si elle appartient à ce client, sinon None (pas de fuite d'information)."""

    def list_orders(self, customer_unique_id: str, limit: int = 5) -> list[Order]:
        """Commandes du client, de la plus récente à la plus ancienne."""


class TicketRepository(Protocol):
    def create_ticket(self, *, conversation_id: str | None, order_id: str | None,
                      priority: str, reason: str) -> str:
        """Crée un ticket pour le support humain et renvoie son identifiant."""

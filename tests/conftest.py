from __future__ import annotations

from datetime import date, datetime

import pytest

from agents.ports import Order

AUJOURD_HUI = date(2026, 12, 10)
CLIENT = "c" * 32
AUTRE_CLIENT = "d" * 32


def commande(order_id: str = "a" * 32, status: str = "shipped", delay_days: int | None = -5,
             is_stuck: bool = False, purchased: datetime = datetime(2026, 12, 1, 10, 0),
             carrier: datetime | None = datetime(2026, 12, 3, 9, 0),
             delivered: datetime | None = None, estimated: date = date(2026, 12, 15)) -> Order:
    return Order(order_id=order_id, status=status, purchased_at=purchased, approved_at=purchased,
                 delivered_carrier_at=carrier, delivered_customer_at=delivered,
                 estimated_delivery_date=estimated, delay_days=delay_days,
                 is_late=None if delay_days is None else delay_days > 0, is_stuck=is_stuck)


class FakeOrders:
    def __init__(self, commandes_par_client: dict[str, list[Order]], suivi: dict | None = None):
        self.data = commandes_par_client
        self.suivi = suivi or {}

    def today(self) -> date:
        return AUJOURD_HUI

    def get_order(self, order_id, customer_unique_id):
        return next((c for c in self.data.get(customer_unique_id, []) if c.order_id == order_id), None)

    def list_orders(self, customer_unique_id, limit=5):
        return sorted(self.data.get(customer_unique_id, []), key=lambda c: c.purchased_at, reverse=True)[:limit]

    def shipment_events(self, order_id):
        return self.suivi.get(order_id, [])


class FakeTickets:
    def __init__(self):
        self.crees: list[dict] = []

    def create_ticket(self, **kwargs) -> str:
        self.crees.append(kwargs)
        return f"{len(self.crees):08d}-0000-0000-0000-000000000000"


@pytest.fixture
def tickets():
    return FakeTickets()

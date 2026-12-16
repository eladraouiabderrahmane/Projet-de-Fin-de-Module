"""Adaptateurs PostgreSQL des interfaces définies dans agents/ports.py.

Toutes les requêtes sont paramétrées (jamais de SQL construit avec les entrées
utilisateur) et ne lisent que les vues v_* (état à la date courante).
"""

from __future__ import annotations

from datetime import date

from psycopg.rows import class_row, dict_row
from psycopg_pool import ConnectionPool

from agents.ports import Order, RefundRequest, ShipmentEvent

COLONNES_ORDER = """order_id, status, purchased_at, approved_at, delivered_carrier_at,
                    delivered_customer_at, estimated_delivery_date, delay_days, is_late, is_stuck"""


class PostgresOrderRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def today(self) -> date:
        with self.pool.connection() as conn:
            return conn.execute("SELECT support_now()::date").fetchone()[0]

    def get_order(self, order_id: str, customer_unique_id: str) -> Order | None:
        with self.pool.connection() as conn, conn.cursor(row_factory=class_row(Order)) as cur:
            cur.execute(f"SELECT {COLONNES_ORDER} FROM v_orders WHERE order_id = %s AND customer_unique_id = %s",
                        (order_id, customer_unique_id))
            return cur.fetchone()

    def list_orders(self, customer_unique_id: str, limit: int = 5) -> list[Order]:
        with self.pool.connection() as conn, conn.cursor(row_factory=class_row(Order)) as cur:
            cur.execute(f"SELECT {COLONNES_ORDER} FROM v_orders WHERE customer_unique_id = %s "
                        "ORDER BY purchased_at DESC LIMIT %s", (customer_unique_id, limit))
            return cur.fetchall()

    def shipment_events(self, order_id: str) -> list[ShipmentEvent]:
        with self.pool.connection() as conn, conn.cursor(row_factory=class_row(ShipmentEvent)) as cur:
            cur.execute("SELECT event, event_at, city, state, simulated FROM v_shipment_events "
                        "WHERE order_id = %s ORDER BY event_at", (order_id,))
            return cur.fetchall()


class PostgresTicketRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def create_ticket(self, *, conversation_id: str | None, order_id: str | None,
                      priority: str, reason: str) -> str:
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO tickets (conversation_id, order_id, priority, reason) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (conversation_id, order_id, priority, reason),
            ).fetchone()
            return str(row[0])


class PostgresReturnRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def policies(self) -> dict[str, int]:
        with self.pool.connection() as conn:
            return dict(conn.execute("SELECT motif, delai_jours FROM return_policies").fetchall())

    def order_amount(self, order_id: str):
        with self.pool.connection() as conn:
            return conn.execute("SELECT sum(price + freight_value) FROM order_items WHERE order_id = %s",
                                (order_id,)).fetchone()[0]

    def refund_requests(self, order_id: str) -> list[RefundRequest]:
        with self.pool.connection() as conn, conn.cursor(row_factory=class_row(RefundRequest)) as cur:
            cur.execute("SELECT id::text, order_id, status, amount, created_at FROM refund_requests "
                        "WHERE order_id = %s ORDER BY created_at DESC", (order_id,))
            return cur.fetchall()

    def create_refund_request(self, *, order_id, conversation_id, ticket_id, amount, reason) -> str:
        # le statut n'est jamais fourni : la valeur par défaut « en_attente » s'applique toujours
        with self.pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO refund_requests (order_id, conversation_id, ticket_id, amount, reason) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (order_id, conversation_id, ticket_id, amount, reason),
            ).fetchone()
            return str(row[0])


class ConversationRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def customer_exists(self, customer_unique_id: str) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM customers WHERE customer_unique_id = %s",
                                (customer_unique_id,)).fetchone() is not None

    def get_or_create(self, conversation_id: str | None, customer_unique_id: str) -> str:
        with self.pool.connection() as conn:
            if conversation_id:
                row = conn.execute("SELECT id FROM conversations WHERE id = %s AND customer_unique_id = %s",
                                   (conversation_id, customer_unique_id)).fetchone()
                if row:
                    return str(row[0])
            row = conn.execute("INSERT INTO conversations (customer_unique_id) VALUES (%s) RETURNING id",
                               (customer_unique_id,)).fetchone()
            return str(row[0])

    def save_exchange(self, conversation_id: str, state: dict) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, intent, language, urgency, sentiment) "
                "VALUES (%s, 'client', %s, %s, %s, %s, %s)",
                (conversation_id, state["message"], state.get("intent"), state.get("language"),
                 state.get("urgency"), state.get("sentiment")),
            )
            conn.execute(
                "INSERT INTO messages (conversation_id, role, agent, content) VALUES (%s, 'assistant', %s, %s)",
                (conversation_id, state.get("agent"), state.get("response", "")),
            )
            if state.get("escalated"):
                conn.execute("UPDATE conversations SET status = 'escaladee' WHERE id = %s", (conversation_id,))

    def demo_customers(self) -> list[dict]:
        """Un client par situation typique, pour tester le chat."""
        requete = """
            SELECT DISTINCT ON (cas) cas, customer_unique_id, order_id, status, delay_days
            FROM (
                SELECT CASE
                         WHEN status = 'shipped' AND is_stuck THEN 'colis bloqué'
                         WHEN status = 'shipped' AND is_late THEN 'en transit, en retard'
                         WHEN status = 'shipped' THEN 'en transit, dans les temps'
                         WHEN status IN ('processing', 'invoiced', 'approved', 'created') AND NOT is_stuck
                              THEN 'en préparation'
                         WHEN status = 'delivered' AND is_late THEN 'livrée en retard'
                         WHEN status = 'delivered' THEN 'livrée à temps'
                       END AS cas, *
                FROM v_orders
                WHERE customer_unique_id IN (
                    SELECT customer_unique_id FROM v_orders GROUP BY 1 HAVING count(*) = 1)
            ) t
            WHERE cas IS NOT NULL
            ORDER BY cas, purchased_at DESC
        """
        with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(requete).fetchall()

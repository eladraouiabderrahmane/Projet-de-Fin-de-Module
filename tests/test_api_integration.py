"""Tests de l'API sur la vraie base (docker compose up -d + python data/load_olist.py).

Ignorés automatiquement si PostgreSQL n'est pas joignable. Sans LLM ni Langfuse, pour être
rapides et déterministes.
"""

import os
from datetime import date

import psycopg
import pytest

pytestmark = pytest.mark.integration

os.environ.update({"LLM_ENABLED": "false", "LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""})

from backend.config import get_settings  # noqa: E402

get_settings.cache_clear()
try:
    with psycopg.connect(get_settings().dsn, connect_timeout=2) as _c:
        _c.execute("SELECT 1 FROM v_orders LIMIT 1")
except Exception as e:  # pragma: no cover
    pytest.skip(f"base indisponible : {e}", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def demo(client):
    return {d["cas"]: d for d in client.get("/demo/customers").json()}


def test_health(client):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["date_courante"] == "2026-12-10"


def test_chaque_situation_de_demo_existe(demo):
    assert {"en transit, dans les temps", "en transit, en retard", "colis bloqué",
            "livrée à temps", "livrée en retard", "en préparation"} <= demo.keys()


def test_ou_est_ma_commande_en_retard(client, demo):
    cas = demo["en transit, en retard"]
    r = client.post("/chat", json={"message": "Où est ma commande ?",
                                   "customer_unique_id": cas["customer_unique_id"]}).json()
    assert r["intent"] == "suivi_commande" and r["order_id"] == cas["order_id"]
    assert cas["order_id"] in r["response"] and "retard" in r["response"]


def test_colis_bloque_cree_un_ticket(client, demo):
    cas = demo["colis bloqué"]
    r = client.post("/chat", json={"message": "Toujours pas reçu mon colis",
                                   "customer_unique_id": cas["customer_unique_id"]}).json()
    assert r["escalated"] and r["ticket_id"]
    with psycopg.connect(get_settings().dsn) as conn:
        statut, priorite, commande = conn.execute(
            "SELECT status, priority, order_id FROM tickets WHERE id = %s", (r["ticket_id"],)).fetchone()
    assert (statut, priorite, commande) == ("ouvert", "haute", cas["order_id"])


def test_commande_d_un_autre_client_refusee(client, demo):
    autre = demo["livrée à temps"]
    cas = demo["en transit, en retard"]
    r = client.post("/chat", json={"message": f"Où est la commande {autre['order_id']} ?",
                                   "customer_unique_id": cas["customer_unique_id"]}).json()
    assert r["response"].startswith("Je ne trouve pas de commande")


def test_conversation_et_messages_enregistres(client, demo):
    cas = demo["livrée à temps"]
    r1 = client.post("/chat", json={"message": "Bonjour", "customer_unique_id": cas["customer_unique_id"]}).json()
    r2 = client.post("/chat", json={"message": "Où est ma commande ?", "conversation_id": r1["conversation_id"],
                                    "customer_unique_id": cas["customer_unique_id"]}).json()
    assert r1["conversation_id"] == r2["conversation_id"]
    with psycopg.connect(get_settings().dsn) as conn:
        n = conn.execute("SELECT count(*) FROM messages WHERE conversation_id = %s",
                         (r1["conversation_id"],)).fetchone()[0]
    assert n == 4  # 2 messages client + 2 réponses


def test_client_inconnu(client):
    assert client.post("/chat", json={"message": "Où est ma commande ?",
                                      "customer_unique_id": "0" * 32}).status_code == 404


def test_suivi_du_colis_en_transit_sans_etape_future(client, demo):
    from backend.repositories import PostgresOrderRepository

    cas = demo["en transit, dans les temps"]
    events = PostgresOrderRepository(client.app.state.pool).shipment_events(cas["order_id"])
    assert events and events[0].event == "remis_transporteur"
    assert all(e.event_at.date() <= date(2026, 12, 10) for e in events)
    assert "livre" not in [e.event for e in events]


def test_demande_de_retour_enregistree_en_attente_d_un_humain(client, demo):
    cas = demo["livrée à temps"]
    r = client.post("/chat", json={"message": "Le produit est arrivé cassé, je veux être remboursé",
                                   "customer_unique_id": cas["customer_unique_id"]}).json()
    assert r["intent"] == "retour_remboursement" and r["agent"] == "retours"
    with psycopg.connect(get_settings().dsn) as conn:
        demandes = conn.execute("SELECT status, decided_by, decided_at FROM refund_requests WHERE order_id = %s",
                                (r["order_id"],)).fetchall()
    # une seule demande même si le test est relancé, jamais décidée par l'agent
    assert demandes == [("en_attente", None, None)]

"""Suivi des colis : simulation des étapes (data/simuler_suivi.py) et réponse de l'agent Commande."""

import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from agents.commande import faire_agent_commande
from agents.ports import ShipmentEvent
from tests.conftest import CLIENT, FakeOrders, commande

pytest.importorskip("pandas")  # data/load_olist.py, importé par le script de simulation
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data"))
from simuler_suivi import simuler_commande  # noqa: E402

ORDRE = ["remis_transporteur", "centre_tri", "en_transit", "centre_distribution", "en_cours_livraison", "livre"]
REMISE, LIVRAISON = datetime(2026, 12, 1, 14, 0), datetime(2026, 12, 8, 16, 30)


def simuler(order_id="a" * 32, remise=REMISE, livraison=LIVRAISON):
    return simuler_commande(order_id, remise, livraison, date(2026, 12, 12),
                            "campinas", "SP", "niteroi", "RJ")


def test_colis_livre_toutes_les_etapes_dans_l_ordre():
    events = simuler()
    assert [e[1] for e in events] == ORDRE
    dates = [e[2] for e in events]
    assert dates == sorted(dates) and dates[0] == REMISE and dates[-1] == LIVRAISON


def test_seules_les_etapes_intermediaires_sont_simulees():
    simulees = {e[1]: e[5] for e in simuler()}
    assert simulees["remis_transporteur"] is False and simulees["livre"] is False
    assert all(simulees[e] for e in ORDRE[1:-1])


def test_graine_fixe_meme_resultat_a_chaque_execution():
    assert simuler() == simuler()
    assert simuler("b" * 32) != simuler()  # mais chaque commande a ses propres horaires


def test_livraison_tres_rapide_reste_dans_l_ordre():
    events = simuler(livraison=datetime(2026, 12, 1, 20, 0))
    dates = [e[2] for e in events]
    assert dates == sorted(dates)


def test_colis_jamais_livre_s_arrete_en_transit():
    events = simuler(livraison=None)
    assert [e[1] for e in events] == ["remis_transporteur", "centre_tri", "en_transit"]


def test_dates_olist_incoherentes_pas_de_simulation():
    events = simuler(livraison=datetime(2026, 11, 30))  # livrée avant la remise au transporteur
    assert all(not e[5] for e in events)


def test_l_agent_donne_la_derniere_etape_du_suivi():
    tri = ShipmentEvent("centre_tri", datetime(2026, 12, 4, 8, 0), "sao paulo", "SP", True)
    orders = FakeOrders({CLIENT: [commande()]}, suivi={"a" * 32: [tri]})
    etat = faire_agent_commande(orders)({"customer_unique_id": CLIENT})
    assert "centre de tri de Sao Paulo (SP)" in etat["draft"] and "04/12/2026" in etat["draft"]
    assert etat["facts"]["dernier_suivi"]["simulated"] is True

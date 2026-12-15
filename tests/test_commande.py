from datetime import date, datetime

from agents.commande import faire_agent_commande, points_cles, rediger_statut
from agents.guardrails import points_manquants
from tests.conftest import AUJOURD_HUI, AUTRE_CLIENT, CLIENT, FakeOrders, commande


def test_en_transit_dans_les_temps():
    texte = rediger_statut(commande(delay_days=-5), AUJOURD_HUI)
    assert "remise au transporteur le 03/12/2026" in texte
    assert "au plus tard le 15/12/2026, soit dans 5 jours" in texte


def test_en_transit_en_retard():
    c = commande(delay_days=37, estimated=date(2026, 11, 3), carrier=datetime(2026, 10, 14))
    texte = rediger_statut(c, AUJOURD_HUI)
    assert "devait être livrée au plus tard le 03/11/2026" in texte and "37 jours de retard" in texte


def test_livree_en_retard():
    c = commande(status="delivered", delay_days=3, delivered=datetime(2026, 12, 8), estimated=date(2026, 12, 5))
    texte = rediger_statut(c, AUJOURD_HUI)
    assert "livrée le 08/12/2026" in texte and "3 jours de retard" in texte


def test_livree_a_temps_et_singulier():
    c = commande(status="delivered", delay_days=-1, delivered=datetime(2026, 12, 4), estimated=date(2026, 12, 5))
    assert "dans les délais" in rediger_statut(c, AUJOURD_HUI)
    c1 = commande(delay_days=1, estimated=date(2026, 12, 9))
    assert "1 jour de retard" in rediger_statut(c1, AUJOURD_HUI)


def test_annulee():
    assert "annulée" in rediger_statut(commande(status="canceled", delay_days=None), AUJOURD_HUI)


def test_commande_d_un_autre_client_introuvable():
    c = commande()
    agent = faire_agent_commande(FakeOrders({AUTRE_CLIENT: [c]}))
    etat = agent({"customer_unique_id": CLIENT, "order_id": c.order_id})
    assert etat["draft"].startswith("Je ne trouve pas de commande")
    assert "status" not in etat["facts"]  # aucune information sur la commande d'un autre client


def test_sans_numero_prend_l_unique_commande_en_cours():
    en_cours = commande(order_id="1" * 32)
    livree = commande(order_id="2" * 32, status="delivered", delay_days=-2, delivered=datetime(2026, 11, 1),
                      purchased=datetime(2026, 10, 20))
    etat = faire_agent_commande(FakeOrders({CLIENT: [livree, en_cours]}))({"customer_unique_id": CLIENT})
    assert etat["order_id"] == "1" * 32


def test_sans_numero_plusieurs_en_cours_demande_laquelle():
    c1, c2 = commande(order_id="1" * 32), commande(order_id="2" * 32, purchased=datetime(2026, 12, 5))
    etat = faire_agent_commande(FakeOrders({CLIENT: [c1, c2]}))({"customer_unique_id": CLIENT})
    assert "plusieurs commandes en cours" in etat["draft"] and "1" * 32 in etat["draft"]


def test_escalade_si_bloquee_ou_gros_retard():
    agent = faire_agent_commande(FakeOrders({CLIENT: [commande(delay_days=200, is_stuck=True)]}))
    assert agent({"customer_unique_id": CLIENT})["needs_escalation"] is True
    agent = faire_agent_commande(FakeOrders({CLIENT: [commande(delay_days=8)]}))
    assert agent({"customer_unique_id": CLIENT})["needs_escalation"] is True


def test_petit_retard_escalade_seulement_si_client_mecontent():
    agent = faire_agent_commande(FakeOrders({CLIENT: [commande(delay_days=2)]}))
    assert not agent({"customer_unique_id": CLIENT, "sentiment": "neutre"}).get("needs_escalation")
    assert agent({"customer_unique_id": CLIENT, "sentiment": "negatif"})["needs_escalation"] is True


def test_la_reponse_factuelle_contient_ses_points_cles():
    for c in (commande(status="canceled", delay_days=None, carrier=None),
              commande(status="unavailable", delay_days=None, carrier=None),
              commande(delay_days=3, estimated=date(2026, 12, 7)),
              commande(status="delivered", delay_days=2, delivered=datetime(2026, 12, 9))):
        assert points_cles(c)
        assert points_manquants(rediger_statut(c, AUJOURD_HUI), points_cles(c)) == []

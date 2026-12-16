"""Simulation du suivi des colis (table shipment_events).

Usage (après data/load_olist.py) :
    python data/simuler_suivi.py

Olist ne donne que deux étapes réelles : la remise au transporteur et la livraison.
Le script les reprend (simulated = false) et ajoute des étapes intermédiaires
simulées (simulated = true) :

    remis_transporteur -> centre_tri -> en_transit -> centre_distribution
                       -> en_cours_livraison -> livre

- centre de tri : capitale de l'État du vendeur ; centre de distribution : capitale
  de l'État du client ; en cours de livraison : le jour de la livraison.
- colis jamais livré (statut final « shipped » ou annulé après expédition) : le suivi
  s'arrête après « en_transit » (colis probablement perdu).
- graine fixe et dérivée du numéro de commande : relancer le script donne exactement
  les mêmes événements.

Les événements postérieurs à la date courante sont masqués par la vue v_shipment_events.
"""

from __future__ import annotations

import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load_olist import SCHEMA, dsn, log  # noqa: E402

GRAINE = 42

CAPITALES = {
    "AC": "rio branco", "AL": "maceio", "AP": "macapa", "AM": "manaus", "BA": "salvador",
    "CE": "fortaleza", "DF": "brasilia", "ES": "vitoria", "GO": "goiania", "MA": "sao luis",
    "MT": "cuiaba", "MS": "campo grande", "MG": "belo horizonte", "PA": "belem", "PB": "joao pessoa",
    "PR": "curitiba", "PE": "recife", "PI": "teresina", "RJ": "rio de janeiro", "RN": "natal",
    "RS": "porto alegre", "RO": "porto velho", "RR": "boa vista", "SC": "florianopolis",
    "SP": "sao paulo", "SE": "aracaju", "TO": "palmas",
}


def simuler_commande(order_id: str, remise: datetime | None, livraison: datetime | None,
                     date_estimee, ville_vendeur: str | None, uf_vendeur: str | None,
                     ville_client: str, uf_client: str) -> list[tuple]:
    """Événements d'une commande : (order_id, event, event_at, city, state, simulated)."""
    events = []
    if remise is not None:
        events.append((order_id, "remis_transporteur", remise, ville_vendeur, uf_vendeur, False))

    # pas de simulation sans remise au transporteur, ou si les dates Olist sont incohérentes
    if remise is None or (livraison is not None and livraison <= remise):
        if livraison is not None:
            events.append((order_id, "livre", livraison, ville_client, uf_client, False))
        return events

    rng = random.Random(f"{GRAINE}:{order_id}")
    if livraison is not None:
        duree = livraison - remise  # les étapes simulées restent entre les deux dates réelles
    else:
        duree = max(datetime.combine(date_estimee, datetime.min.time()) - remise, timedelta(days=2))

    def a(fraction_min, fraction_max):
        return remise + duree * rng.uniform(fraction_min, fraction_max)

    if uf_vendeur:
        events.append((order_id, "centre_tri", a(0.05, 0.20), CAPITALES.get(uf_vendeur), uf_vendeur, True))
    events.append((order_id, "en_transit", a(0.25, 0.45), None, uf_client, True))

    if livraison is not None:
        distribution = a(0.55, 0.80)
        en_livraison = max(livraison - timedelta(hours=rng.uniform(1, 6)), distribution + timedelta(hours=1))
        if en_livraison < livraison:
            events.append((order_id, "centre_distribution", distribution, CAPITALES.get(uf_client), uf_client, True))
            events.append((order_id, "en_cours_livraison", en_livraison, ville_client, uf_client, True))
        events.append((order_id, "livre", livraison, ville_client, uf_client, False))
    return events


REQUETE = """
SELECT o.order_id, o.delivered_carrier_at, o.delivered_customer_at, o.estimated_delivery_date,
       s.city, s.state, o.shipping_city, o.shipping_state
FROM orders o
LEFT JOIN LATERAL (SELECT seller_id FROM order_items i WHERE i.order_id = o.order_id
                   ORDER BY order_item_id LIMIT 1) i ON true
LEFT JOIN sellers s USING (seller_id)
WHERE o.delivered_carrier_at IS NOT NULL OR o.delivered_customer_at IS NOT NULL
ORDER BY o.order_id
"""


def main() -> None:
    debut = time.perf_counter()
    try:
        conn = psycopg.connect(dsn())
    except psycopg.OperationalError as e:
        sys.exit(f"Connexion PostgreSQL impossible ({e}).\nLe conteneur est-il lancé ? docker compose up -d")

    with conn, conn.cursor() as cur:
        cur.execute(SCHEMA.read_text(encoding="utf-8"))  # crée la table et la vue si besoin
        cur.execute("SELECT count(*) FROM orders")
        if cur.fetchone()[0] == 0:
            sys.exit("Aucune commande en base : lancer d'abord python data/load_olist.py")

        cur.execute(REQUETE)
        commandes = cur.fetchall()
        events = [e for c in commandes for e in simuler_commande(*c)]
        log(f"{len(commandes):,} commandes expédiées -> {len(events):,} événements")

        cur.execute("TRUNCATE shipment_events")
        with cur.copy("COPY shipment_events (order_id, event, event_at, city, state, simulated) FROM STDIN") as cp:
            for e in events:
                cp.write_row(e)
        cur.execute(
            "INSERT INTO simulation_params (key, value, description) VALUES ('graine_suivi', %s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (str(GRAINE), "Graine de data/simuler_suivi.py (étapes du suivi des colis, simulated)"),
        )

        cur.execute("""
            SELECT event, count(*), count(*) FILTER (WHERE simulated)
            FROM v_shipment_events GROUP BY event ORDER BY min(event_at)
        """)
        log(f"\nÉvénements visibles à la date courante (vue v_shipment_events) :")
        log(f"  {'étape':<22}{'total':>9}{'simulés':>9}")
        for event, n, simules in cur.fetchall():
            log(f"  {event:<22}{n:>9,}{simules:>9,}")

    log(f"\nTerminé en {time.perf_counter() - debut:.0f} s.")


if __name__ == "__main__":
    main()

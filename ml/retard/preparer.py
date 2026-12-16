"""Variables pour la prédiction du retard de livraison.

Usage :  python -m ml.retard.preparer
Sortie : data/processed/retard/commandes.parquet (non versionné)

Cible : retard_j = date de livraison réelle - date estimée par Olist, en jours
(négatif = livrée en avance), comme delay_days dans v_orders.

Moment de la prédiction : la remise au transporteur. L'agent Commande s'en sert pour
les colis en transit, donc on n'utilise que ce qui est connu à ce moment-là (aucune
information sur la livraison elle-même).

Les dates sont les dates Olist d'origine (vue v_orders_original_dates) : le décalage
vers 2026 déplacerait la saisonnalité (Black Friday, fêtes...).

Découpage temporel (on prédit le futur à partir du passé) :
  train : achats avant le 01/01/2018 ; dev : 1er trimestre 2018 ; test : à partir du 01/04/2018.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "data"))
from load_olist import dsn  # noqa: E402

GEOLOCALISATION = RACINE / "data" / "raw" / "olist" / "olist_geolocation_dataset.csv"
SORTIE = RACINE / "data" / "processed" / "retard" / "commandes.parquet"
DEBUT_DEV, DEBUT_TEST = pd.Timestamp("2018-01-01"), pd.Timestamp("2018-04-01")

VARIABLES_NUMERIQUES = ["mois", "jour_semaine", "heure", "delai_approbation_h", "delai_remise_j", "delai_estime_j",
                        "marge_j", "distance_km", "meme_etat", "nb_articles", "nb_vendeurs", "prix_total",
                        "frais_port", "part_frais_port", "poids_total_g", "volume_cm3", "nb_versements"]
VARIABLES_CATEGORIELLES = ["etat_client", "etat_vendeur", "categorie", "type_paiement"]
CIBLE = "retard_j"

REQUETE = """
SELECT o.order_id,
       d.purchased_at, d.approved_at, d.delivered_carrier_at, d.delivered_customer_at, d.estimated_delivery_date,
       o.shipping_zip_code_prefix AS cep_client, o.shipping_state AS etat_client,
       i.cep_vendeur, i.etat_vendeur, i.nb_articles, i.nb_vendeurs, i.prix_total, i.frais_port,
       i.poids_total_g, i.volume_cm3, i.categorie,
       p.type_paiement, p.nb_versements
FROM orders o
JOIN v_orders_original_dates d USING (order_id)
JOIN LATERAL (
    SELECT count(*) AS nb_articles, count(DISTINCT it.seller_id) AS nb_vendeurs,
           sum(it.price) AS prix_total, sum(it.freight_value) AS frais_port,
           sum(pr.weight_g) AS poids_total_g, sum(pr.length_cm * pr.height_cm * pr.width_cm) AS volume_cm3,
           (array_agg(s.zip_code_prefix ORDER BY it.order_item_id))[1] AS cep_vendeur,
           (array_agg(s.state ORDER BY it.order_item_id))[1] AS etat_vendeur,
           (array_agg(coalesce(c.category_name_english, 'inconnue') ORDER BY it.price DESC))[1] AS categorie
    FROM order_items it
    JOIN sellers s USING (seller_id)
    JOIN products pr USING (product_id)
    LEFT JOIN product_categories c USING (category_name)
    WHERE it.order_id = o.order_id
) i ON i.nb_articles > 0
LEFT JOIN LATERAL (
    SELECT (array_agg(payment_type ORDER BY value DESC))[1] AS type_paiement, max(installments) AS nb_versements
    FROM payments pa WHERE pa.order_id = o.order_id
) p ON true
WHERE o.olist_final_status = 'delivered'
  AND d.delivered_customer_at IS NOT NULL AND d.delivered_carrier_at IS NOT NULL AND d.approved_at IS NOT NULL
  AND d.delivered_customer_at > d.delivered_carrier_at
"""


def haversine_km(lat1, lng1, lat2, lng2):
    lat1, lng1, lat2, lng2 = map(np.radians, (lat1, lng1, lat2, lng2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(a))


def coordonnees_par_cep() -> pd.DataFrame:
    """Latitude et longitude moyennes par préfixe de code postal (CEP), points hors du Brésil exclus."""
    geo = pd.read_csv(GEOLOCALISATION, dtype={"geolocation_zip_code_prefix": str})
    geo = geo[geo.geolocation_lat.between(-34, 6) & geo.geolocation_lng.between(-74, -34)]
    return geo.groupby("geolocation_zip_code_prefix")[["geolocation_lat", "geolocation_lng"]].mean()


def decouper(achats: pd.Series) -> pd.Series:
    return pd.Series(np.select([achats < DEBUT_DEV, achats < DEBUT_TEST], ["train", "dev"], "test"), index=achats.index)


def variables(df: pd.DataFrame, coords: pd.DataFrame) -> pd.DataFrame:
    jours = pd.Timedelta(days=1)
    estimee = pd.to_datetime(df.estimated_delivery_date)
    sortie = pd.DataFrame({
        "order_id": df.order_id,
        "achat": df.purchased_at,
        "mois": df.purchased_at.dt.month,
        "jour_semaine": df.purchased_at.dt.dayofweek,
        "heure": df.purchased_at.dt.hour,
        "delai_approbation_h": (df.approved_at - df.purchased_at) / pd.Timedelta(hours=1),
        "delai_remise_j": (df.delivered_carrier_at - df.purchased_at) / jours,
        "delai_estime_j": (estimee - df.purchased_at) / jours,
        "marge_j": (estimee - df.delivered_carrier_at) / jours,  # temps restant avant la date promise
        "etat_client": df.etat_client,
        "etat_vendeur": df.etat_vendeur,
        "meme_etat": (df.etat_client == df.etat_vendeur).astype(int),
        "nb_articles": df.nb_articles,
        "nb_vendeurs": df.nb_vendeurs,
        "prix_total": df.prix_total.astype(float),
        "frais_port": df.frais_port.astype(float),
        "poids_total_g": df.poids_total_g.astype(float),
        "volume_cm3": df.volume_cm3.astype(float),
        "categorie": df.categorie,
        "type_paiement": df.type_paiement.fillna("inconnu"),
        "nb_versements": df.nb_versements.fillna(1),
    })
    sortie["part_frais_port"] = sortie.frais_port / (sortie.prix_total + sortie.frais_port)
    client = coords.reindex(df.cep_client.str.strip()).to_numpy()
    vendeur = coords.reindex(df.cep_vendeur.str.strip()).to_numpy()
    sortie["distance_km"] = haversine_km(vendeur[:, 0], vendeur[:, 1], client[:, 0], client[:, 1])
    sortie[CIBLE] = (df.delivered_customer_at.dt.normalize() - estimee) / jours
    sortie["split"] = decouper(df.purchased_at)
    return sortie


def main() -> None:
    with psycopg.connect(dsn()) as conn:
        df = pd.DataFrame(conn.execute(REQUETE).fetchall(),
                          columns=[c.name for c in conn.execute(REQUETE + " LIMIT 0").description])
    for col in ("purchased_at", "approved_at", "delivered_carrier_at", "delivered_customer_at"):
        df[col] = pd.to_datetime(df[col])
    donnees = variables(df, coordonnees_par_cep())

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    donnees.to_parquet(SORTIE, index=False)
    print(f"{len(donnees):,} commandes livrées -> {SORTIE}")
    print(f"distance inconnue (CEP absent de la géolocalisation) : {donnees.distance_km.isna().mean():.1%}")
    print(donnees.groupby("split")[CIBLE].agg(commandes="size", retard_moyen="mean", en_retard=lambda r: (r > 0).mean())
          .reindex(["train", "dev", "test"]).round(3).to_string())


if __name__ == "__main__":
    main()

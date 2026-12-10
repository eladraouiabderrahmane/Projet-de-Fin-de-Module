"""Import du dataset Olist dans PostgreSQL.

Usage (après `docker compose up -d` et `python data/download.py`) :
    python data/load_olist.py            # crée le schéma et importe les données
    python data/load_olist.py --reset    # vide les tables Olist puis réimporte

Ce que fait le script :
  1. applique db/schema.sql (idempotent) ;
  2. lit les CSV de data/raw/olist/ ;
  3. décale toutes les dates de DATE_COURANTE - DATE_ANCRAGE_OLIST jours
     (le 22/08/2018 d'Olist devient le 10/12/2026, date courante du projet) ;
  4. regroupe les clients par customer_unique_id ;
  5. signale les incohérences de chaque commande dans orders.anomalies ;
  6. importe tout dans une seule transaction (tout ou rien) ;
  7. vérifie le nombre de lignes et affiche l'état des commandes à la date courante.

Les choix sont justifiés dans notebooks/01_olist_eda.ipynb.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "olist"
SCHEMA = ROOT / "db" / "schema.sql"

DATE_COURANTE = pd.Timestamp("2026-12-10")
DATE_ANCRAGE_OLIST = pd.Timestamp("2018-08-22")
DECALAGE = DATE_COURANTE - DATE_ANCRAGE_OLIST

# Catégories présentes dans les produits mais absentes du fichier de traduction Olist
TRADUCTIONS_AJOUTEES = {
    "pc_gamer": "pc_gamer",
    "portateis_cozinha_e_preparadores_de_alimentos": "portable_kitchen_food_preparers",
}

# Ordre d'import (respecte les clés étrangères) et ordre de vidage inverse
TABLES = ["product_categories", "customers", "sellers", "products",
          "orders", "order_items", "payments", "reviews"]


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# Connexion
# ---------------------------------------------------------------------------
def charger_env() -> None:
    """Lit le fichier .env à la racine (sans dépendance externe), sans écraser l'environnement."""
    env = ROOT / ".env"
    if env.exists():
        for ligne in env.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#") and "=" in ligne:
                cle, val = ligne.split("=", 1)
                os.environ.setdefault(cle.strip(), val.strip())


def dsn() -> str:
    charger_env()
    if url := os.environ.get("DATABASE_URL"):
        return url
    return (
        f"host={os.environ.get('POSTGRES_HOST', 'localhost')} "
        f"port={os.environ.get('POSTGRES_PORT', '5433')} "
        f"dbname={os.environ.get('POSTGRES_DB', 'support')} "
        f"user={os.environ.get('POSTGRES_USER', 'support')} "
        f"password={os.environ.get('POSTGRES_PASSWORD', 'support')}"
    )


# ---------------------------------------------------------------------------
# Lecture et transformation
# ---------------------------------------------------------------------------
def lire(nom: str) -> pd.DataFrame:
    # Tout en texte : préserve les zéros initiaux des codes postaux ("01151")
    return pd.read_csv(RAW / f"{nom}.csv", dtype=str, encoding="utf-8-sig")


def decaler(df: pd.DataFrame, colonnes: list[str]) -> None:
    for col in colonnes:
        df[col] = pd.to_datetime(df[col]) + DECALAGE


def preparer() -> dict[str, pd.DataFrame]:
    orders = lire("olist_orders_dataset")
    customers = lire("olist_customers_dataset")
    items = lire("olist_order_items_dataset")
    payments = lire("olist_order_payments_dataset")
    reviews = lire("olist_order_reviews_dataset")
    products = lire("olist_products_dataset")
    sellers = lire("olist_sellers_dataset")
    translation = lire("product_category_name_translation")

    # --- Catégories (+ traductions manquantes) -----------------------------
    categories = translation.rename(columns={
        "product_category_name": "category_name",
        "product_category_name_english": "category_name_english",
    }).assign(translation_added=False)
    manquantes = set(products["product_category_name"].dropna()) - set(categories["category_name"])
    inconnues = manquantes - TRADUCTIONS_AJOUTEES.keys()
    if inconnues:
        sys.exit(f"Catégories sans traduction : {sorted(inconnues)} -> compléter TRADUCTIONS_AJOUTEES")
    ajout = pd.DataFrame({
        "category_name": sorted(manquantes),
        "category_name_english": [TRADUCTIONS_AJOUTEES[c] for c in sorted(manquantes)],
        "translation_added": True,
    })
    categories = pd.concat([categories, ajout], ignore_index=True)

    # --- Commandes ---------------------------------------------------------
    dates = ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
             "order_delivered_customer_date", "order_estimated_delivery_date"]
    decaler(orders, dates)
    orders = orders.merge(customers, on="customer_id", how="left", validate="one_to_one")

    livree = orders["order_status"] == "delivered"
    sans_article = ~orders["order_id"].isin(items["order_id"])
    regles = {
        "delivered_sans_date_livraison": livree & orders["order_delivered_customer_date"].isna(),
        "date_livraison_mais_statut_annule": orders["order_delivered_customer_date"].notna() & ~livree,
        "delivered_sans_approbation": livree & orders["order_approved_at"].isna(),
        "livree_avant_remise_transporteur":
            orders["order_delivered_customer_date"] < orders["order_delivered_carrier_date"],
        "remise_transporteur_avant_approbation":
            orders["order_delivered_carrier_date"] < orders["order_approved_at"],
        "sans_article": sans_article,
    }
    anomalies = pd.DataFrame(regles)
    orders["anomalies"] = [
        [nom for nom, present in ligne.items() if present] for ligne in anomalies.to_dict("records")
    ]

    # --- Clients : un par personne, adresse de sa commande la plus récente --
    clients = (orders.sort_values("order_purchase_timestamp")
               .drop_duplicates("customer_unique_id", keep="last")
               [["customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"]]
               .rename(columns=lambda c: c.replace("customer_", "") if c != "customer_unique_id" else c))

    orders_out = pd.DataFrame({
        "order_id": orders["order_id"],
        "customer_unique_id": orders["customer_unique_id"],
        "olist_customer_id": orders["customer_id"],
        "olist_final_status": orders["order_status"],
        "purchased_at": orders["order_purchase_timestamp"],
        "approved_at": orders["order_approved_at"],
        "delivered_carrier_at": orders["order_delivered_carrier_date"],
        "delivered_customer_at": orders["order_delivered_customer_date"],
        "estimated_delivery_date": orders["order_estimated_delivery_date"].dt.date,
        "shipping_zip_code_prefix": orders["customer_zip_code_prefix"],
        "shipping_city": orders["customer_city"],
        "shipping_state": orders["customer_state"],
        "anomalies": orders["anomalies"],
    })

    # --- Vendeurs, produits ------------------------------------------------
    sellers = sellers.rename(columns=lambda c: c.replace("seller_", "") if c != "seller_id" else c)
    products = products.rename(columns={
        "product_category_name": "category_name",
        "product_name_lenght": "name_length",            # faute d'orthographe dans Olist
        "product_description_lenght": "description_length",
        "product_photos_qty": "photos_qty",
        "product_weight_g": "weight_g",
        "product_length_cm": "length_cm",
        "product_height_cm": "height_cm",
        "product_width_cm": "width_cm",
    })
    for col in ["name_length", "description_length", "photos_qty",
                "weight_g", "length_cm", "height_cm", "width_cm"]:
        products[col] = pd.to_numeric(products[col]).astype("Int64")

    # --- Articles, paiements, avis -----------------------------------------
    decaler(items, ["shipping_limit_date"])
    items = items.rename(columns={"shipping_limit_date": "shipping_limit_at"})

    payments = payments.rename(columns={
        "payment_installments": "installments", "payment_value": "value"})

    decaler(reviews, ["review_creation_date", "review_answer_timestamp"])
    reviews = reviews.rename(columns={
        "review_score": "score",
        "review_comment_title": "comment_title",
        "review_comment_message": "comment_message",
        "review_creation_date": "created_at",
        "review_answer_timestamp": "answered_at",
    })

    return {
        "product_categories": categories,
        "customers": clients,
        "sellers": sellers,
        "products": products,
        "orders": orders_out,
        "order_items": items,
        "payments": payments,
        "reviews": reviews,
    }


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
def copier(cur: psycopg.Cursor, table: str, df: pd.DataFrame) -> None:
    colonnes = list(df.columns)
    lignes = df.astype(object).where(df.notna(), None).itertuples(index=False, name=None)
    with cur.copy(f"COPY {table} ({', '.join(colonnes)}) FROM STDIN") as cp:
        for ligne in lignes:
            cp.write_row(ligne)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true",
                        help="vider les tables Olist avant l'import (vide aussi les tables du support qui en dépendent)")
    args = parser.parse_args()

    if not RAW.exists():
        sys.exit(f"{RAW} introuvable : lancer d'abord python data/download.py")

    debut = time.perf_counter()
    log(f"Lecture et préparation des CSV (décalage des dates : {DECALAGE.days} jours)...")
    donnees = preparer()

    try:
        conn = psycopg.connect(dsn())
    except psycopg.OperationalError as e:
        sys.exit(f"Connexion PostgreSQL impossible ({e}).\nLe conteneur est-il lancé ? docker compose up -d")

    with conn, conn.cursor() as cur:
        log("Application du schéma (db/schema.sql)...")
        cur.execute(SCHEMA.read_text(encoding="utf-8"))

        cur.execute("SELECT count(*) FROM orders")
        if cur.fetchone()[0] > 0:
            if not args.reset:
                sys.exit("Les données Olist sont déjà importées. Relancer avec --reset pour réimporter.")
            log("--reset : vidage des tables Olist et des tables du support qui en dépendent...")
            cur.execute(f"TRUNCATE {', '.join(TABLES)}, simulation_params CASCADE")

        cur.executemany(
            "INSERT INTO simulation_params (key, value, description) VALUES (%s, %s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, description = EXCLUDED.description",
            [
                ("date_courante", f"{DATE_COURANTE:%Y-%m-%d %H:%M:%S}", "« Maintenant » pour le support client (simulated)"),
                ("date_ancrage_olist", f"{DATE_ANCRAGE_OLIST:%Y-%m-%d}", "Date Olist d'origine qui correspond à la date courante"),
                ("decalage_jours", str(DECALAGE.days), "Décalage ajouté à toutes les dates Olist (simulated)"),
            ],
        )

        for table in TABLES:
            t0 = time.perf_counter()
            copier(cur, table, donnees[table])
            log(f"  {table:<20} {len(donnees[table]):>8,} lignes  ({time.perf_counter() - t0:.1f} s)")

        # --- Vérifications --------------------------------------------------
        log("\nVérification des volumes...")
        erreurs = []
        for table in TABLES:
            cur.execute(f"SELECT count(*) FROM {table}")
            n = cur.fetchone()[0]
            if n != len(donnees[table]):
                erreurs.append(f"{table} : {n} en base, {len(donnees[table])} attendues")
        if erreurs:
            raise RuntimeError("Import incomplet : " + " ; ".join(erreurs))  # annule la transaction
        log("  OK : toutes les lignes sont en base")

        cur.execute("SELECT support_now()")
        log(f"\nÉtat des commandes au {cur.fetchone()[0]:%d/%m/%Y} (vue v_orders) :")
        cur.execute("""
            SELECT status, count(*) AS commandes,
                   count(*) FILTER (WHERE is_late) AS en_retard,
                   count(*) FILTER (WHERE is_stuck) AS bloquees
            FROM v_orders GROUP BY status ORDER BY commandes DESC
        """)
        log(f"  {'statut':<12}{'commandes':>10}{'en retard':>11}{'bloquées':>10}")
        for statut, n, retard, bloquees in cur.fetchall():
            log(f"  {statut:<12}{n:>10,}{retard:>11,}{bloquees:>10,}")
        cur.execute("SELECT count(*) FROM orders WHERE purchased_at > support_now()")
        log(f"  commandes futures masquées : {cur.fetchone()[0]:,}")

    log(f"\nImport terminé en {time.perf_counter() - debut:.0f} s.")


if __name__ == "__main__":
    main()

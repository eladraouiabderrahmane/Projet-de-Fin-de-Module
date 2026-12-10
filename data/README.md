

## Prérequis Kaggle

Olist et Twitter sont sur Kaggle. Il faut un token : *Kaggle → Settings → API → Create New Token*, puis le placer dans `~/.kaggle/` (ou définir `KAGGLE_API_TOKEN`). Ne jamais le commiter.

## Sources

| Dossier | Dataset | Source | Licence | Usage |
|---|---|---|---|---|
| `raw/olist/` | Brazilian E-Commerce Public Dataset by Olist (~100 000 commandes, 2016–2018) | [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) | CC BY-NC-SA 4.0 | Source de vérité : commandes, livraisons, avis |
| `raw/abcd/` | ABCD – Action-Based Conversations Dataset (ASAPP, NAACL 2021) | [GitHub](https://github.com/asappresearch/abcd) | MIT | Intentions, règles métier (`kb.json`, `guidelines.json`), évaluation |
| `raw/twitter/` | Customer Support on Twitter | [Kaggle](https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter) | CC BY-NC-SA 4.0 | Ton réel des réclamations, tests urgence / sentiment |
| `raw/amazon/` | Amazon Reviews 2023 – catégories `All_Beauty`, `Health_and_Personal_Care`, `Appliances` (avis + métadonnées) | [McAuley Lab](https://amazon-reviews-2023.github.io/) | Usage académique | Noms, descriptions et avis produits |

Les catégories Amazon ont été choisies parce qu'elles correspondent aux principales catégories Olist (`beleza_saude`, `eletroportateis`, `utilidades_domesticas`) et restent légères. Pour en changer, modifier `AMAZON_CATEGORIES` dans [`download.py`](download.py).

## Import d'Olist dans PostgreSQL

```bash
pip install -r requirements.txt
docker compose up -d              # PostgreSQL (pgvector) sur le port 5433, Redis sur 6379
python data/download.py
python data/load_olist.py         # --reset pour réimporter
```

Le schéma est dans [`db/schema.sql`](../db/schema.sql). Les choix d'import viennent de [`notebooks/01_olist_eda.ipynb`](../notebooks/01_olist_eda.ipynb) :

- **Date courante du projet : 10/12/2026.** Toutes les dates Olist sont décalées de 3 032 jours (le 22/08/2018 devient le 10/12/2026). Les paramètres sont dans la table `simulation_params` ; la fonction SQL `support_now()` renvoie la date courante.
- **Les agents lisent les vues, pas les tables.** `v_orders` donne l'état de chaque commande au 10/12/2026 (statut, retard `delay_days`, `is_late`, `is_stuck`) et masque tout ce qui est postérieur. `v_reviews` fait de même pour les avis.
- **Dates d'origine** (2016–2018) pour le modèle de prédiction du retard : vue `v_orders_original_dates`.
- **Client = `customer_unique_id`.** Le `customer_id` d'Olist (un par commande) est gardé dans `orders.olist_customer_id`.
- **Incohérences** : signalées par commande dans `orders.anomalies`, sans supprimer de ligne.
- **Remboursements** : la base refuse toute décision (`valide` / `refuse`) qui ne porte pas le nom de l'humain qui l'a prise.

Connexion : `localhost:5433`, base / utilisateur / mot de passe `support` (modifiable via `.env`, voir `.env.example`).



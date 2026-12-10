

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



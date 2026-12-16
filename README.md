# Support client e-commerce multi-agents

Système multi-agents (LangGraph) qui répond aux demandes simples des clients d'une boutique en ligne et passe la main à un humain dès que c'est sensible. Données : dataset Olist (~100 000 commandes réelles).

Documentation : [`docs/architecture.md`](docs/architecture.md), [`docs/suivi/`](docs/suivi/), [`data/README.md`](data/README.md).

## Démarrage

Prérequis : Docker Desktop, Python 3.11+, [Ollama](https://ollama.com) avec le modèle `qwen2.5:3b` et le modèle d'embeddings `bge-m3` (`ollama pull qwen2.5:3b`, `ollama pull bge-m3`), un token Kaggle (voir `data/README.md`).

```bash
pip install -r requirements.txt -r backend/requirements.txt
docker compose up -d                 # PostgreSQL (5433), ChromaDB (8001), Redis (6379), API (8000)
python data/download.py              # ~1,2 Go, une seule fois
python data/load_olist.py            # import dans PostgreSQL (~15 s)
python data/simuler_suivi.py         # étapes simulées du suivi des colis (~15 s)
docker compose restart api
```

- API et documentation interactive : <http://localhost:8000/docs>
- Clients de démonstration (un par situation : en transit, en retard, bloqué, livré...) : <http://localhost:8000/demo/customers>

Exemple :

```bash
curl -X POST localhost:8000/chat -H "Content-Type: application/json" \
  -d '{"message": "Où est ma commande ?", "customer_unique_id": "<id pris dans /demo/customers>"}'
```

### Traçage avec Langfuse (optionnel, ~3 Go de RAM)

```bash
docker compose --profile observabilite up -d
docker compose restart api
```

Interface : <http://localhost:3000> (compte `admin@example.com` / `admin12345` en local). Chaque réponse de `/chat` contient alors `trace_url`.

### Suivi des expériences avec MLflow (optionnel)

```bash
pip install -r ml/requirements.txt
docker compose --profile ml up -d    # interface : http://localhost:5001
```

Les scripts d'entraînement de `ml/` passent par `ml/suivi.py` : ils envoient leurs runs au serveur MLflow s'il tourne, sinon ils les enregistrent en local dans `mlruns/` (`mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db` pour les consulter).

## Bases de données

- **PostgreSQL** : source de vérité (commandes, clients, avis, tickets, remboursements). Les agents la lisent par des requêtes SQL paramétrées : le statut d'une commande doit être exact.
- **ChromaDB** : base vectorielle pour les agents qui font du RAG (avis et fiches produits Amazon, règles de retour, FAQ). Les embeddings sont calculés par Ollama avec `bge-m3`, un modèle multilingue : une question en français retrouve un avis écrit en anglais. Accès : `backend/base_connaissances.py`.

## Fonctionnement

```
message -> Triage -> Commande -> Rédaction (LLM) -> Qualité -> réponse
                  -> Escalade (ticket pour un humain)     |
                  -> Clarification / Blocage              +-> 2 rejets -> Escalade
```

- **Triage** : intention, langue (fr/en/pt), urgence, sentiment, numéro de commande, détection des injections de prompt. Règles pour l'instant ; le classifieur entraîné sur ABCD les remplacera.
- **Commande** : lit la vue `v_orders` (état au 10/12/2026, date courante du projet) et construit une réponse factuelle. Un client ne voit que ses propres commandes.
- **Rédaction** : le LLM local reformule cette réponse dans la langue du client, sans pouvoir y ajouter de faits.
- **Qualité** : rejette toute reformulation qui ajoute ou retire une date, un numéro ou un nombre ; masque les données personnelles. Au bout de deux rejets : escalade.
- **Escalade** : crée un ticket (colis bloqué, gros retard, client mécontent, demande d'un conseiller, agents pas encore disponibles).

- **Retours & Remboursement** : vérifie l'éligibilité avec les règles de retour (table `return_policies`, simulées d'après le Code de défense du consommateur brésilien : 7 jours pour un changement d'avis, 90 jours pour un produit défectueux), puis enregistre une demande « en attente » et un ticket. Il ne rembourse jamais : seul un conseiller valide ou refuse (contrainte SQL).

Les agents Produit/FAQ et Analyste ne sont pas encore développés : leurs demandes partent vers l'escalade.

## Tests

```bash
python -m pytest              # tests unitaires + tests d'intégration (si la base est lancée)
```

## Organisation du dépôt

```
agents/      graphe LangGraph et agents (aucun accès direct à la base : interfaces dans agents/ports.py)
backend/     API FastAPI, adaptateurs PostgreSQL et ChromaDB, traçage Langfuse
data/        téléchargement et import des données (données brutes non versionnées)
db/          schéma SQL
ml/          entraînement des modèles, suivi MLflow
notebooks/   analyses exploratoires
tests/       tests pytest
docs/        architecture, fiches de suivi
```

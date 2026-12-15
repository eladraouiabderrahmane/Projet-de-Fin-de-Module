# Avancement par rapport au cahier des charges

État au 15/12/2026, dernier commit `330024d`. Comparaison point par point avec `docs/cahier de charge.docx`.

Légende :
- `[x]` fait
- `[ ]` non fait
- `[ ] (partiel)` commencé mais incomplet

---

## 2. Utilisateurs

- [ ] (partiel) **Client : chat web** pour suivre une commande, comprendre un retard, demander un retour
  - Fait : suivi et retard par l'API `POST /chat`
  - Manque : l'interface web ; la demande de retour est seulement escaladée vers un humain
- [ ] (partiel) **Agent support : tableau de bord des tickets** escaladés, valider ou refuser les remboursements
  - Fait : les tickets sont créés en base (table `tickets`) et la table `refund_requests` existe
  - Manque : le tableau de bord et le circuit de validation
- [ ] **Manager : espace « Analyse »** pour poser des questions en langage naturel
- [ ] (partiel) **Admin : déploiement, traces, réentraînement**
  - Fait : déploiement avec Docker Compose ; Langfuse est configuré
  - Manque : Langfuse n'est pas vérifié en fonctionnement réel ; pas de réentraînement, faute de modèles
- [x] **Un client ne voit que ses propres commandes**
  - Requêtes filtrées par `customer_unique_id`, vérifié par le cas de test 9
  - L'authentification est simulée : l'identifiant du client est envoyé dans la requête
- [ ] **Seul le manager a accès aux analyses** (pas de rôles, pas d'espace Analyse)

## 3. Les agents

| Agent | État | Détail |
|---|---|---|
| Triage (ML + règles) | `[ ] (partiel)` | Règles : intention, langue (fr/en/pt), urgence, sentiment. **Pas de partie ML** |
| Orchestrateur (LangGraph) | `[ ] (partiel)` | Graphe LangGraph avec routage conditionnel. Un seul agent métier par demande : pas d'enchaînement de plusieurs agents, pas d'agrégation, pas de limite explicite de 5 appels |
| Commande | `[x]` | Statut et calcul du retard par SQL paramétré (vue `v_orders`) |
| Retours & Remboursement | `[ ]` | Absent. Seule la contrainte SQL existe : un remboursement ne peut pas être validé sans décideur humain |
| Produit / FAQ (RAG) | `[ ]` | Absent. L'extension `pgvector` est créée mais il n'y a ni embeddings ni sources |
| Escalade | `[x]` | Ticket avec priorité (critique / haute / normale / basse), message de transfert en fr/en/pt |
| Analyste | `[ ]` | Absent |
| Qualité / Guardrails | `[x]` | Vérifie les dates, numéros de commande et nombres ; masque les données personnelles (e-mail, CPF, carte, téléphone) ; bloque les injections de prompt |

- [x] Flux message → Triage → (Orchestrateur) → agent → Qualité → réponse
- [x] Si le contrôle qualité échoue deux fois, on escalade (`MAX_TENTATIVES = 2`)

## 4. Données

- [x] **Olist comme source de vérité**, importé dans PostgreSQL (99 441 commandes)
- [ ] (partiel) **Amazon Reviews 2023, 2 à 3 catégories**
  - Fait : 3 catégories téléchargées (All_Beauty, Health_and_Personal_Care, Appliances)
  - Manque : pas importées en base, pas reliées aux produits
- [ ] (partiel) **ABCD : intentions de support**. Téléchargé, pas encore utilisé
- [ ] (partiel) **Twitter Support : tests**. Téléchargé, pas encore utilisé
- [x] **Date courante fictive simulée** : le 10/12/2026, avec un décalage de 3 032 jours (`simulation_params`, `support_now()`)
- [ ] **Suivi de colis simulé** (aucun événement de transport)
- [ ] **Règles de retour simulées**
- [ ] (partiel) **Simulation par script avec graine fixe et marquée `simulated`**
  - Fait : le décalage est documenté dans `simulation_params`
  - Manque : pas de marquage `simulated` sur les données ; pas de génération aléatoire à ce stade
- [ ] (partiel) **Usage académique uniquement** : mentionné pour Amazon dans `data/README.md`, à généraliser à toutes les sources
- [x] Analyse exploratoire d'Olist (`notebooks/01_olist_eda.ipynb`)
- [ ] Analyse exploratoire d'ABCD, Twitter et Amazon

## 5. Volet data science

- [ ] Classifieur d'intentions : TF-IDF + régression logistique contre DistilBERT
- [ ] Segmentation clients : K-Means contre hiérarchique
- [ ] Prédiction du retard : régression linéaire, Random Forest, Gradient Boosting
- [ ] Comparaison de chaque modèle à une baseline
- [ ] Suivi des expériences avec MLflow
- [ ] Comparaison du classifieur avec un LLM en zero / few-shot (qualité, latence, coût)

## 6. Stack technique

| Élément | État | Détail |
|---|---|---|
| Next.js | `[ ]` | Pas d'interface |
| FastAPI | `[x]` | `/health`, `/chat`, `/demo/customers` |
| LangGraph | `[x]` | |
| PostgreSQL + pgvector | `[ ] (partiel)` | PostgreSQL utilisé ; extension pgvector créée mais pas utilisée |
| Redis | `[ ] (partiel)` | Conteneur lancé, pas utilisé par le code |
| scikit-learn / Hugging Face | `[ ]` | |
| Langfuse | `[ ] (partiel)` | Intégré dans le code, en option ; jamais vérifié en fonctionnement réel |
| Ragas | `[ ]` | |
| pytest | `[x]` | 55 tests (48 unitaires + 7 d'intégration) |
| Docker Compose, lancement en une commande | `[ ] (partiel)` | Base, Redis et API en une commande ; le LLM (Ollama) tourne hors de Compose, sur la machine hôte |

Ajouts hors cahier des charges : LLM local Ollama (qwen2.5:3b), CI GitHub Actions (tests et build Docker), script d'évaluation sur 20 cas.

## 7. Objectifs à atteindre

| Objectif | Cible | Mesuré | État |
|---|---|---|---|
| F1 intentions | ≥ 0,85 | 0,907 | `[ ] (partiel)` : mesuré sur 18 cas avec les règles, pas sur un jeu de test ABCD |
| Résolution automatique | ≥ 60 % | 65 % (13 / 20) | `[x]` sur notre jeu de 20 cas |
| Fidélité RAG | ≥ 0,85 | — | `[ ]` : pas de RAG ni de Ragas |
| Réponses analytiques exactes | ≥ 90 % | — | `[ ]` : pas d'agent Analyste |
| MAE du retard | 15 % sous la baseline | — | `[ ]` : pas de modèle |
| Temps de réponse p95, demande simple | < 8 s | 3,44 s | `[x]` |
| Temps de réponse p95, demande analytique | < 15 s | — | `[ ]` |
| Remboursements validés par un humain | 100 % | garanti par contrainte SQL | `[ ] (partiel)` : l'agent Retours n'existe pas encore |
| Données personnelles exposées | 0 | 0 sur les 20 cas | `[ ] (partiel)` : masquage actif et cas 14 réussi ; pas de mesure à grande échelle |

## Sécurité

- [ ] **Authentification par rôle** : simulée (le client passe son identifiant), aucun rôle client / support / manager / admin
- [x] **SQL paramétré uniquement** (dépôts `backend/repositories.py`)
- [x] **Secrets hors du dépôt** : `.env` ignoré par Git, `.env.example` fourni. Les clés Langfuse par défaut de `config.py` sont des clés de développement local

---

## Bilan

| Partie | Avancement |
|---|---|
| Agents (8) | 3 faits, 2 partiels, 3 absents |
| Utilisateurs (4 profils) | client partiel (API seulement), les 3 autres non faits |
| Données | Olist complet ; les 3 autres sources téléchargées mais non utilisées |
| Data science (3 modèles + MLflow) | rien de commencé |
| Objectifs chiffrés (9) | 2 atteints, 3 partiels, 4 non mesurables pour l'instant |

Ce qui reste, dans l'ordre :
1. Data science : 3 modèles et MLflow
2. Agents Retours, FAQ / RAG et Analyste
3. Interface Next.js et rôles
4. Ragas
5. Redis

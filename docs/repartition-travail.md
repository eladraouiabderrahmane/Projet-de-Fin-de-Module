# Répartition du travail et suivi des tâches

Suite du projet à partir du 15/12/2026, d'après le cahier des charges
(`docs/cahier de charge.docx`) et l'état des lieux
(`docs/avancement-vs-cahier-des-charges.md`).

## Principe de la répartition

Chaque membre a un modèle de machine learning, au moins un agent IA et un écran
de l'interface.

| Membre | Modèle (data science) | Agent IA / LLM | Écran (Next.js) |
|---|---|---|---|
| Koukham Anas | Prédiction du retard de livraison | Agent Analyste, Langfuse | Espace manager « Analyse » |
| Azridou Mosàb | Embeddings du RAG (ChromaDB), Ragas | Agents Retours et Produit / FAQ | Espace support |
| El Adraoui Abderrahmane | Classifieur d'intentions, segmentation clients | Triage avec le classifieur, orchestrateur | Chat client |

## Décision : ChromaDB

Demande de l'enseignant : utiliser une base orientée IA comme ChromaDB.

- **ChromaDB** remplace pgvector pour la recherche sémantique : avis et produits
  Amazon, règles de retour et FAQ, exemples d'intentions ABCD.
- **PostgreSQL** reste la source de vérité pour les commandes, clients, tickets et
  remboursements. Le statut d'une commande doit être exact, pas « proche ».

## Règles de travail

1. Une branche par tâche.
2. Avant chaque commit : tests (`python -m pytest`), plus la vérification propre à
   la tâche, notée dans le journal ci-dessous.
3. Fusion dans `main` seulement quand les tests passent.
4. Chaque membre ajoute ses cas dans `eval/cas_test.jsonl` et écrit sa partie du
   compte rendu.

## Plan des commits

État : `à faire`, `en cours`, `fait` (avec l'identifiant du commit).

### Phase 1 : fondations et premiers modèles

| # | Auteur | Branche | Commit | État |
|---|---|---|---|---|
| 1 | Abderrahmane | `docs/plan-s3` | Plan de travail et répartition des tâches | fait (`9f48139`) |
| 2 | Abderrahmane | `ml/mlflow` | Serveur MLflow dans Docker Compose | fait (`23f1d6e`) |
| 3 | Mosàb | `fix/cas-10-17` | Correction des cas 10 et 17 : annulation et phrases clés | fait (`c0e569d`) |
| 4 | Mosàb | `rag/chromadb` | ChromaDB à la place de pgvector | fait (`bbc954d`) |
| 5 | Anas | `data/suivi-colis` | Simulation du suivi des colis (graine fixe) | fait (`e4b3b55`) |
| 6 | Abderrahmane | `ml/intentions` | Préparation des données ABCD pour les intentions | fait (`2f4a708`) |
| 7 | Abderrahmane | `ml/intentions` | Classifieur d'intentions : TF-IDF + régression logistique | fait (`8d96fee`) |
| 8 | Abderrahmane | `ml/intentions` | Classifieur d'intentions : DistilBERT | fait (`c4cfe83`) |
| 9 | Abderrahmane | `ml/intentions` | Comparaison avec le LLM en zero-shot et few-shot | fait (`ae0bc26`) |
| 10 | Anas | `ml/retard` | Prédiction du retard : préparation des variables | fait (`cf16438`) |
| 11 | Anas | `ml/retard` | Prédiction du retard : comparaison des modèles | fait (`fa1fe9e`) |
| 12 | Mosàb | `agents/retours` | Règles de retour simulées et agent Retours | fait |

### Phase 2 : RAG, segmentation, agent Analyste

| # | Auteur | Branche | Commit | État |
|---|---|---|---|---|
| 13 | Mosàb | `rag/indexation` | Indexation des avis Amazon et des règles dans ChromaDB | à faire |
| 14 | Mosàb | `agents/faq` | Agent Produit / FAQ avec sources citées | à faire |
| 15 | Mosàb | `eval/ragas` | Évaluation du RAG avec Ragas | à faire |
| 16 | Abderrahmane | `ml/segmentation` | Segmentation clients : K-Means et hiérarchique | à faire |
| 17 | Abderrahmane | `agents/triage-ml` | Classifieur intégré au Triage (règles en secours) | à faire |
| 18 | Anas | `agents/analyste` | Agent Analyste avec outils prédéfinis | à faire |
| 19 | Anas | `agents/commande-prediction` | Date de livraison prédite dans l'agent Commande | à faire |
| 20 | Anas | `obs/langfuse` | Vérification de Langfuse et traces des agents | à faire |

### Phase 3 : orchestration et interface

| # | Auteur | Branche | Commit | État |
|---|---|---|---|---|
| 21 | Abderrahmane | `agents/orchestrateur` | Orchestrateur multi-agents (5 appels max) | à faire |
| 22 | Anas | `api/roles` | Authentification par rôle | à faire |
| 23 | Anas | `front/squelette` | Interface Next.js : squelette et connexion | à faire |
| 24 | Anas | `infra/compose` | Redis et Ollama dans Docker Compose | à faire |
| 25 | Abderrahmane | `front/chat` | Interface client : chat | à faire |
| 26 | Mosàb | `front/support` | Espace support : tickets et remboursements | à faire |
| 27 | Anas | `front/analyse` | Espace manager : Analyse | à faire |
| 28 | Mosàb | `eval/cas` | Cas de test retours, FAQ et analyse | à faire |
| 29 | Abderrahmane | `eval/final` | Évaluation complète et résultats | à faire |
| 30 | Mosàb | `docs/architecture` | Mise à jour de l'architecture | à faire |

## Journal des vérifications

| Date | # | Vérification | Résultat |
|---|---|---|---|
| 15/12/2026 | 1 | Relecture du plan, aucun code modifié | ok |
| 15/12/2026 | 2 | Serveur MLflow lancé (profil `ml`, port 5001) : run avec paramètre, métrique et artefact enregistré puis relu ; même test serveur arrêté, repli sur `mlruns/` local ; 55 tests pytest | ok |
| 15/12/2026 | 3 | 64 tests pytest (9 nouveaux) ; évaluation 20 cas avec le LLM : 19/20 (cas 17 corrigé, cas 10 garde « aucune livraison »), escalade correcte 100 %, p95 1,9 s ; cas 13 reste en échec (prévu au commit 17) | ok |
| 16/12/2026 | 4 | PostgreSQL passé sur l'image `postgres:16` (extension vector supprimée, 99 441 commandes intactes) ; ChromaDB lancé, données conservées après redémarrage ; 68 tests pytest dont intégration réelle (question en français → avis en anglais avec bge-m3) ; `/health` : `chroma: true` ; appel `/chat` ok | ok |
| 16/12/2026 | 5 | 582 241 événements (97 659 commandes expédiées) ; 0 étape future visible ; ordre chronologique respecté (sauf 23 anomalies Olist connues) ; 2 exécutions = même empreinte (graine fixe) ; 76 tests pytest ; évaluation 19/20, sans régression. Remarque : en anglais le LLM traduit parfois « remise au transporteur » par « returned to the carrier » | ok |
| 16/12/2026 | 6 | ABCD : 8 034 / 1 004 / 1 004 conversations, traduites en fr et pt-BR (MarianMT, GPU) -> 24 102 exemples d'entraînement ; classes déséquilibrées (suivi_commande 316 conversations, autre 4 016) ; 45 messages manuels (15 par langue) ; 80 tests pytest | ok |
| 16/12/2026 | 7 | MLflow (expérience « intentions ») : règles actuelles F1 test 0,344 / manuels 0,510 ; TF-IDF + régression logistique (C=2 choisi sur dev) F1 test 0,869 (en 0,878, fr 0,869, pt 0,861) / manuels 0,911 -> objectif ≥ 0,85 atteint ; 4 erreurs sur 45 messages manuels (délai de livraison confondu avec modification, bruit des étiquettes ABCD) ; 82 tests pytest | ok |
| 16/12/2026 | 8 | DistilBERT multilingue (distilbert-base-multilingual-cased), 3 époques sur GPU en 5,5 min, progression suivie en direct (console + graphique MLflow) ; F1 dev 0,878 -> 0,887 -> 0,892 ; F1 test 0,868 (en 0,885, fr 0,866, pt 0,854), à égalité avec TF-IDF ; F1 manuels 0,818 (8 erreurs sur 45, contre 4 pour TF-IDF) | ok |
| 16/12/2026 | 9 | Même échantillon pour 5 modèles (600 messages test + 45 manuels) : règles 0,348, TF-IDF 0,873, DistilBERT 0,874, LLM zero-shot 0,462, LLM few-shot 0,504 (manuels 0,863) ; latences 0,1 / 0,2 / 5,9 / 154 / 150 ms par message ; choix : TF-IDF pour le Triage (ml/intentions/resultats.md) | ok |
| 16/12/2026 | 10 | 96 423 commandes livrées, 21 variables connues à la remise au transporteur (dont distance vendeur-client, 0,5 % inconnue) ; découpage temporel train 43 647 / dev 20 626 / test 32 150 ; part de commandes en retard : 5,6 % / 12,9 % / 4,4 % (1er trimestre 2018 atypique) ; marge restante la plus corrélée au retard (-0,58) ; 85 tests pytest | ok |
| 16/12/2026 | 11 | MLflow (expérience « retard ») ; validation croisée temporelle sur 4 trimestres (un seul trimestre de dev était trompeur) ; MAE test : baseline 6,98, régression linéaire 4,53 (-35 %), Random Forest 3,72 (-47 %), Gradient Boosting 3,16 (-55 %) -> objectif -15 % atteint ; régression linéaire retenue par la règle fixée à l'avance (égalité 4,62 en validation) ; 86 tests pytest | ok |
| 16/12/2026 | 12 | Table return_policies (7 j rétractation, 90 j défaut, simulated) ; agent Retours : demande « en_attente » + ticket, jamais de statut choisi par l'agent, pas de doublon ; 98 tests pytest dont intégration réelle (demande en_attente sans décideur, test relancé 2 fois = 1 seule demande) ; évaluation 19/20, cas 15-16 traités par l'agent Retours (résolution automatique 75 % : aux passages suivants ces cas donnent l'état de la demande existante) ; la date de création réelle n'est plus affichée (incohérente avec la date simulée) | ok |

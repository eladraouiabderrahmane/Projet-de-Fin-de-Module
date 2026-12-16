# Classifieur d'intentions : comparaison des modèles

Échantillon commun : 600 messages du jeu test ABCD (200 par langue, fr et pt traduits par MarianMT) et 45 messages écrits à la main (15 par langue). Graine 42. Machine : GPU RTX 5050 (8 Go), LLM servi par Ollama.

| Modèle | F1 test | F1 en | F1 fr | F1 pt | F1 manuels (45) | Latence (ms/message) | Tokens LLM / message |
|---|---|---|---|---|---|---|---|
| Règles (mots-clés) | 0.348 | 0.326 | 0.364 | 0.334 | 0.510 | 0.1 | – |
| TF-IDF + régression logistique | 0.873 | 0.908 | 0.844 | 0.855 | 0.911 | 0.2 | – |
| DistilBERT multilingue | 0.874 | 0.930 | 0.823 | 0.859 | 0.818 | 5.9 | – |
| LLM qwen2.5:3b zero-shot | 0.462 | 0.469 | 0.459 | 0.452 | 0.683 | 153.9 | 209 |
| LLM qwen2.5:3b few-shot (10 exemples) | 0.504 | 0.526 | 0.500 | 0.484 | 0.863 | 150.5 | 452 |

## Analyse

- **Objectif du cahier des charges (F1 ≥ 0,85)** : atteint par TF-IDF + régression logistique (0,873) et par DistilBERT (0,874), sur l'échantillon comme sur le jeu test complet (0,869 et 0,868).
- **TF-IDF + régression logistique et DistilBERT sont à égalité** sur le jeu test. DistilBERT est meilleur en anglais (0,930), langue d'origine d'ABCD, mais moins bon en français. Sur les 45 messages écrits à la main, TF-IDF fait 4 erreurs et DistilBERT 8 : les n-grammes de caractères résistent mieux aux messages courts et directs.
- **Le LLM est loin derrière sur ABCD** (0,46 en zero-shot, 0,50 en few-shot) : les étiquettes ABCD suivent les scénarios du support (par exemple « vérifier mon adresse de livraison » = modification de commande), que le LLM ne peut pas deviner à partir de définitions. Sur les messages écrits à la main, plus proches des définitions, le few-shot remonte à 0,863. Les 10 exemples doublent le nombre de tokens traités (209 -> 452 par message).
- **Latence et coût** : 0,2 ms par message pour TF-IDF sur CPU, 5,9 ms pour DistilBERT sur GPU, environ 150 ms pour le LLM (750 fois plus lent que TF-IDF). Avec un LLM hébergé, le coût serait proportionnel aux tokens, soit environ 450 tokens par message en few-shot ; les deux classifieurs entraînés ne coûtent rien à l'usage.
- **Les règles actuelles du Triage** (0,35) ne couvrent que les formulations prévues : elles doivent être remplacées.

## Choix pour le Triage

**TF-IDF + régression logistique** : même qualité que DistilBERT sur le jeu test, meilleure sur les messages réels, 30 fois plus rapide, sans GPU ni dépendance lourde dans l'API (un fichier `joblib` de quelques Mo). Les règles restent en secours pour ce qu'ABCD ne contient pas : demande de parler à un humain, injections de prompt, numéro de commande dans le message.

## Limites

- Les étiquettes ABCD sont bruitées pour notre usage (le scénario « délai de livraison » contient surtout des demandes de *changement* de délai).
- Le français et le portugais du jeu test sont des traductions automatiques ; seuls les 45 messages manuels sont écrits directement dans ces langues (un message = 2,2 points de F1).

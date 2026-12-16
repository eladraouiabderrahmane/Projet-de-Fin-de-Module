# Prédiction du retard de livraison : résultats

Cible : retard en jours (livraison réelle - date estimée par Olist). Prédiction au moment de la remise au transporteur. Validation croisée temporelle sur 64,273 commandes (4 trimestres de validation : T2 2017 à T1 2018, entraînement sur tout ce qui précède chacun) ; test : 32,150 commandes achetées à partir d'avril 2018, utilisées une seule fois. Le meilleur modèle est choisi sur la validation croisée. Graine 42.

| Modèle | Configuration retenue | MAE validation croisée | MAE test | RMSE test | Retards repérés (rappel) | Précision sur les retards |
|---|---|---|---|---|---|---|
| baseline_mediane | strategie=retard médian du train | 6.50 | 6.98 | 9.35 | 0.0% | 0.0% |
| regression_lineaire | – | 4.62 | 4.53 | 6.12 | 38.9% | 26.4% |
| random_forest | n_estimators=200, min_samples_leaf=20, max_features=0.5 | 4.66 | 3.72 | 5.50 | 21.0% | 64.8% |
| gradient_boosting | learning_rate=0.05, max_leaf_nodes=63, loss=absolute_error | 4.62 | 3.16 | 5.23 | 22.4% | 78.6% |

MAE de chaque trimestre de validation :

| Modèle | T2 2017 | T3 2017 | T4 2017 | T1 2018 | Moyenne |
|---|---|---|---|---|---|
| baseline_mediane | 6.52 | 5.12 | 6.73 | 7.63 | 6.50 |
| regression_lineaire | 4.07 | 3.47 | 4.98 | 5.93 | 4.62 |
| random_forest | 4.19 | 3.65 | 4.83 | 5.97 | 4.66 |
| gradient_boosting | 3.96 | 3.27 | 5.03 | 6.23 | 4.62 |

- Pour information, se fier à la date estimée par Olist (retard prédit = 0) donne une MAE de 13.41 jours.
- **Meilleur modèle : regression_lineaire**, MAE 4.53 jours contre 6.98 pour la baseline, soit **-35.2%** (objectif du cahier des charges : -15%, atteint).

## Variables les plus utiles (meilleur modèle, importance par permutation)

| Variable | Hausse de la MAE si on la mélange (jours) |
|---|---|
| marge_j | 3.021 |
| delai_estime_j | 2.192 |
| distance_km | 0.399 |
| delai_remise_j | 0.220 |
| meme_etat | 0.216 |
| etat_client | 0.171 |
| etat_vendeur | 0.076 |
| frais_port | 0.041 |

## Analyse

- **Objectif atteint par les trois modèles** : régression linéaire -35 %, Random Forest -47 %, Gradient Boosting -55 % de MAE par rapport à la baseline sur le jeu test. Se fier à la date estimée par Olist est bien pire (13,4 jours) : Olist annonce des dates très prudentes (livraison en moyenne 12 jours en avance).
- **Choix du modèle** : la validation croisée temporelle met la régression linéaire et le Gradient Boosting à égalité (4,62 jours). Le Gradient Boosting est meilleur sur les trimestres « normaux » (T2 et T3 2017), mais moins bon sur les trimestres atypiques (T4 2017 avec le Black Friday, T1 2018 avec deux fois plus de retards). La règle fixée à l'avance (plus petite MAE moyenne en validation) retient la régression linéaire ; nous ne changeons pas ce choix après avoir vu le jeu test, où le Gradient Boosting est nettement meilleur (3,16 jours).
- **Pour l'agent Commande**, annoncer un retard à tort inquiète le client : la précision sur les retards compte autant que la MAE. Elle est de 26 % pour la régression linéaire contre 79 % pour le Gradient Boosting. Le modèle à utiliser dans l'agent (commit 19) sera choisi avec ce critère, mesuré en validation croisée.
- **Variables les plus utiles** : la marge restante avant la date promise au moment de l'expédition et le délai promis à l'achat, puis la distance vendeur-client et le délai de remise au transporteur.

"""Prédiction du retard de livraison : baselines, régression linéaire, Random Forest, Gradient Boosting.

Usage :  python -m ml.retard.entrainer      (après python -m ml.retard.preparer)
Résultats dans MLflow (expérience « retard ») et dans ml/retard/resultats.md,
meilleur modèle dans ml/modeles/retard.joblib.

Objectif du cahier des charges : MAE au moins 15 % sous la baseline. La baseline
officielle prédit le retard médian du jeu d'entraînement ; on donne aussi, pour
information, l'erreur de la date estimée par Olist (prédire un retard de 0).

Méthode : validation croisée temporelle sur les achats d'avant avril 2018. Pour chaque
trimestre de validation (T2, T3, T4 2017 et T1 2018), on entraîne sur tout ce qui précède.
La MAE moyenne sur ces 4 trimestres sert à choisir les hyperparamètres de chaque famille
puis le meilleur modèle : un seul trimestre ne suffit pas (le T1 2018 est atypique, avec
deux fois plus de retards). Le jeu test (à partir d'avril 2018) n'est utilisé qu'une
fois, à la fin, pour mesurer.
"""

from __future__ import annotations

import time
from pathlib import Path

import joblib
import mlflow
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, precision_score, recall_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ml import suivi
from ml.retard.preparer import CIBLE, SORTIE, VARIABLES_CATEGORIELLES, VARIABLES_NUMERIQUES

DOSSIER = Path(__file__).resolve().parent
MODELE = DOSSIER.parent / "modeles" / "retard.joblib"
RESULTATS = DOSSIER / "resultats.md"
GRAINE = 42
OBJECTIF = 0.15  # MAE 15 % sous la baseline
TRIMESTRES_VALIDATION = ["2017-04-01", "2017-07-01", "2017-10-01", "2018-01-01", "2018-04-01"]


def preparation(normaliser: bool) -> ColumnTransformer:
    numerique = [("imputation", SimpleImputer(strategy="median"))]
    if normaliser:
        numerique.append(("normalisation", StandardScaler()))
    return ColumnTransformer([
        ("num", Pipeline(numerique), VARIABLES_NUMERIQUES),
        ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=100, sparse_output=False), VARIABLES_CATEGORIELLES),
    ])


def candidats() -> dict[str, list[tuple[dict, Pipeline]]]:
    """Pour chaque famille de modèles, les configurations essayées sur le jeu dev."""
    rf = [({"n_estimators": 200, "min_samples_leaf": f, "max_features": 0.5},
           RandomForestRegressor(n_estimators=200, min_samples_leaf=f, max_features=0.5, n_jobs=-1, random_state=GRAINE))
          for f in (5, 20)]
    gb = [({"learning_rate": lr, "max_leaf_nodes": n, "loss": "absolute_error"},
           HistGradientBoostingRegressor(loss="absolute_error", learning_rate=lr, max_leaf_nodes=n, max_iter=500,
                                         early_stopping=True, validation_fraction=0.1, random_state=GRAINE))
          for lr in (0.05, 0.1) for n in (31, 63)]
    return {
        "baseline_mediane": [({"strategie": "retard médian du train"}, DummyRegressor(strategy="median"))],
        "regression_lineaire": [({}, LinearRegression())],
        "random_forest": rf,
        "gradient_boosting": gb,
    }


def mae_validation_croisee(famille: str, estimateur, x: pd.DataFrame, y: np.ndarray, achats: pd.Series) -> list[float]:
    """MAE de chacun des 4 trimestres de validation (entraînement sur tout ce qui précède chacun)."""
    maes = []
    for debut, fin in zip(TRIMESTRES_VALIDATION, TRIMESTRES_VALIDATION[1:]):
        avant, pendant = achats < debut, (achats >= debut) & (achats < fin)
        modele = Pipeline([("prep", preparation(famille == "regression_lineaire")), ("modele", clone(estimateur))])
        modele.fit(x[avant], y[avant])
        maes.append(mean_absolute_error(y[pendant], modele.predict(x[pendant])))
    return maes


def mesures(vrai, predit, prefixe: str) -> dict[str, float]:
    en_retard, predit_en_retard = vrai > 0, predit > 0
    return {
        f"{prefixe}_mae": mean_absolute_error(vrai, predit),
        f"{prefixe}_rmse": float(np.sqrt(mean_squared_error(vrai, predit))),
        # utile pour l'agent : repérer à l'avance les colis qui seront en retard
        f"{prefixe}_rappel_retards": recall_score(en_retard, predit_en_retard, zero_division=0),
        f"{prefixe}_precision_retards": precision_score(en_retard, predit_en_retard, zero_division=0),
    }


def main() -> None:
    uri = suivi.configurer("retard")
    print(f"MLflow : {uri}")
    df = pd.read_parquet(SORTIE)
    x = df[VARIABLES_NUMERIQUES + VARIABLES_CATEGORIELLES]
    y = df[CIBLE].to_numpy()
    train, dev, test = (df.split == s for s in ("train", "dev", "test"))
    train_dev = train | dev  # tout ce qui précède le jeu test

    mae_olist = mean_absolute_error(y[test], np.zeros(test.sum()))
    lignes, meilleur = [], None
    for famille, configurations in candidats().items():
        # 1. choix de la configuration par validation croisée temporelle (jamais sur le test)
        essais = [(mae_validation_croisee(famille, estimateur, x, y, df.achat), params, estimateur)
                  for params, estimateur in configurations]
        maes_cv, params, estimateur = min(essais, key=lambda e: np.mean(e[0]))
        mae_cv = float(np.mean(maes_cv))

        # 2. réentraînement sur train + dev, évaluation unique sur test
        with mlflow.start_run(run_name=famille):
            debut = time.perf_counter()
            modele = Pipeline([("prep", preparation(famille == "regression_lineaire")), ("modele", estimateur)])
            modele.fit(x[train_dev], y[train_dev])
            duree = time.perf_counter() - debut
            predit = modele.predict(x[test])
            m = mesures(y[test], predit, "test") | {"cv_mae": mae_cv, "duree_entrainement_s": duree} | {
                f"cv_mae_{t[:7]}": v for t, v in zip(TRIMESTRES_VALIDATION, maes_cv)}
            mlflow.log_params({"famille": famille, **params, "exemples_train": int(train_dev.sum()),
                               "exemples_test": int(test.sum())})
            mlflow.log_metrics({k: round(float(v), 4) for k, v in m.items()})
            lignes.append((famille, params, m))
            print(f"{famille:<20} MAE validation {mae_cv:6.3f} | MAE test {m['test_mae']:6.3f} | RMSE {m['test_rmse']:6.3f} "
                  f"| retards repérés {m['test_rappel_retards']:.1%} (précision {m['test_precision_retards']:.1%})")
            # meilleur modèle choisi sur la validation croisée, pas sur le test
            if famille != "baseline_mediane" and (meilleur is None or m["cv_mae"] < meilleur[2]["cv_mae"]):
                meilleur = (famille, modele, m)

    baseline = lignes[0][2]["test_mae"]
    famille, modele, m = meilleur
    gain = 1 - m["test_mae"] / baseline
    print(f"\nmeilleur modèle : {famille}, MAE {m['test_mae']:.3f} contre {baseline:.3f} pour la baseline "
          f"(-{gain:.1%}, objectif -{OBJECTIF:.0%} : {'atteint' if gain >= OBJECTIF else 'non atteint'})")

    # importance des variables du meilleur modèle (par permutation, sur un échantillon du test)
    echantillon = x[test].sample(5000, random_state=GRAINE)
    imp = permutation_importance(modele, echantillon, y[test][x[test].index.get_indexer(echantillon.index)],
                                 scoring="neg_mean_absolute_error", n_repeats=3, random_state=GRAINE, n_jobs=-1)
    importances = pd.Series(imp.importances_mean, index=echantillon.columns).sort_values(ascending=False)

    MODELE.parent.mkdir(exist_ok=True)
    joblib.dump({"modele": modele, "variables": VARIABLES_NUMERIQUES + VARIABLES_CATEGORIELLES, "famille": famille}, MODELE)
    with mlflow.start_run(run_name=f"meilleur : {famille}"):
        mlflow.log_metrics({"test_mae": m["test_mae"], "baseline_mae": baseline, "gain_vs_baseline": gain,
                            "mae_date_estimee_olist": mae_olist})
        mlflow.log_text(importances.round(4).to_string(), "importance_variables.txt")
        mlflow.log_artifact(str(MODELE))

    trimestres = ["T2 2017", "T3 2017", "T4 2017", "T1 2018"]
    detail = ["| Modèle | " + " | ".join(trimestres) + " | Moyenne |", "|---|" + "---|" * 5]
    for fam, _, mm in lignes:
        valeurs = [mm[f"cv_mae_{t[:7]}"] for t in TRIMESTRES_VALIDATION[:-1]]
        detail.append(f"| {fam} | " + " | ".join(f"{v:.2f}" for v in valeurs) + f" | {mm['cv_mae']:.2f} |")
    tableau = ["| Modèle | Configuration retenue | MAE validation croisée | MAE test | RMSE test | Retards repérés (rappel) | Précision sur les retards |",
               "|---|---|---|---|---|---|---|"]
    for fam, params, mm in lignes:
        config = ", ".join(f"{k}={v}" for k, v in params.items()) or "–"
        tableau.append(f"| {fam} | {config} | {mm['cv_mae']:.2f} | {mm['test_mae']:.2f} | {mm['test_rmse']:.2f} "
                       f"| {mm['test_rappel_retards']:.1%} | {mm['test_precision_retards']:.1%} |")
    RESULTATS.write_text(
        "# Prédiction du retard de livraison : résultats\n\n"
        f"Cible : retard en jours (livraison réelle - date estimée par Olist). Prédiction au moment de la remise au "
        f"transporteur. Validation croisée temporelle sur {int(train_dev.sum()):,} commandes (4 trimestres de validation : "
        f"T2 2017 à T1 2018, entraînement sur tout ce qui précède chacun) ; test : {int(test.sum()):,} commandes achetées "
        "à partir d'avril 2018, utilisées une seule fois. Le meilleur modèle est choisi sur la validation croisée. Graine 42.\n\n"
        + "\n".join(tableau) + "\n\n"
        "MAE de chaque trimestre de validation :\n\n" + "\n".join(detail) + "\n\n"
        f"- Pour information, se fier à la date estimée par Olist (retard prédit = 0) donne une MAE de {mae_olist:.2f} jours.\n"
        f"- **Meilleur modèle : {famille}**, MAE {m['test_mae']:.2f} jours contre {baseline:.2f} pour la baseline, "
        f"soit **-{gain:.1%}** (objectif du cahier des charges : -{OBJECTIF:.0%}, "
        f"{'atteint' if gain >= OBJECTIF else 'non atteint'}).\n\n"
        "## Variables les plus utiles (meilleur modèle, importance par permutation)\n\n"
        "| Variable | Hausse de la MAE si on la mélange (jours) |\n|---|---|\n"
        + "\n".join(f"| {v} | {i:.3f} |" for v, i in importances.head(8).items()) + "\n",
        encoding="utf-8")
    print(f"résultats : {RESULTATS}\nmodèle : {MODELE}")


if __name__ == "__main__":
    main()

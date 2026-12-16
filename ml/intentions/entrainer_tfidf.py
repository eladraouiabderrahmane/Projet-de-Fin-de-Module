"""Classifieur d'intentions : TF-IDF + régression logistique (baseline du cahier des charges).

Usage :  python -m ml.intentions.entrainer_tfidf
Résultats dans MLflow (expérience « intentions »), modèle dans ml/modeles/intentions_tfidf.joblib.

Deux runs sont enregistrés :
  - « regles » : les règles actuelles du Triage (agents/triage.py), comme point de départ ;
  - « tfidf_logreg » : n-grammes de mots + n-grammes de caractères (robustes aux fautes
    de frappe et aux trois langues), régression logistique ; C choisi sur le jeu dev.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import mlflow
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import FeatureUnion, Pipeline

from agents.guardrails import normaliser
from agents.triage import ORDER_ID, detecter_intention
from ml import suivi
from ml.intentions.evaluation import charger, journaliser
from ml.intentions.preparer import INTENTIONS

MODELE = Path(__file__).resolve().parents[1] / "modeles" / "intentions_tfidf.joblib"
VALEURS_C = [0.5, 1, 2, 5, 10, 20]

# intentions des règles -> intentions du jeu ABCD
REGLES_VERS_ABCD = {"annulation": "modification_commande", "demande_humain": "autre"}


def predire_regles(textes: list[str]) -> list[str]:
    predits = []
    for t in textes:
        intention = detecter_intention(normaliser(t), ORDER_ID.search(t.lower()) is not None)
        predits.append(REGLES_VERS_ABCD.get(intention, intention))
    return predits


def pipeline(c: float) -> Pipeline:
    return Pipeline([
        ("tfidf", FeatureUnion([
            ("mots", TfidfVectorizer(preprocessor=normaliser, ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("caracteres", TfidfVectorizer(preprocessor=normaliser, analyzer="char_wb", ngram_range=(2, 5),
                                           min_df=3, sublinear_tf=True, max_features=200_000)),
        ])),
        ("logreg", LogisticRegression(C=c, class_weight="balanced", max_iter=3000)),
    ])


def main() -> None:
    uri = suivi.configurer("intentions")
    print(f"MLflow : {uri}")
    train, dev, test, manuels = (charger(s) for s in ("train", "dev", "test", "manuels"))
    vrais = {"test": [e["intention"] for e in test], "manuels": [e["intention"] for e in manuels]}
    langues = {"test": [e["langue"] for e in test], "manuels": [e["langue"] for e in manuels]}
    textes = {"test": [e["texte"] for e in test], "manuels": [e["texte"] for e in manuels]}

    with mlflow.start_run(run_name="regles"):
        mlflow.log_param("modele", "règles (mots-clés, agents/triage.py)")
        m = journaliser(mlflow, "Règles", vrais, {s: predire_regles(textes[s]) for s in textes}, langues)
        print(f"règles       : F1 test {m['test_f1_macro']:.3f} | F1 manuels {m['manuels_f1_macro']:.3f}")

    # Choix de C sur le jeu dev (jamais sur le test)
    x_train, y_train = [e["texte"] for e in train], [e["intention"] for e in train]
    x_dev, y_dev = [e["texte"] for e in dev], [e["intention"] for e in dev]
    f1_dev = {}
    for c in VALEURS_C:
        modele = pipeline(c).fit(x_train, y_train)
        f1_dev[c] = f1_score(y_dev, modele.predict(x_dev), labels=INTENTIONS, average="macro")
        print(f"  C={c:<4} F1 dev {f1_dev[c]:.3f}")
    meilleur_c = max(f1_dev, key=f1_dev.get)

    with mlflow.start_run(run_name="tfidf_logreg"):
        # modèle final : entraîné sur train + dev avec le C retenu
        modele = pipeline(meilleur_c).fit(x_train + x_dev, y_train + y_dev)
        mlflow.log_params({"modele": "TF-IDF (mots 1-2 + caractères 2-5) + régression logistique",
                           "C": meilleur_c, "class_weight": "balanced", "exemples_train": len(x_train) + len(x_dev),
                           "langues": "en + fr/pt traduits (MarianMT)"})
        mlflow.log_metrics({f"dev_f1_macro_C_{c}": round(v, 4) for c, v in f1_dev.items()})
        m = journaliser(mlflow, "TF-IDF + régression logistique", vrais,
                        {s: list(modele.predict(textes[s])) for s in textes}, langues)
        MODELE.parent.mkdir(exist_ok=True)
        joblib.dump(modele, MODELE)
        mlflow.log_artifact(str(MODELE))
        print(f"tfidf_logreg : C={meilleur_c} | F1 test {m['test_f1_macro']:.3f} "
              f"(en {m['test_f1_macro_en']:.3f}, fr {m['test_f1_macro_fr']:.3f}, pt {m['test_f1_macro_pt']:.3f}) "
              f"| F1 manuels {m['manuels_f1_macro']:.3f}")
        print(f"modèle enregistré : {MODELE}")


if __name__ == "__main__":
    main()

"""Comparaison des classifieurs d'intentions avec un LLM en zero-shot et few-shot.

Usage (après entrainer_tfidf et entrainer_distilbert, Ollama lancé) :
    python -m ml.intentions.comparer_llm [--n 600]

Tous les modèles sont évalués sur le même échantillon : n messages du jeu test
(autant par langue, tirés avec une graine fixe) + les 45 messages écrits à la main.
Critères du cahier des charges : qualité (F1 macro), latence et coût.
Le tableau est enregistré dans MLflow et dans ml/intentions/resultats.md.
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path

import httpx
import joblib
import mlflow

from ml import suivi
from ml.intentions.entrainer_tfidf import MODELE as MODELE_TFIDF
from ml.intentions.entrainer_tfidf import predire_regles
from ml.intentions.evaluation import charger, journaliser, scores
from ml.intentions.preparer import INTENTIONS

RESULTATS = Path(__file__).resolve().parent / "resultats.md"
OLLAMA = "http://localhost:11434"
LLM = "qwen2.5:3b"
GRAINE = 42

DEFINITIONS = """- suivi_commande : où est la commande, retard, colis pas reçu, date de livraison
- modification_commande : annuler la commande, retirer ou changer un article, changer l'adresse ou la livraison
- retour_remboursement : retourner un produit, produit défectueux, demande ou suivi d'un remboursement
- question_produit : question sur un produit, sa disponibilité, la politique du magasin, les prix, l'adhésion
- autre : compte client, mot de passe, abonnement, facture, code promo, problème du site, tout le reste"""

CONSIGNE = """Tu classes le message d'un client d'une boutique en ligne dans UNE intention :
{definitions}
{exemples}
Réponds uniquement par le nom de l'intention, sans rien d'autre."""


def exemples_few_shot(train: list[dict], par_intention: int = 2) -> str:
    rng = random.Random(GRAINE)
    lignes = []
    for intention in INTENTIONS:
        candidats = [e for e in train if e["intention"] == intention and e["langue"] in ("fr", "en")
                     and 5 <= len(e["texte"].split()) <= 20]
        for e in rng.sample(candidats, par_intention):
            lignes.append(f'Message : "{e["texte"]}" -> {intention}')
    return "\nExemples :\n" + "\n".join(lignes) + "\n"


def classer_llm(textes: list[str], consigne: str) -> tuple[list[str], float, int]:
    """Prédictions, latence moyenne (ms) et nombre moyen de tokens traités par message."""
    predits, tokens, debut = [], 0, time.perf_counter()
    with httpx.Client(timeout=60) as client:
        for t in textes:
            r = client.post(f"{OLLAMA}/api/chat", json={
                "model": LLM, "stream": False, "keep_alive": "30m",
                "options": {"temperature": 0, "num_predict": 12},
                "messages": [{"role": "system", "content": consigne}, {"role": "user", "content": t}],
            }).json()
            reponse = r["message"]["content"].strip().lower()
            predits.append(next((i for i in INTENTIONS if i in reponse), "autre"))  # réponse invalide -> autre
            tokens += r.get("prompt_eval_count", 0) + r.get("eval_count", 0)
    return predits, 1000 * (time.perf_counter() - debut) / len(textes), tokens // len(textes)


def chronometrer(fonction, textes):
    debut = time.perf_counter()
    predits = list(fonction(textes))
    return predits, 1000 * (time.perf_counter() - debut) / len(textes)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=600, help="messages du jeu test (répartis entre les 3 langues)")
    args = parser.parse_args()

    uri = suivi.configurer("intentions")
    print(f"MLflow : {uri}")
    rng = random.Random(GRAINE)
    test = [e for langue in ("en", "fr", "pt")
            for e in rng.sample([e for e in charger("test") if e["langue"] == langue], args.n // 3)]
    manuels = charger("manuels")
    jeux = {"test": test, "manuels": manuels}
    textes = {s: [e["texte"] for e in j] for s, j in jeux.items()}
    vrais = {s: [e["intention"] for e in j] for s, j in jeux.items()}
    langues = {s: [e["langue"] for e in j] for s, j in jeux.items()}

    from ml.intentions.entrainer_distilbert import DOSSIER, predire
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    import torch

    appareil = "cuda" if torch.cuda.is_available() else "cpu"
    tfidf = joblib.load(MODELE_TFIDF)
    tok = AutoTokenizer.from_pretrained(DOSSIER)
    bert = AutoModelForSequenceClassification.from_pretrained(DOSSIER).to(appareil)
    predire(bert, tok, ["échauffement"], appareil)  # premier appel (chargement GPU) hors chronomètre

    consigne_zero = CONSIGNE.format(definitions=DEFINITIONS, exemples="")
    consigne_few = CONSIGNE.format(definitions=DEFINITIONS, exemples=exemples_few_shot(charger("train")))
    classer_llm(["bonjour"], consigne_zero)  # charge le LLM en mémoire hors chronomètre

    modeles = {
        "Règles (mots-clés)": lambda t: (*chronometrer(predire_regles, t), 0),
        "TF-IDF + régression logistique": lambda t: (*chronometrer(tfidf.predict, t), 0),
        "DistilBERT multilingue": lambda t: (*chronometrer(lambda x: predire(bert, tok, x, appareil, taille=1), t), 0),
        f"LLM {LLM} zero-shot": lambda t: classer_llm(t, consigne_zero),
        f"LLM {LLM} few-shot (10 exemples)": lambda t: classer_llm(t, consigne_few),
    }

    lignes = []
    for nom, fonction in modeles.items():
        with mlflow.start_run(run_name=f"comparaison : {nom}"):
            predits, latences, tokens = {}, [], 0
            for s in jeux:
                predits[s], latence, tok_msg = fonction(textes[s])
                latences.append(latence)
                tokens = max(tokens, tok_msg)
            m = journaliser(mlflow, nom, vrais, predits, langues)
            latence = sum(latences) / len(latences)
            mlflow.log_params({"modele": nom, "echantillon_test": len(test)})
            mlflow.log_metrics({"latence_ms_par_message": round(latence, 2), "tokens_par_message": tokens})
            lignes.append((nom, m, latence, tokens))
            print(f"{nom:<38} F1 test {m['test_f1_macro']:.3f} | manuels {m['manuels_f1_macro']:.3f} "
                  f"| {latence:7.1f} ms/message")

    tableau = ["| Modèle | F1 test | F1 en | F1 fr | F1 pt | F1 manuels (45) | Latence (ms/message) | Tokens LLM / message |",
               "|---|---|---|---|---|---|---|---|"]
    for nom, m, latence, tokens in lignes:
        tableau.append(f"| {nom} | {m['test_f1_macro']:.3f} | {m['test_f1_macro_en']:.3f} | {m['test_f1_macro_fr']:.3f} "
                       f"| {m['test_f1_macro_pt']:.3f} | {m['manuels_f1_macro']:.3f} | {latence:.1f} | {tokens or '–'} |")
    texte = "\n".join(tableau)
    with mlflow.start_run(run_name="comparaison : tableau"):
        mlflow.log_text(texte, "comparaison.md")
    RESULTATS.write_text(
        "# Classifieur d'intentions : comparaison des modèles\n\n"
        f"Échantillon commun : {len(test)} messages du jeu test ABCD ({len(test) // 3} par langue, "
        "fr et pt traduits par MarianMT) et 45 messages écrits à la main (15 par langue). "
        f"Graine {GRAINE}. Machine : GPU RTX 5050 (8 Go), LLM servi par Ollama.\n\n"
        + texte + "\n", encoding="utf-8")
    print(f"\n{texte}\n\nTableau enregistré dans {RESULTATS}")


if __name__ == "__main__":
    main()

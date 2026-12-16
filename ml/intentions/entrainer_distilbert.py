"""Classifieur d'intentions : DistilBERT multilingue affiné (fine-tuning) sur ABCD.

Usage :  python -m ml.intentions.entrainer_distilbert [--epoques 3]
Résultats dans MLflow (expérience « intentions », run « distilbert »),
modèle dans ml/modeles/intentions_distilbert/ (non versionné, ~520 Mo).

distilbert-base-multilingual-cased : version multilingue de DistilBERT (104 langues),
nécessaire car nos clients écrivent en français, anglais et portugais.
L'époque gardée est celle qui a le meilleur F1 macro sur le jeu dev.
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path

import mlflow
import numpy as np
import torch
from sklearn.metrics import f1_score
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

from ml import suivi
from ml.intentions.evaluation import charger, journaliser
from ml.intentions.preparer import INTENTIONS

BASE = "distilbert-base-multilingual-cased"
DOSSIER = Path(__file__).resolve().parents[1] / "modeles" / "intentions_distilbert"
GRAINE = 42
LONGUEUR_MAX = 64  # les débuts de conversation font rarement plus de 40 tokens
SUIVI_TOUS_LES = 50  # lots entre deux points de progression


def lots(textes, etiquettes, tok, taille, melanger, appareil):
    ordre = list(range(len(textes)))
    if melanger:
        random.shuffle(ordre)
    for i in range(0, len(ordre), taille):
        idx = ordre[i:i + taille]
        entree = tok([textes[j] for j in idx], padding=True, truncation=True, max_length=LONGUEUR_MAX,
                     return_tensors="pt").to(appareil)
        if etiquettes is not None:
            entree["labels"] = torch.tensor([etiquettes[j] for j in idx], device=appareil)
        yield entree


@torch.no_grad()
def predire(modele, tok, textes, appareil, taille=128) -> list[str]:
    modele.eval()
    predits = []
    for entree in lots(textes, None, tok, taille, False, appareil):
        predits += modele(**entree).logits.argmax(-1).tolist()
    return [INTENTIONS[p] for p in predits]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epoques", type=int, default=3)
    parser.add_argument("--lr", type=float, default=5e-5)
    parser.add_argument("--taille-lot", type=int, default=32)
    args = parser.parse_args()

    random.seed(GRAINE)
    np.random.seed(GRAINE)
    torch.manual_seed(GRAINE)
    appareil = "cuda" if torch.cuda.is_available() else "cpu"

    uri = suivi.configurer("intentions")
    print(f"MLflow : {uri} | appareil : {appareil}")
    train, dev, test, manuels = (charger(s) for s in ("train", "dev", "test", "manuels"))
    x_train, y_train = [e["texte"] for e in train], [INTENTIONS.index(e["intention"]) for e in train]

    tok = AutoTokenizer.from_pretrained(BASE)
    modele = AutoModelForSequenceClassification.from_pretrained(
        BASE, num_labels=len(INTENTIONS), id2label=dict(enumerate(INTENTIONS)),
        label2id={n: i for i, n in enumerate(INTENTIONS)}).to(appareil)
    optim = torch.optim.AdamW(modele.parameters(), lr=args.lr, weight_decay=0.01)
    etapes = args.epoques * ((len(x_train) + args.taille_lot - 1) // args.taille_lot)
    planif = get_linear_schedule_with_warmup(optim, int(0.06 * etapes), etapes)

    with mlflow.start_run(run_name="distilbert"):
        mlflow.log_params({"modele": BASE, "epoques": args.epoques, "lr": args.lr, "taille_lot": args.taille_lot,
                           "longueur_max": LONGUEUR_MAX, "exemples_train": len(x_train), "graine": GRAINE,
                           "langues": "en + fr/pt traduits (MarianMT)", "appareil": appareil})
        meilleur_f1, debut = -1.0, time.perf_counter()
        lots_par_epoque, etape = etapes // args.epoques, 0
        for epoque in range(1, args.epoques + 1):
            modele.train()
            pertes = []
            for n_lot, entree in enumerate(lots(x_train, y_train, tok, args.taille_lot, True, appareil), 1):
                perte = modele(**entree).loss
                perte.backward()
                torch.nn.utils.clip_grad_norm_(modele.parameters(), 1.0)
                optim.step()
                planif.step()
                optim.zero_grad()
                pertes.append(perte.item())
                etape += 1
                if n_lot % SUIVI_TOUS_LES == 0:  # progression visible en direct (console et graphique MLflow)
                    recente = float(np.mean(pertes[-SUIVI_TOUS_LES:]))
                    mlflow.log_metric("perte_train_lot", recente, step=etape)
                    ecoule = time.perf_counter() - debut
                    reste = ecoule / etape * (etapes - etape)
                    print(f"  époque {epoque}/{args.epoques} | lot {n_lot}/{lots_par_epoque} | perte {recente:.3f} "
                          f"| {ecoule / 60:.1f} min écoulées, ~{reste / 60:.1f} min restantes", flush=True)
            f1_dev = f1_score([e["intention"] for e in dev], predire(modele, tok, [e["texte"] for e in dev], appareil),
                              labels=INTENTIONS, average="macro")
            mlflow.log_metrics({"perte_train": float(np.mean(pertes)), "dev_f1_macro": f1_dev}, step=epoque)
            print(f"  époque {epoque} terminée : perte {np.mean(pertes):.3f} | F1 dev {f1_dev:.3f}", flush=True)
            if f1_dev > meilleur_f1:
                meilleur_f1 = f1_dev
                modele.save_pretrained(DOSSIER)
                tok.save_pretrained(DOSSIER)
                mlflow.log_metric("meilleure_epoque", epoque)
        mlflow.log_metric("duree_entrainement_s", round(time.perf_counter() - debut, 1))

        # évaluation du modèle de la meilleure époque
        modele = AutoModelForSequenceClassification.from_pretrained(DOSSIER).to(appareil)
        textes = {"test": [e["texte"] for e in test], "manuels": [e["texte"] for e in manuels]}
        vrais = {"test": [e["intention"] for e in test], "manuels": [e["intention"] for e in manuels]}
        langues = {"test": [e["langue"] for e in test], "manuels": [e["langue"] for e in manuels]}
        debut = time.perf_counter()
        predits = {s: predire(modele, tok, textes[s], appareil) for s in textes}
        mlflow.log_metric("latence_ms_par_message", round(1000 * (time.perf_counter() - debut)
                                                          / sum(len(t) for t in textes.values()), 2))
        m = journaliser(mlflow, "DistilBERT multilingue", vrais, predits, langues)
        print(f"distilbert   : F1 test {m['test_f1_macro']:.3f} (en {m['test_f1_macro_en']:.3f}, "
              f"fr {m['test_f1_macro_fr']:.3f}, pt {m['test_f1_macro_pt']:.3f}) | F1 manuels {m['manuels_f1_macro']:.3f}")
        print(f"modèle enregistré : {DOSSIER}")


if __name__ == "__main__":
    main()

"""Chargement des données et évaluation commune à tous les classifieurs d'intentions
(règles, TF-IDF + régression logistique, DistilBERT, LLM) : mêmes jeux, mêmes métriques."""

from __future__ import annotations

import json
from pathlib import Path

from sklearn.metrics import classification_report, confusion_matrix, f1_score

from ml.intentions.preparer import INTENTIONS, SORTIE

MANUELS = Path(__file__).resolve().parent / "messages_manuels.jsonl"


def charger(split: str) -> list[dict]:
    """train, dev ou test (ABCD, en + traductions fr/pt), ou « manuels » (45 messages écrits à la main)."""
    chemin = MANUELS if split == "manuels" else SORTIE / f"{split}.jsonl"
    if not chemin.exists():
        raise SystemExit(f"{chemin} introuvable : lancer d'abord python -m ml.intentions.preparer")
    return [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def scores(vrais: list[str], predits: list[str], langues: list[str], prefixe: str) -> dict[str, float]:
    """F1 macro global et par langue, ex. {"test_f1_macro": 0.87, "test_f1_macro_fr": 0.85, ...}."""
    res = {f"{prefixe}_f1_macro": f1_score(vrais, predits, labels=INTENTIONS, average="macro", zero_division=0)}
    for langue in sorted(set(langues)):
        idx = [i for i, l in enumerate(langues) if l == langue]
        res[f"{prefixe}_f1_macro_{langue}"] = f1_score([vrais[i] for i in idx], [predits[i] for i in idx],
                                                       labels=INTENTIONS, average="macro", zero_division=0)
    return {k: round(v, 4) for k, v in res.items()}


def rapport(vrais: list[str], predits: list[str]) -> str:
    return classification_report(vrais, predits, labels=INTENTIONS, digits=3, zero_division=0)


def figure_confusion(vrais: list[str], predits: list[str], titre: str):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    m = confusion_matrix(vrais, predits, labels=INTENTIONS, normalize="true")
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.imshow(m, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(INTENTIONS)), INTENTIONS, rotation=35, ha="right")
    ax.set_yticks(range(len(INTENTIONS)), INTENTIONS)
    for i in range(len(INTENTIONS)):
        for j in range(len(INTENTIONS)):
            ax.text(j, i, f"{m[i, j]:.2f}", ha="center", va="center",
                    color="white" if m[i, j] > 0.5 else "#1f2937", fontsize=9)
    ax.set_xlabel("intention prédite")
    ax.set_ylabel("intention réelle")
    ax.set_title(titre)
    fig.tight_layout()
    return fig


def journaliser(mlflow, nom: str, vrais: dict, predits: dict, langues: dict) -> dict[str, float]:
    """Enregistre dans le run MLflow courant : F1 (test et manuels, par langue), rapports, matrices."""
    metriques = {}
    for split in vrais:
        metriques |= scores(vrais[split], predits[split], langues[split], split)
        mlflow.log_text(rapport(vrais[split], predits[split]), f"rapport_{split}.txt")
        fig = figure_confusion(vrais[split], predits[split], f"{nom} : {split}")
        mlflow.log_figure(fig, f"confusion_{split}.png")
    mlflow.log_metrics(metriques)
    return metriques

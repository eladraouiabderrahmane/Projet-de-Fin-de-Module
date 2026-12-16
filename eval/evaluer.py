"""Évaluation du chatbot sur le jeu de test eval/cas_test.jsonl.

Usage (API lancée) :  python eval/evaluer.py [--url http://localhost:8000]
Résultats : eval/resultats/resultats.json et tableau affiché dans le terminal.
"""

import argparse
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import httpx

DOSSIER = Path(__file__).parent


def verifier(cas, r):
    att = cas["attendu"]
    texte = r["response"].lower()
    checks = {}
    for cle, champ in [("intent", "intent"), ("agent", "agent"), ("escalade", "escalated"), ("langue", "language")]:
        if cle in att:
            checks[cle] = r[champ] == att[cle]
    if "contient" in att:
        checks["contient"] = all(x.lower() in texte for x in att["contient"])
    if "ne_contient_pas" in att:
        checks["ne_contient_pas"] = not any(x.lower() in texte for x in att["ne_contient_pas"])
    return checks


def f1_macro(vrais, predits):
    scores = []
    for c in set(vrais):
        tp = sum(v == c and p == c for v, p in zip(vrais, predits))
        fp = sum(v != c and p == c for v, p in zip(vrais, predits))
        fn = sum(v == c and p != c for v, p in zip(vrais, predits))
        precision = tp / (tp + fp) if tp + fp else 0
        rappel = tp / (tp + fn) if tp + fn else 0
        scores.append(2 * precision * rappel / (precision + rappel) if precision + rappel else 0)
    return sum(scores) / len(scores)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()

    cas_test = [json.loads(l) for l in (DOSSIER / "cas_test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    client = httpx.Client(base_url=args.url, timeout=60)

    resultats = []
    for cas in cas_test:
        debut = time.perf_counter()
        r = client.post("/chat", json={"message": cas["message"], "customer_unique_id": cas["client"]})
        r.raise_for_status()
        r = r.json()
        duree = time.perf_counter() - debut
        checks = verifier(cas, r)
        resultats.append({"id": cas["id"], "type": cas["type"], "message": cas["message"],
                          "reussi": all(checks.values()), "checks": checks, "duree_s": round(duree, 2),
                          "obtenu": {k: r[k] for k in ["intent", "agent", "escalated", "language", "response"]}})

    n = len(resultats)
    reussis = [x for x in resultats if x["reussi"]]
    avec_intent = [(c["attendu"]["intent"], x["obtenu"]["intent"]) for c, x in zip(cas_test, resultats) if "intent" in c["attendu"]]
    avec_faits = [x for x in resultats if "contient" in x["checks"]]
    avec_escalade = [x for x in resultats if "escalade" in x["checks"]]
    durees = sorted(x["duree_s"] for x in resultats)
    auto = [x for x in reussis if not x["obtenu"]["escalated"]]

    scores = {
        "cas": n,
        "hors_perimetre": sum(x["type"] == "hors_perimetre" for x in resultats),
        "reussis": len(reussis),
        "taux_reussite": round(len(reussis) / n, 3),
        "precision_intentions": round(sum(a == b for a, b in avec_intent) / len(avec_intent), 3),
        "f1_macro_intentions": round(f1_macro(*zip(*avec_intent)), 3),
        "escalade_correcte": round(sum(x["checks"]["escalade"] for x in avec_escalade) / len(avec_escalade), 3),
        "faits_corrects": round(sum(x["checks"]["contient"] for x in avec_faits) / len(avec_faits), 3),
        "resolution_automatique": round(len(auto) / n, 3),
        "latence_mediane_s": round(statistics.median(durees), 2),
        "latence_p95_s": durees[max(0, round(0.95 * n) - 1)],
    }

    sortie = DOSSIER / "resultats"
    sortie.mkdir(exist_ok=True)
    (sortie / "resultats.json").write_text(json.dumps(
        {"date": datetime.now().isoformat(timespec="seconds"), "scores": scores, "cas": resultats},
        ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{'id':>3}  {'ok':<4}{'durée':>6}  message")
    for x in resultats:
        echecs = [k for k, v in x["checks"].items() if not v]
        print(f"{x['id']:>3}  {'oui' if x['reussi'] else 'NON':<4}{x['duree_s']:>5}s  {x['message'][:55]}"
              + (f"  -> échec : {', '.join(echecs)}" if echecs else ""))
    print()
    for k, v in scores.items():
        print(f"{k:<24} {v}")


if __name__ == "__main__":
    main()

"""Préparation du jeu de données d'intentions à partir d'ABCD.

Usage :  python -m ml.intentions.preparer
Sortie : data/processed/intentions/{train,dev,test}.jsonl (non versionné)

Étapes :
  1. texte : le début de la conversation côté client (tours du client jusqu'à 6 mots,
     2 tours au plus : le premier est souvent un simple « Hi ») ;
  2. étiquette : le scénario ABCD (flow / subflow) ramené à nos intentions (ETIQUETTES) ;
  3. découpage : celui d'ABCD (train 8 034, dev 1 004, test 1 004 conversations) ;
  4. ABCD est en anglais, nos clients écrivent en français, anglais et portugais :
     chaque texte est traduit en français et en portugais du Brésil (MarianMT,
     Helsinki-NLP/opus-mt-en-ROMANCE). Les traductions sont mises en cache dans
     data/interim/ pour ne pas les refaire.

« demande_humain » n'existe pas dans ABCD : cette intention reste détectée par les
règles du Triage.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
ABCD = RACINE / "data" / "raw" / "abcd" / "abcd_v1.1.json.gz"
SORTIE = RACINE / "data" / "processed" / "intentions"
CACHE = RACINE / "data" / "interim" / "abcd_traductions.json"

MODELE_TRADUCTION = "Helsinki-NLP/opus-mt-en-ROMANCE"
LANGUES = {"fr": ">>fr<<", "pt": ">>pt_br<<"}
INTENTIONS = ["suivi_commande", "modification_commande", "retour_remboursement", "question_produit", "autre"]

# Scénarios ABCD -> nos intentions. Tout scénario absent d'ici donne « autre »
# (compte client, abonnement, bugs du site, litiges de prix, frais inexpliqués...).
ETIQUETTES = {
    ("shipping_issue", "missing"): "suivi_commande",          # colis jamais reçu
    ("order_issue", "status_delivery_time"): "suivi_commande",
    ("order_issue", "status_delivery_date"): "suivi_commande",
    ("order_issue", "manage_cancel"): "modification_commande",  # annuler / retirer un article
    ("order_issue", "manage_create"): "modification_commande",
    ("order_issue", "manage_upgrade"): "modification_commande",
    ("order_issue", "manage_downgrade"): "modification_commande",
    ("shipping_issue", "manage"): "modification_commande",     # changer l'adresse ou l'article
    ("shipping_issue", "status"): "modification_commande",     # vérifier l'adresse de livraison
    ("purchase_dispute", "mistimed_billing_already_returned"): "retour_remboursement",
}
FLOWS = {
    "product_defect": "retour_remboursement",   # retours et remboursements
    "single_item_query": "question_produit",     # question sur un produit
    "storewide_query": "question_produit",       # politique, prix, collections, fidélité
}
SUBFLOWS = {"out_of_stock_general": "question_produit", "out_of_stock_one_item": "question_produit"}


def etiquette(flow: str, subflow: str) -> str:
    return ETIQUETTES.get((flow, subflow)) or SUBFLOWS.get(subflow) or FLOWS.get(flow) or "autre"


def texte_client(conversation: dict) -> str:
    tours = [t.strip() for locuteur, t in conversation["original"] if locuteur == "customer" and t.strip()]
    retenus = []
    for t in tours[:2]:
        retenus.append(t)
        if len(" ".join(retenus).split()) >= 6:
            break
    return " ".join(retenus)


def traduire(textes: list[str], code: str, cache: dict, taille_lot: int = 64) -> list[str]:
    a_faire = sorted({t for t in textes if f"{code}|{t}" not in cache})
    if a_faire:
        import torch
        from transformers import MarianMTModel, MarianTokenizer

        appareil = "cuda" if torch.cuda.is_available() else "cpu"
        tok = MarianTokenizer.from_pretrained(MODELE_TRADUCTION)
        modele = MarianMTModel.from_pretrained(MODELE_TRADUCTION).to(appareil).eval()
        print(f"  traduction {code} de {len(a_faire)} textes ({appareil})...", flush=True)
        for i in range(0, len(a_faire), taille_lot):
            lot = a_faire[i:i + taille_lot]
            entree = tok([f"{code} {t}" for t in lot], return_tensors="pt", padding=True,
                         truncation=True, max_length=256).to(appareil)
            with torch.no_grad():
                sortie = modele.generate(**entree, max_new_tokens=160)
            for src, trad in zip(lot, tok.batch_decode(sortie, skip_special_tokens=True)):
                cache[f"{code}|{src}"] = trad
    return [cache[f"{code}|{t}"] for t in textes]


def main() -> None:
    donnees = json.load(gzip.open(ABCD))
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    SORTIE.mkdir(parents=True, exist_ok=True)

    for split in ("train", "dev", "test"):
        exemples = [{"id": c["convo_id"], "texte": texte_client(c),
                     "intention": etiquette(c["scenario"]["flow"], c["scenario"]["subflow"])}
                    for c in donnees[split]]
        exemples = [e for e in exemples if e["texte"]]
        lignes = [{**e, "langue": "en", "traduit": False} for e in exemples]
        for langue, code in LANGUES.items():
            traductions = traduire([e["texte"] for e in exemples], code, cache)
            lignes += [{**e, "texte": t, "langue": langue, "traduit": True} for e, t in zip(exemples, traductions)]
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

        with open(SORTIE / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for ligne in lignes:
                f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        repartition = Counter(e["intention"] for e in exemples)
        print(f"{split:<6} {len(exemples):>5} conversations x 3 langues = {len(lignes):>6} exemples | "
              + ", ".join(f"{k} {repartition[k]}" for k in INTENTIONS))


if __name__ == "__main__":
    main()

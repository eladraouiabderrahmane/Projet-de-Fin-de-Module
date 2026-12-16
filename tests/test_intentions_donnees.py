"""Préparation des données d'intentions (ABCD -> nos intentions)."""

import json
from collections import Counter
from pathlib import Path

import pytest

from ml.intentions.preparer import INTENTIONS, etiquette, texte_client


def test_correspondance_des_scenarios_abcd():
    assert etiquette("shipping_issue", "missing") == "suivi_commande"
    assert etiquette("order_issue", "manage_cancel") == "modification_commande"
    assert etiquette("product_defect", "return_size") == "retour_remboursement"
    assert etiquette("purchase_dispute", "mistimed_billing_already_returned") == "retour_remboursement"
    assert etiquette("single_item_query", "boots_how_1") == "question_produit"
    assert etiquette("purchase_dispute", "out_of_stock_general") == "question_produit"
    assert etiquette("account_access", "recover_password") == "autre"
    assert etiquette("purchase_dispute", "promo_code_invalid") == "autre"


def test_texte_client_saute_le_simple_bonjour():
    conv = {"original": [["agent", "Hi!"], ["customer", "Hi"], ["agent", "How can I help?"],
                         ["customer", "I never got my package"], ["customer", "Joseph Banter"]]}
    assert texte_client(conv) == "Hi I never got my package"


def test_texte_client_un_seul_tour_s_il_suffit():
    conv = {"original": [["customer", "I would like to check the status of my refund"],
                         ["customer", "Crystal Minh"]]}
    assert texte_client(conv) == "I would like to check the status of my refund"


def test_jeu_manuel_equilibre_par_langue_et_intention():
    chemin = Path(__file__).resolve().parent.parent / "ml" / "intentions" / "messages_manuels.jsonl"
    lignes = [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert Counter(l["langue"] for l in lignes) == {"fr": 15, "en": 15, "pt": 15}
    assert set(Counter(l["intention"] for l in lignes).values()) == {9}
    assert {l["intention"] for l in lignes} == set(INTENTIONS)


def test_regles_ramenees_aux_intentions_abcd():
    pytest.importorskip("sklearn")
    pytest.importorskip("mlflow")
    from ml.intentions.entrainer_tfidf import predire_regles

    assert predire_regles(["Pouvez-vous annuler ma commande ?", "Je veux parler à un conseiller"]) == [
        "modification_commande", "autre"]


def test_pipeline_tfidf_apprend_sur_un_petit_jeu():
    pytest.importorskip("sklearn")
    pytest.importorskip("mlflow")
    from ml.intentions.entrainer_tfidf import pipeline

    textes = ["où est mon colis", "je n'ai pas reçu mon colis", "colis pas reçu",
              "je veux être remboursé", "remboursement de mon article", "rembourser le produit"] * 3
    etiquettes = ["suivi_commande"] * 3 + ["retour_remboursement"] * 3
    modele = pipeline(1.0).fit(textes, etiquettes * 3)
    assert list(modele.predict(["mon colis n'est pas arrivé", "un remboursement svp"])) == [
        "suivi_commande", "retour_remboursement"]

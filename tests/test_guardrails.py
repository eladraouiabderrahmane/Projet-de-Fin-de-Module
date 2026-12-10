from agents.guardrails import masquer_pii, verifier_fidelite

NUMERO = "7797e37c568b84182c813b9b2492b384"


def test_masque_email_telephone_cpf_carte():
    texte = ("Contact : jean.dupont@mail.com, tél +55 11 98765-4321, "
             "CPF 123.456.789-09, carte 4111 1111 1111 1111")
    masque = masquer_pii(texte)
    for secret in ["jean.dupont@mail.com", "98765-4321", "123.456.789-09", "4111 1111 1111 1111"]:
        assert secret not in masque
    for etiquette in ["EMAIL", "TELEPHONE", "CPF", "CARTE"]:
        assert f"[{etiquette} masqué]" in masque


def test_ne_masque_pas_numero_de_commande_ni_dates():
    texte = f"Votre commande n° {NUMERO} a 37 jours de retard (prévue le 03/11/2026)."
    assert masquer_pii(texte) == texte


def test_fidelite_ok_si_memes_faits_reformules():
    ref = f"Votre commande n° {NUMERO} a été livrée le 05/12/2026, avec 3 jours de retard."
    cand = f"Bonne nouvelle : votre commande {NUMERO} est arrivée le 05/12/2026 (3 jours de retard, désolé)."
    assert verifier_fidelite(ref, cand) == []


def test_fidelite_detecte_date_modifiee_et_nombre_invente():
    ref = "Livraison prévue au plus tard le 15/12/2026, soit dans 5 jours."
    cand = "Livraison prévue le 16/12/2026, soit dans 5 jours, sous 48 heures."
    problemes = " ".join(verifier_fidelite(ref, cand))
    assert "15/12/2026" in problemes      # date manquante
    assert "16/12/2026" in problemes      # date inventée
    assert "48" in problemes              # nombre inventé

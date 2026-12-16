"""Variables de la prédiction du retard (ml/retard/preparer.py)."""

import pytest

pd = pytest.importorskip("pandas")

from ml.retard.preparer import decouper, haversine_km, variables  # noqa: E402


def test_distance_sao_paulo_rio_de_janeiro():
    assert 350 < haversine_km(-23.55, -46.63, -22.91, -43.17) < 370


def test_decoupage_temporel():
    achats = pd.Series(pd.to_datetime(["2017-12-31 23:59", "2018-01-15 00:00", "2018-03-31 23:00", "2018-04-01 00:00"]))
    assert list(decouper(achats)) == ["train", "dev", "dev", "test"]


def test_variables_connues_a_la_remise_au_transporteur():
    df = pd.DataFrame({
        "order_id": ["a"], "purchased_at": pd.to_datetime(["2017-11-24 10:00"]),
        "approved_at": pd.to_datetime(["2017-11-24 12:00"]), "delivered_carrier_at": pd.to_datetime(["2017-11-27 10:00"]),
        "delivered_customer_at": pd.to_datetime(["2017-12-20 15:00"]), "estimated_delivery_date": ["2017-12-15"],
        "cep_client": ["20000"], "etat_client": ["RJ"], "cep_vendeur": ["01000"], "etat_vendeur": ["SP"],
        "nb_articles": [1], "nb_vendeurs": [1], "prix_total": [90.0], "frais_port": [10.0],
        "poids_total_g": [500.0], "volume_cm3": [1000.0], "categorie": ["toys"], "type_paiement": ["boleto"],
        "nb_versements": [1],
    })
    coords = pd.DataFrame({"geolocation_lat": [-23.55, -22.91], "geolocation_lng": [-46.63, -43.17]},
                          index=["01000", "20000"])
    v = variables(df, coords).iloc[0]
    assert v.retard_j == 5 and v.delai_approbation_h == 2 and v.delai_remise_j == 3
    assert v.marge_j == pytest.approx(17.58, abs=0.01) and v.part_frais_port == pytest.approx(0.1)
    assert v.meme_etat == 0 and 350 < v.distance_km < 370 and v.split == "train"


def test_mesures_du_retard():
    pytest.importorskip("mlflow")
    import numpy as np

    from ml.retard.entrainer import mesures

    m = mesures(np.array([-10, 3, 5, -2]), np.array([-8, 1, -1, 2]), "test")
    assert m["test_mae"] == 3.5
    assert m["test_rappel_retards"] == 0.5 and m["test_precision_retards"] == 0.5

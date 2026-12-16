"""Base de connaissances ChromaDB : tests avec un client en mémoire et des embeddings factices,
puis un test d'intégration avec le vrai serveur ChromaDB et le modèle bge-m3 (Ollama)."""

import pytest

chromadb = pytest.importorskip("chromadb")

from backend.base_connaissances import ChromaKnowledgeBase, EmbeddingsOllama  # noqa: E402
from backend.config import get_settings  # noqa: E402


class FakeEmbeddings:
    """Un axe par mot : suffisant pour vérifier le classement des résultats."""

    MOTS = ["batterie", "ecran", "livraison", "retour", "taille", "couleur"]

    def encoder(self, textes):
        return [[float(m in t.lower()) + 0.01 for m in self.MOTS] for t in textes]


DOCS = {
    "ids": ["a1", "a2", "r1"],
    "textes": ["La batterie se vide en deux heures", "Écran magnifique, bonne couleur",
               "Retour possible sous 30 jours après la livraison"],
    "meta": [{"type": "avis", "produit": "P1"}, {"type": "avis", "produit": "P2"}, {"type": "regle"}],
}


@pytest.fixture
def kb():
    try:
        client = chromadb.EphemeralClient()
    except Exception:
        pytest.skip("client ChromaDB en mémoire indisponible (paquet chromadb-client seul)")
    base = ChromaKnowledgeBase(client, FakeEmbeddings())
    base.ajouter("test", DOCS["ids"], DOCS["textes"], DOCS["meta"])
    yield base
    client.delete_collection("test")


def test_le_passage_le_plus_proche_arrive_en_premier_avec_sa_source(kb):
    res = kb.rechercher("test", "problème de batterie", n=3)
    assert res[0].id == "a1" and res[0].source["produit"] == "P1"
    assert res[0].distance <= res[1].distance


def test_reindexer_ne_cree_pas_de_doublons(kb):
    kb.ajouter("test", DOCS["ids"], DOCS["textes"], DOCS["meta"])
    assert kb.collection("test").count() == 3


def test_filtre_sur_les_metadonnees(kb):
    res = kb.rechercher("test", "batterie", n=3, filtre={"type": "regle"})
    assert [p.id for p in res] == ["r1"]


@pytest.mark.integration
def test_question_en_francais_retrouve_un_avis_en_anglais():
    s = get_settings()
    try:
        kb = ChromaKnowledgeBase.depuis_url(s.chroma_url, EmbeddingsOllama(s.ollama_url, s.embedding_model))
        kb.embeddings.encoder(["test"])
    except Exception as e:
        pytest.skip(f"ChromaDB ou modèle d'embeddings indisponible : {e}")
    try:
        kb.ajouter("test_integration", ["r1", "r2", "r3"],
                   ["The battery dies after two hours, very disappointing.",
                    "Beautiful color, exactly like the picture.",
                    "Shipping was fast, it arrived in 3 days."],
                   [{"note": 1}, {"note": 5}, {"note": 5}])
        res = kb.rechercher("test_integration", "La batterie ne tient pas longtemps", n=3)
        assert res[0].id == "r1"
    finally:
        kb.client.delete_collection("test_integration")

"""Base de connaissances vectorielle (ChromaDB) pour les agents qui font du RAG.

ChromaDB stocke des textes (avis et fiches produits Amazon, règles de retour, FAQ)
avec leurs embeddings. PostgreSQL reste la source de vérité pour les commandes :
le statut d'une commande doit être exact, pas « proche ».

Les embeddings sont calculés par Ollama avec un modèle multilingue (bge-m3) :
une question en français ou en portugais retrouve un avis écrit en anglais.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

import chromadb
import httpx

from agents.ports import Passage

log = logging.getLogger(__name__)


class EmbeddingsOllama:
    def __init__(self, url: str, modele: str, timeout_s: float = 120):
        self.url = url.rstrip("/")
        self.modele = modele
        self.timeout_s = timeout_s

    def encoder(self, textes: list[str]) -> list[list[float]]:
        r = httpx.post(f"{self.url}/api/embed", json={"model": self.modele, "input": textes},
                       timeout=self.timeout_s)
        r.raise_for_status()
        return r.json()["embeddings"]


class ChromaKnowledgeBase:
    def __init__(self, client, embeddings):
        self.client = client
        self.embeddings = embeddings

    @classmethod
    def depuis_url(cls, url_chroma: str, embeddings) -> ChromaKnowledgeBase:
        u = urlparse(url_chroma)
        return cls(chromadb.HttpClient(host=u.hostname, port=u.port or 8000), embeddings)

    def collection(self, nom: str):
        # embedding_function=None : les embeddings sont toujours fournis par nous (Ollama)
        return self.client.get_or_create_collection(
            nom, embedding_function=None, configuration={"hnsw": {"space": "cosine"}})

    def ajouter(self, collection: str, ids: list[str], textes: list[str], metadonnees: list[dict],
                taille_lot: int = 64) -> None:
        """Ajoute ou remplace des documents (upsert : relancer l'indexation ne crée pas de doublons)."""
        col = self.collection(collection)
        for i in range(0, len(ids), taille_lot):
            lot = slice(i, i + taille_lot)
            col.upsert(ids=ids[lot], documents=textes[lot], metadatas=metadonnees[lot],
                       embeddings=self.embeddings.encoder(textes[lot]))

    def rechercher(self, collection: str, question: str, n: int = 5,
                   filtre: dict | None = None) -> list[Passage]:
        col = self.collection(collection)
        res = col.query(query_embeddings=self.embeddings.encoder([question]), n_results=n, where=filtre)
        return [Passage(id=i, texte=doc, source=meta or {}, distance=dist)
                for i, doc, meta, dist in zip(res["ids"][0], res["documents"][0],
                                              res["metadatas"][0], res["distances"][0])]

    def disponible(self) -> bool:
        try:
            self.client.heartbeat()
            return True
        except Exception:
            return False


def connecter(url_chroma: str, url_ollama: str, modele: str) -> ChromaKnowledgeBase | None:
    """La base de connaissances, ou None si ChromaDB ne répond pas (l'API démarre quand même)."""
    try:
        return ChromaKnowledgeBase.depuis_url(url_chroma, EmbeddingsOllama(url_ollama, modele))
    except Exception as e:
        log.warning("ChromaDB indisponible (%s) : agents RAG désactivés", e)
        return None

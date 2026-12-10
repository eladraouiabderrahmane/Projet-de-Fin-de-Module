"""Traçage Langfuse du graphe. L'application fonctionne aussi sans Langfuse."""

from __future__ import annotations

import logging

from agents.guardrails import masquer_pii_recursif
from backend.config import Settings

log = logging.getLogger(__name__)


def _masque(*, data, **_):
    return masquer_pii_recursif(data)


class Tracing:
    def __init__(self, settings: Settings):
        self.client = None
        self.settings = settings
        if not (settings.langfuse_public_key and settings.langfuse_secret_key):
            log.info("Langfuse désactivé (clés absentes)")
            return
        if not self._joignable(settings.langfuse_base_url):
            log.info("Langfuse non lancé (%s) : traçage désactivé. Pour l'activer : "
                     "docker compose --profile observabilite up -d, puis redémarrer l'API",
                     settings.langfuse_base_url)
            return
        try:
            from langfuse import Langfuse

            # mask : aucune donnée personnelle (email, téléphone, CPF, carte) n'est envoyée aux traces
            self.client = Langfuse(public_key=settings.langfuse_public_key,
                                   secret_key=settings.langfuse_secret_key,
                                   base_url=settings.langfuse_base_url, mask=_masque)
        except Exception as e:
            log.warning("Langfuse indisponible : %s", e)

    @staticmethod
    def _joignable(base_url: str) -> bool:
        import httpx

        try:
            return httpx.get(f"{base_url.rstrip('/')}/api/public/health", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def config(self, *, conversation_id: str, customer_unique_id: str) -> tuple[dict, str | None]:
        """Configuration LangGraph (callbacks + métadonnées de trace) et identifiant de la trace."""
        if not self.client:
            return {}, None
        from langfuse.langchain import CallbackHandler

        trace_id = self.client.create_trace_id()
        handler = CallbackHandler(trace_context={"trace_id": trace_id})
        return {
            "callbacks": [handler],
            "run_name": "support-chat",
            "metadata": {
                "langfuse_session_id": conversation_id,
                "langfuse_user_id": customer_unique_id,
                "langfuse_tags": ["chat"],
            },
        }, trace_id

    def url(self, trace_id: str | None) -> str | None:
        if not (self.client and trace_id):
            return None
        try:
            url = self.client.get_trace_url(trace_id=trace_id)
        except Exception:
            return None
        # dans Docker, l'API joint Langfuse par son nom de service : lien réécrit pour le navigateur
        s = self.settings
        return url.replace(s.langfuse_base_url.rstrip("/"), s.langfuse_ui_url.rstrip("/")) if url else None

    def flush(self) -> None:
        if self.client:
            self.client.flush()

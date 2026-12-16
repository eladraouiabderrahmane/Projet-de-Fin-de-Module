"""API du support client.

Lancement en local :  uvicorn backend.main:app --reload
Documentation interactive : http://localhost:8000/docs
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from agents.graph import construire_graphe
from agents.redaction import creer_llm, prechauffer
from backend.base_connaissances import connecter
from backend.config import get_settings
from backend.repositories import (ConversationRepository, PostgresOrderRepository, PostgresReturnRepository,
                                  PostgresTicketRepository)
from backend.tracing import Tracing

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
log = logging.getLogger("support")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    pool = ConnectionPool(settings.dsn, min_size=1, max_size=10, open=True, kwargs={"autocommit": True})
    llm = creer_llm(settings.ollama_url, settings.ollama_model, settings.llm_timeout_s) if settings.llm_enabled else None
    if llm:
        threading.Thread(target=prechauffer, args=(llm,), daemon=True).start()
    app.state.pool = pool
    app.state.settings = settings
    app.state.conversations = ConversationRepository(pool)
    app.state.orders = PostgresOrderRepository(pool)
    app.state.tracing = Tracing(settings)
    app.state.connaissances = connecter(settings.chroma_url, settings.ollama_url, settings.embedding_model)
    app.state.graph = construire_graphe(app.state.orders, PostgresTicketRepository(pool), llm,
                                        PostgresReturnRepository(pool))
    log.info("API prête (LLM : %s, Langfuse : %s)",
             settings.ollama_model if llm else "désactivé", "activé" if app.state.tracing.enabled else "désactivé")
    yield
    app.state.tracing.flush()
    pool.close()


app = FastAPI(title="Support client multi-agents", version="0.1.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000, examples=["Où est ma commande ? Elle est en retard"])
    # Authentification simulée pour le MVP : l'identifiant du client connecté
    customer_unique_id: str = Field(min_length=32, max_length=32)
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    response: str
    agent: str | None
    intent: str | None
    language: str | None
    urgency: str | None
    sentiment: str | None
    order_id: str | None
    escalated: bool
    ticket_id: str | None
    quality_attempts: int
    latency_ms: int
    trace_url: str | None


@app.get("/health")
def health():
    with app.state.pool.connection() as conn:
        today = conn.execute("SELECT support_now()::date").fetchone()[0]
    s = app.state.settings
    kb = app.state.connaissances
    return {"status": "ok", "date_courante": today.isoformat(),
            "llm": s.ollama_model if s.llm_enabled else None, "langfuse": app.state.tracing.enabled,
            "chroma": kb is not None and kb.disponible()}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    conversations: ConversationRepository = app.state.conversations
    if not conversations.customer_exists(req.customer_unique_id):
        raise HTTPException(status_code=404, detail="Client inconnu")
    conversation_id = conversations.get_or_create(req.conversation_id, req.customer_unique_id)

    config, trace_id = app.state.tracing.config(conversation_id=conversation_id,
                                                customer_unique_id=req.customer_unique_id)
    debut = time.perf_counter()
    state = app.state.graph.invoke(
        {"message": req.message, "customer_unique_id": req.customer_unique_id, "conversation_id": conversation_id},
        config=config,
    )
    latence = int((time.perf_counter() - debut) * 1000)
    conversations.save_exchange(conversation_id, state)

    return ChatResponse(
        conversation_id=conversation_id,
        response=state.get("response", ""),
        agent=state.get("agent"),
        intent=state.get("intent"),
        language=state.get("language"),
        urgency=state.get("urgency"),
        sentiment=state.get("sentiment"),
        order_id=state.get("order_id"),
        escalated=bool(state.get("escalated")),
        ticket_id=state.get("ticket_id"),
        quality_attempts=state.get("quality_attempts", 0),
        latency_ms=latence,
        trace_url=app.state.tracing.url(trace_id),
    )


@app.get("/demo/customers")
def demo_customers():
    """Un client par situation (en transit, en retard, livrée, bloquée...) pour tester /chat."""
    return app.state.conversations.demo_customers()

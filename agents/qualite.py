"""Agent Qualité / Guardrails : fidélité aux données et masquage des données personnelles."""

from __future__ import annotations

from agents.guardrails import masquer_pii, points_manquants, verifier_fidelite
from agents.state import SupportState

MAX_TENTATIVES = 2  # cahier des charges : après deux échecs, on escalade


def qualite(state: SupportState) -> SupportState:
    reference = state["draft"]
    candidat = state.get("candidate") or reference
    problemes = verifier_fidelite(reference, candidat)
    problemes += [f"information manquante : {p}" for p in points_manquants(candidat, state.get("key_points", []))]
    if problemes:
        return {"quality_attempts": state.get("quality_attempts", 0) + 1, "quality_issues": problemes}
    return {"response": masquer_pii(candidat), "quality_issues": []}


def router_qualite(state: SupportState) -> str:
    if not state.get("quality_issues"):
        return "escalade" if state.get("needs_escalation") else "fin"
    if state.get("quality_attempts", 0) < MAX_TENTATIVES:
        return "redaction"
    return "escalade"

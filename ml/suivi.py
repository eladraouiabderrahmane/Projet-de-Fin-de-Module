"""Connexion à MLflow, commune à toutes les expériences du projet.

Si le serveur MLflow tourne (docker compose --profile ml up -d), les runs y sont
envoyés. Sinon ils sont enregistrés en local dans mlruns/ (non versionné), ce qui
permet de lancer les scripts sans Docker.
"""

import os
import sys
import urllib.request
from pathlib import Path

import mlflow

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_LOCAL = RACINE / "mlruns"
URI_SERVEUR = os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5001")


def serveur_disponible(uri, timeout=2):
    if not uri.startswith("http"):
        return False
    try:
        with urllib.request.urlopen(uri.rstrip("/") + "/health", timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False


def configurer(experience):
    """Choisit le serveur ou le stockage local et sélectionne l'expérience. Renvoie l'URI utilisée."""
    # MLflow affiche des emojis : la console Windows (cp1252) plante sans cela
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8", errors="replace")

    if serveur_disponible(URI_SERVEUR):
        mlflow.set_tracking_uri(URI_SERVEUR)
        mlflow.set_experiment(experience)
        return URI_SERVEUR

    DOSSIER_LOCAL.mkdir(exist_ok=True)
    uri = f"sqlite:///{(DOSSIER_LOCAL / 'mlflow.db').as_posix()}"
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(experience) is None:
        mlflow.create_experiment(experience, artifact_location=(DOSSIER_LOCAL / "artifacts" / experience).as_uri())
    mlflow.set_experiment(experience)
    return uri

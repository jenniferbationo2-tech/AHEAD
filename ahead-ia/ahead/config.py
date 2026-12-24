"""Réglages lus dans l'environnement (fichier .env, jamais envoyé sur Git)."""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def charger_env() -> None:
    """Charge .env s'il existe. Sans effet sur les variables déjà définies."""
    try:
        from dotenv import load_dotenv
        load_dotenv(RACINE / ".env")
    except ImportError:
        pass


def utiliser_certificats_du_systeme() -> None:
    """Certains antivirus (Avast...) signent le HTTPS avec leur propre certificat, connu de Windows
    mais pas de Python. On fait confiance au magasin du système ; la vérification reste active."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


def reglage(nom: str, defaut: str = "") -> str:
    return os.environ.get(nom, "").strip() or defaut

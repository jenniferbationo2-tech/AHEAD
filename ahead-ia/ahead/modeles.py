"""
Lit modeles.toml : quel modèle pour quelle tâche, chez quel fournisseur, avec quel contexte.

Priorité : variable d'environnement (ou .env) > modeles.toml.
    AHEAD_LLM             toutes les tâches LLM     ex. AHEAD_LLM=aucun
    AHEAD_LLM_EXTRACTION  une seule tâche           ex. AHEAD_LLM_EXTRACTION=groq:llama-3.3-70b-versatile,ollama:llama3.2:3b
    AHEAD_EMBEDDER        modèle d'embeddings       ex. AHEAD_EMBEDDER=ollama:nomic-embed-text
"""
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from ahead.config import RACINE, charger_env, reglage

TACHES = {
    "tri": "est-ce un événement du périmètre ?",
    "extraction": "texte libre -> champs structurés avec preuves",
    "resume": "« pourquoi c'est important »",
    "redaction": "réponses de l'assistant (RAG)",
}
TYPES = ("gemini", "ollama", "openai")


class ReglageInvalide(ValueError):
    """Erreur dans modeles.toml ou .env : on la dit clairement au démarrage, on ne devine pas."""


@dataclass(frozen=True)
class Fournisseur:
    nom: str
    type: str
    url: str
    variable_cle: str

    @property
    def cle(self) -> str:
        return reglage(self.variable_cle) if self.variable_cle else ""

    @property
    def utilisable(self) -> bool:
        return bool(self.cle) or not self.variable_cle


@dataclass(frozen=True)
class Adresse:
    """« ollama:llama3.2:3b » -> fournisseur ollama, modèle llama3.2:3b."""
    fournisseur: str
    modele: str

    def __str__(self):
        return f"{self.fournisseur}:{self.modele}"


@lru_cache
def _fichier(chemin: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(chemin.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ReglageInvalide(f"{chemin} est introuvable") from e
    except tomllib.TOMLDecodeError as e:
        raise ReglageInvalide(f"{chemin.name} est mal écrit : {e}") from e


def fichier() -> dict[str, Any]:
    charger_env()
    return _fichier(Path(reglage("AHEAD_MODELES", str(RACINE / "modeles.toml"))))


def fournisseurs() -> dict[str, Fournisseur]:
    resultat = {}
    for nom, f in fichier().get("fournisseurs", {}).items():
        if f.get("type") not in TYPES:
            raise ReglageInvalide(f"fournisseur {nom} : type attendu parmi {', '.join(TYPES)}")
        resultat[nom] = Fournisseur(nom, f["type"], reglage(f"AHEAD_{nom.upper()}_URL", f.get("url", "")).rstrip("/"), f.get("cle", ""))
    return resultat


def lire_adresse(texte: str, permis: set[str] = frozenset()) -> Adresse:
    nom, deux_points, modele = texte.strip().partition(":")
    connus = set(fournisseurs()) | set(permis)
    if not deux_points or not modele:
        raise ReglageInvalide(f"« {texte} » : écrire fournisseur:modele, par exemple ollama:llama3.2:3b")
    if nom not in connus:
        raise ReglageInvalide(f"« {texte} » : fournisseur inconnu, choisir parmi {', '.join(sorted(connus))}")
    return Adresse(nom, modele)


def modeles_llm(tache: str) -> list[Adresse]:
    """Les modèles à essayer pour une tâche, dans l'ordre."""
    if tache not in TACHES:
        raise ReglageInvalide(f"tâche inconnue : {tache} (attendu : {', '.join(TACHES)})")
    section = fichier().get("llm", {})
    env = reglage(f"AHEAD_LLM_{tache.upper()}") or reglage("AHEAD_LLM")
    if env:
        noms = [] if env.lower() == "aucun" else env.split(",")
    else:
        noms = section.get(tache, section.get("defaut", []))
    return [lire_adresse(n) for n in noms]


def modele_embeddings() -> Adresse:
    texte = reglage("AHEAD_EMBEDDER") or fichier().get("embeddings", {}).get("modele", "")
    return Adresse("faux", "faux") if texte == "faux" else lire_adresse(texte, permis={"local"})


def seuil_doublons(nom_embedder: str) -> float:
    seuils = fichier().get("embeddings", {}).get("seuils_doublons", {})
    return float(seuils.get(nom_embedder, seuils.get("defaut", 0.95)))


def contexte(nom: str) -> Any:
    valeurs = fichier().get("contexte", {})
    if nom not in valeurs:
        raise ReglageInvalide(f"[contexte] {nom} manque dans modeles.toml")
    return valeurs[nom]

"""
Embeddings : un seul modèle pour toute l'équipe (Annexe A §7.4).

- E5Embedder : multilingual-e5-small, 384 dimensions, en local sur processeur. Les préfixes
  « query: » / « passage: » exigés par le modèle sont ajoutés ICI et nulle part ailleurs.
- FauxEmbedder : déterministe, sans téléchargement. Il ne comprend pas le sens : il rapproche
  les textes qui partagent des mots. Réservé aux tests et au mode dégradé.
"""
import hashlib
from typing import Literal, Protocol

import numpy as np

from ahead.config import charger_env, reglage, utiliser_certificats_du_systeme
from ahead.texte import mots

DIMENSION = 384
Genre = Literal["query", "passage"]


class Embedder(Protocol):
    nom: str
    dimension: int

    def encoder(self, textes: list[str], genre: Genre) -> np.ndarray:
        """Renvoie une matrice (nombre de textes, dimension), lignes de norme 1."""


class EmbedderIndisponible(RuntimeError):
    pass


class E5Embedder:
    dimension = DIMENSION

    def __init__(self, nom: str = "intfloat/multilingual-e5-small"):
        self.nom = nom
        try:
            from sentence_transformers import SentenceTransformer
            try:  # déjà téléchargé : aucun accès réseau
                self._modele = SentenceTransformer(nom, device="cpu", local_files_only=True)
            except Exception:
                utiliser_certificats_du_systeme()
                self._modele = SentenceTransformer(nom, device="cpu")
        except Exception as e:
            raise EmbedderIndisponible(f"{nom} : {type(e).__name__}") from e

    def encoder(self, textes, genre):
        # Un texte déjà préfixé (rag_document.text) ne doit pas l'être deux fois.
        prefixe = f"{genre}: "
        entrees = [t if t.startswith(prefixe) else prefixe + t for t in textes]
        return np.asarray(self._modele.encode(entrees, normalize_embeddings=True, batch_size=32,
                                              show_progress_bar=False), dtype=np.float32)


class FauxEmbedder:
    nom, dimension = "faux-embedder", DIMENSION

    def encoder(self, textes, genre):
        matrice = np.zeros((len(textes), DIMENSION), dtype=np.float32)
        for i, texte in enumerate(textes):
            for mot in mots(texte.removeprefix(f"{genre}: ")) or ["vide"]:
                h = int.from_bytes(hashlib.sha256(mot.encode()).digest()[:4], "big")
                matrice[i, h % DIMENSION] += 1
        return matrice / np.linalg.norm(matrice, axis=1, keepdims=True)


def embedder_par_defaut() -> Embedder:
    """AHEAD_EMBEDDER=e5 (défaut) ou faux. Pas de bascule silencieuse : des vecteurs de deux
    modèles différents ne sont pas comparables."""
    charger_env()
    choix = reglage("AHEAD_EMBEDDER", "e5").lower()
    if choix not in ("e5", "faux"):
        raise ValueError(f"AHEAD_EMBEDDER={choix} : attendu e5 ou faux")
    return FauxEmbedder() if choix == "faux" else E5Embedder()

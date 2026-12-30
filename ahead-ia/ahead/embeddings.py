"""
Embeddings : un seul modèle à la fois pour toute l'équipe (Annexe A §7.4), choisi dans modeles.toml.

- LocalEmbedder  : tout modèle sentence-transformers, sur processeur. Par défaut multilingual-e5-small (384 dimensions).
- OllamaEmbedder / OpenAIEmbedder : modèles servis par Ollama ou par une API compatible.
- FauxEmbedder   : déterministe, sans téléchargement, réservé aux tests. Il ne comprend pas le sens :
  il rapproche les textes qui partagent des mots.

Les préfixes « query: » / « passage: » exigés par la famille e5 sont gérés ICI et nulle part ailleurs.
Deux modèles donnent des vecteurs non comparables : l'index RAG est donc séparé par modèle.
"""
import hashlib
from typing import Literal, Protocol

import numpy as np

from ahead.config import utiliser_certificats_du_systeme
from ahead.modeles import Adresse, fournisseurs, modele_embeddings
from ahead.texte import mots

DIMENSION = 384   # du faux embedder ; les vrais modèles annoncent la leur
Genre = Literal["query", "passage"]


class Embedder(Protocol):
    nom: str
    dimension: int

    def encoder(self, textes: list[str], genre: Genre) -> np.ndarray:
        """Renvoie une matrice (nombre de textes, dimension), lignes de norme 1."""


class EmbedderIndisponible(RuntimeError):
    pass


def _nettoyer(texte: str) -> str:
    """rag_document.text commence par « passage: » (Annexe A) : ce préfixe n'a de sens que pour e5."""
    return texte.removeprefix("passage: ").removeprefix("query: ")


def _normer(matrice) -> np.ndarray:
    m = np.asarray(matrice, dtype=np.float32)
    normes = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(normes == 0, 1, normes)


class LocalEmbedder:
    def __init__(self, nom: str = "intfloat/multilingual-e5-small"):
        # Avant tout import de huggingface_hub : sous Avast, ses certificats ne sont
        # reconnus que si le magasin Windows est injecté dès le départ (TLS reste vérifié).
        utiliser_certificats_du_systeme()
        self.nom, self._prefixe = nom, "e5" in nom.lower()
        try:
            from sentence_transformers import SentenceTransformer
            try:  # déjà téléchargé : aucun accès réseau
                self._modele = SentenceTransformer(nom, device="cpu", local_files_only=True)
            except Exception:
                self._modele = SentenceTransformer(nom, device="cpu")
        except Exception as e:
            raise EmbedderIndisponible(f"{nom} : {type(e).__name__}") from e
        self.dimension = len(self.encoder(["test"], "query")[0])

    def encoder(self, textes, genre):
        entrees = [(f"{genre}: " if self._prefixe else "") + _nettoyer(t) for t in textes]
        return _normer(self._modele.encode(entrees, batch_size=32, show_progress_bar=False))


class _EmbedderHTTP:
    LOT = 64

    def __init__(self, nom: str, modele: str, url: str, cle: str = ""):
        self.nom, self._modele, self._url, self._cle = nom, modele, url, cle
        self.dimension = len(self.encoder(["test"], "query")[0])   # échoue tout de suite si le modèle est absent

    def encoder(self, textes, genre):
        from ahead.llm import LLMIndisponible, _poster
        lignes = []
        for i in range(0, len(textes), self.LOT):
            lot = [_nettoyer(t) for t in textes[i:i + self.LOT]]
            try:
                vecteurs = self._vecteurs(_poster(self.nom, self._url + self.ROUTE, {"model": self._modele, "input": lot}, self._cle, 120))
            except (LLMIndisponible, KeyError, TypeError) as e:
                raise EmbedderIndisponible(f"{self.nom} : {e}") from e
            if len(vecteurs) != len(lot):
                raise EmbedderIndisponible(f"{self.nom} : {len(vecteurs)} vecteurs pour {len(lot)} textes")
            lignes += vecteurs
        return _normer(lignes)


class OllamaEmbedder(_EmbedderHTTP):
    ROUTE = "/api/embed"

    def _vecteurs(self, r):
        return r["embeddings"]


class OpenAIEmbedder(_EmbedderHTTP):
    ROUTE = "/embeddings"

    def _vecteurs(self, r):
        return [x["embedding"] for x in sorted(r["data"], key=lambda x: x.get("index", 0))]


class FauxEmbedder:
    nom, dimension = "faux-embedder", DIMENSION

    def encoder(self, textes, genre):
        matrice = np.zeros((len(textes), DIMENSION), dtype=np.float32)
        for i, texte in enumerate(textes):
            for mot in mots(_nettoyer(texte)) or ["vide"]:
                h = int.from_bytes(hashlib.sha256(mot.encode()).digest()[:4], "big")
                matrice[i, h % DIMENSION] += 1
        return matrice / np.linalg.norm(matrice, axis=1, keepdims=True)


def creer_embedder(adresse: Adresse) -> Embedder:
    if adresse.fournisseur == "faux":
        return FauxEmbedder()
    if adresse.fournisseur == "local":
        return LocalEmbedder(adresse.modele)
    f = fournisseurs()[adresse.fournisseur]
    if not f.utilisable:
        raise EmbedderIndisponible(f"{adresse} : la clé {f.variable_cle} manque dans .env")
    if f.type == "ollama":
        return OllamaEmbedder(str(adresse), adresse.modele, f.url)
    return OpenAIEmbedder(str(adresse), adresse.modele, f.url, f.cle)


def embedder_par_defaut() -> Embedder:
    """Le modèle choisi dans modeles.toml ou AHEAD_EMBEDDER. Pas de bascule silencieuse vers un autre modèle :
    leurs vecteurs ne sont pas comparables."""
    return creer_embedder(modele_embeddings())

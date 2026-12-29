"""
Stockage vectoriel local : SQLite pour garder, numpy pour comparer.

Le reste du code ne connaît que l'interface `IndexVectoriel`. Passer à pgvector = écrire une autre classe
avec les mêmes méthodes (la table SQL est décrite en Annexe A §7.7), sans toucher à la recherche.
Pour quelques milliers d'événements, une comparaison exhaustive prend quelques millisecondes.
"""
import math
import sqlite3
import threading
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Protocol
from uuid import UUID

import numpy as np

from ahead.contrats import Evenement, Filtres, RagDocument
from ahead.referentiels import meme_nom_de_ville
from ahead.texte import mots


class IndexVectoriel(Protocol):
    def empreintes(self) -> dict[str, str]: ...                         # chunk_id -> text_hash
    def ajouter(self, doc: RagDocument, evenement: Evenement) -> None: ...
    def supprimer(self, event_id: UUID) -> bool: ...
    def nombre(self) -> int: ...
    def evenements(self) -> list[Evenement]: ...
    def vecteurs(self) -> dict[UUID, np.ndarray]: ...                   # event_id -> vecteur de la fiche
    def lire(self, chunk_id: str) -> tuple[RagDocument, Evenement]: ...
    def par_vecteur(self, vecteur: np.ndarray, filtres: Filtres, k: int) -> list[tuple[str, float]]: ...
    def par_mots(self, requete: str, filtres: Filtres, k: int) -> list[tuple[str, float]]: ...


class ModeleIncompatible(RuntimeError):
    """L'index a été construit avec un autre modèle : ses vecteurs ne sont pas comparables."""


def respecte_filtres(doc: RagDocument, f: Filtres) -> bool:
    m = doc.metadata
    if m.event_status == "completed":
        return False
    if f.date_from and (m.end_date or m.start_date) < f.date_from:
        return False
    if f.date_to and m.start_date > f.date_to:
        return False
    return ((not f.continent or m.continent in f.continent)
            and (not f.country_code or m.country_code in f.country_code)
            and (not f.city or any(meme_nom_de_ville(m.city or "", v) for v in f.city))
            and (not f.themes or bool(set(f.themes) & set(m.themes)))
            and (not f.event_type or m.event_type in f.event_type)
            and (not f.event_format or m.event_format in f.event_format)
            and (f.is_free is None or m.is_free is f.is_free)
            and (not f.verification_status or m.verification_status in f.verification_status))


def evenements_enregistres(chemin: Path) -> list[Evenement]:
    """Les événements d'un index construit avec un autre modèle : les vecteurs ne servent plus, les fiches oui."""
    db = sqlite3.connect(f"file:{chemin.as_posix()}?mode=ro", uri=True)
    try:
        return [Evenement.model_validate_json(e) for e, in db.execute("SELECT evenement FROM chunks")]
    finally:
        db.close()


class IndexSQLite:
    def __init__(self, chemin: str | Path = ":memory:", modele: str = "", dimension: int = 384):
        if str(chemin) != ":memory:":
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        self._verrou = threading.RLock()     # FastAPI sert plusieurs requêtes en parallèle
        self._db = sqlite3.connect(str(chemin), check_same_thread=False)
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS chunks (chunk_id TEXT PRIMARY KEY, event_id TEXT NOT NULL, doc TEXT NOT NULL,
                                               evenement TEXT NOT NULL, vecteur BLOB NOT NULL);
            CREATE INDEX IF NOT EXISTS chunks_event ON chunks(event_id);
            CREATE TABLE IF NOT EXISTS infos (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);""")
        attendu = f"{modele}/{dimension}"
        connu = self._db.execute("SELECT valeur FROM infos WHERE cle='modele'").fetchone()
        if connu and connu[0] != attendu:
            self._db.close()
            raise ModeleIncompatible(f"index construit avec {connu[0]}, modèle actuel {attendu} : supprimer {chemin} et réindexer")
        self._db.execute("INSERT OR IGNORE INTO infos VALUES ('modele', ?)", (attendu,))
        self._db.commit()
        self._docs: dict[str, tuple[RagDocument, Evenement, np.ndarray, Counter]] = {}
        for doc, evt, vec in self._db.execute("SELECT doc, evenement, vecteur FROM chunks"):
            self._memoriser(RagDocument.model_validate_json(doc), Evenement.model_validate_json(evt),
                            np.frombuffer(vec, dtype=np.float32))

    def _memoriser(self, doc, evt, vec):
        self._docs[doc.chunk_id] = (doc, evt, vec, Counter(mots(doc.text.removeprefix("passage: "))))

    def fermer(self):
        self._db.close()

    def empreintes(self):
        with self._verrou:
            return {c: d[0].text_hash for c, d in self._docs.items()}

    def ajouter(self, doc, evenement):
        """Insère ou remplace. Sans embedding dans doc, l'ancien vecteur est gardé (texte inchangé)."""
        with self._verrou:
            vec = np.asarray(doc.embedding, dtype=np.float32) if doc.embedding else self._docs[doc.chunk_id][2]
            leger = doc.model_copy(update={"embedding": None})   # le vecteur n'est stocké qu'une fois
            self._db.execute("INSERT OR REPLACE INTO chunks VALUES (?,?,?,?,?)",
                             (doc.chunk_id, str(doc.event_id), leger.model_dump_json(), evenement.model_dump_json(), vec.tobytes()))
            self._db.commit()
            self._memoriser(leger, evenement, vec)

    def supprimer(self, event_id):
        with self._verrou:
            cles = [c for c, d in self._docs.items() if d[0].event_id == event_id]
            self._db.execute("DELETE FROM chunks WHERE event_id=?", (str(event_id),))
            self._db.commit()
            for c in cles:
                del self._docs[c]
            return bool(cles)

    def nombre(self):
        return len(self._docs)

    def evenements(self):
        with self._verrou:
            return list({d[1].event_id: d[1] for d in self._docs.values()}.values())

    def vecteurs(self):
        with self._verrou:
            return {d[1].event_id: d[2] for d in self._docs.values() if d[0].chunk_type == "card"}

    def lire(self, chunk_id):
        with self._verrou:
            return self._docs[chunk_id][:2]

    def _filtres(self, filtres):
        with self._verrou:
            return [(c, d) for c, d in self._docs.items() if respecte_filtres(d[0], filtres)]

    def par_vecteur(self, vecteur, filtres, k):
        gardes = self._filtres(filtres)
        if not gardes:
            return []
        notes = np.stack([d[2] for _, d in gardes]) @ vecteur
        ordre = np.argsort(-notes, kind="stable")[:k]
        return [(gardes[i][0], float(notes[i])) for i in ordre]

    def par_mots(self, requete, filtres, k):
        """BM25 : un mot rare dans l'index compte plus qu'un mot fréquent."""
        gardes, termes = self._filtres(filtres), set(mots(requete))
        n = len(gardes)
        if not n or not termes:
            return []
        moyenne = sum(sum(d[3].values()) for _, d in gardes) / n
        rarete = {t: math.log(1 + (n - df + 0.5) / (df + 0.5)) for t in termes
                  for df in [sum(t in d[3] for _, d in gardes)] if df}
        notes = []
        for c, d in gardes:
            longueur = sum(d[3].values())
            note = sum(r * d[3][t] * 2.2 / (d[3][t] + 1.2 * (0.25 + 0.75 * longueur / moyenne)) for t, r in rarete.items())
            if note > 0:
                notes.append((c, note))
        return sorted(notes, key=lambda x: -x[1])[:k]


def filtres_par_defaut(f: Filtres, aujourd_hui: date) -> Filtres:
    """Sans date demandée, on ne propose que des événements à venir."""
    return f if f.date_from or f.date_to else f.model_copy(update={"date_from": aujourd_hui})

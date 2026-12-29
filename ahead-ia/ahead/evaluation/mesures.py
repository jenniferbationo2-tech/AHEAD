"""Fait passer la chaîne, la recherche et l'assistant sur les jeux de test et calcule les métriques C7."""
import csv
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import Field

from ahead.contrats import DemandeQuestion, DemandeRecherche, Evenement, Fields, Strict
from ahead.config import RACINE
from ahead.embeddings import Embedder
from ahead.evaluation import metriques as m
from ahead.evaluation.golden import ChampsAttendus, LigneGolden
from ahead.qualification.classification import SEUIL_THEME
from ahead.qualification.orchestrateur import Chaine
from ahead.qualification.source import SourceAnnonce
from ahead.rag.index import IndexSQLite
from ahead.rag.recherche import rechercher
from ahead.rag.reponse import Assistant
from ahead.rag.synchro import indexer

REQUETES = RACINE / "evaluation" / "requetes_recherche.jsonl"
QUESTIONS = RACINE / "evaluation" / "rag_questions.jsonl"
JUGEMENTS_RAG = RACINE / "evaluation" / "jugements_rag.csv"
CATALOGUE_SOURCE = RACINE / "donnees" / "evenements" / "confs_tech.jsonl"
CATALOGUE_TEST = RACINE / "evaluation" / "catalogue_test.jsonl"
JOUR_TEST = date(2026, 12, 24)   # figé avec le catalogue de test
CHAMPS_MESURES = ["title", "start_date", "date_precision", "city", "country_code", "event_format", "official_url"]


class CasRequete(Strict):
    """Une requête de recherche ou une question à l'assistant, avec les fiches attendues."""
    id: str
    question: str
    expected_event_ids: list[str] = []
    must_refuse: bool = False
    must_contain: list[str] = Field([], description="Extraits que la réponse doit contenir (date, ville...)")
    annotation: str = "to_review"
    notes: str | None = None


def lire_cas(chemin: Path) -> list[CasRequete]:
    return [CasRequete.model_validate_json(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def lire_catalogue(chemin: Path = CATALOGUE_TEST) -> list[Evenement]:
    return [Evenement.model_validate_json(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def _erreur(type_: str, responsable: str, raw_id, detail: str) -> dict[str, str]:
    return {"type": type_, "owner": responsable, "raw_id": str(raw_id), "detail": detail}


def mesurer_chaine(lignes: list[LigneGolden], annonces: dict, embedder: Embedder, llms: dict | None = None) -> tuple[dict[str, Any], list[dict]]:
    """Qualification complète. L'annonce est traitée comme si on était le jour de sa collecte."""
    from outils.simulateur_luc import NonPubliable, publier
    if not lignes:
        return {}, []
    chaine = Chaine(embedder=embedder, **(llms or {}))
    fiches, erreurs, durees, id_vers_raw = {}, [], [], {}
    for ligne in lignes:
        raw = annonces[ligne.raw_id]
        chaine.aujourd_hui = lambda jour=raw.collected_at.date(): jour
        debut = time.perf_counter()
        fiche = chaine.qualifier(raw)
        durees.append(time.perf_counter() - debut)
        fiches[ligne.raw_id] = fiche
        try:   # la fiche rejoint le catalogue : les suivantes lui sont comparées
            evt = publier(fiche, raw, "validator:simulation")
            id_vers_raw[evt.event_id] = ligne.raw_id
            chaine.catalogue.append(evt)
        except NonPubliable:
            pass

    # Tri (les lignes que l'annotateur juge lui-même incertaines ne comptent pas)
    nets = [l for l in lignes if l.expected.is_event != "uncertain"]
    vrais = [l.expected.is_event == "yes" for l in nets]
    predits = [fiches[l.raw_id].triage.is_event == "yes" for l in nets]
    precision, rappel = m.precision_rappel(vrais, predits)
    for l, v, p in zip(nets, vrais, predits):
        if v != p:
            erreurs.append(_erreur("triage_faux_positif" if p else "triage_manque", "jennifer", l.raw_id, fiches[l.raw_id].triage.reason))

    # Champs : une fiche rejetée à tort a tous ses champs faux
    evenements = [l for l in lignes if l.expected.is_event == "yes"]
    par_champ: dict[str, list[bool]] = {}
    for l in evenements:
        for nom in CHAMPS_MESURES:
            if nom not in l.expected.fields.model_fields_set:
                continue
            attendu, obtenu = getattr(l.expected.fields, nom), getattr(fiches[l.raw_id].fields, nom).value
            juste = m.meme_valeur(nom, attendu, obtenu)
            par_champ.setdefault(nom, []).append(juste)
            if not juste:
                genre = "champ_manquant" if obtenu is None else "champ_invente" if attendu is None else "champ_faux"
                erreurs.append(_erreur(f"{genre}:{nom}", "jennifer", l.raw_id, f"attendu {attendu}, obtenu {obtenu}"))
    toutes = [x for v in par_champ.values() for x in v]

    # Preuves : recontrôlées ici, sans faire confiance au journal de la chaîne
    sans_preuve = 0
    for l in lignes:
        source = SourceAnnonce(annonces[l.raw_id])
        for nom in Fields.model_fields:
            c = getattr(fiches[l.raw_id].fields, nom)
            if c.value is not None and not source.contient(c.evidence):
                sans_preuve += 1
                erreurs.append(_erreur(f"sans_preuve:{nom}", "jennifer", l.raw_id, str(c.value)))

    # Classification
    classes = [l for l in evenements if fiches[l.raw_id].classification]
    avec_themes = [l for l in classes if l.expected.themes is not None]
    surs = [{t.code for t in fiches[l.raw_id].classification.themes if t.confidence >= SEUIL_THEME} for l in avec_themes]
    f1_themes, par_theme = m.f1_macro([set(l.expected.themes) for l in avec_themes], surs)
    for l, s in zip(avec_themes, surs):
        if s != set(l.expected.themes):
            erreurs.append(_erreur("theme", "jennifer", l.raw_id, f"attendu {sorted(l.expected.themes)}, obtenu {sorted(s)}"))
    for l in classes:
        obtenu = fiches[l.raw_id].classification.event_type.value
        if l.expected.event_type and l.expected.event_type != obtenu:
            erreurs.append(_erreur("type", "jennifer", l.raw_id, f"attendu {l.expected.event_type}, obtenu {obtenu}"))
    types = [l.expected.event_type == fiches[l.raw_id].classification.event_type.value for l in classes if l.expected.event_type]

    # Doublons : paires d'annonces du même événement
    groupes: dict[str, list] = {}
    for l in lignes:
        if l.expected.duplicate_group:
            groupes.setdefault(l.expected.duplicate_group, []).append(l.raw_id)
    attendues = {frozenset((a, b)) for g in groupes.values() for i, a in enumerate(g) for b in g[i + 1:]}
    trouvees, fusions = set(), set()
    for rid, fiche in fiches.items():
        for match in fiche.dedup.matches:
            paire = frozenset((rid, id_vers_raw[match.event_id]))
            trouvees.add(paire)
            if fiche.dedup.status == "duplicate":
                fusions.add(paire)
    for paire in attendues - trouvees:
        erreurs.append(_erreur("doublon_manque", "jennifer", min(paire), " / ".join(map(str, paire))))
    for paire in trouvees - attendues:
        erreurs.append(_erreur("doublon_a_tort", "jennifer", min(paire), " / ".join(map(str, paire))))

    return {
        "lines": len(lignes), "triage_precision": precision, "triage_recall": rappel,
        "fields_required_accuracy": m.rapport(sum(toutes), len(toutes)),
        "fields_by_name": {n: {"accuracy": sum(v) / len(v), "n": len(v)} for n, v in par_champ.items()},
        "fields_without_evidence": sans_preuve, "event_type_accuracy": m.rapport(sum(types), len(types)),
        "classification_themes_f1_macro": f1_themes, "themes_f1_by_code": par_theme,
        "classification_themes_f1_micro": m.f1_micro([set(l.expected.themes) for l in avec_themes], surs),
        "dedup_pair_f1": m.f1(attendues, trouvees), "dedup_wrong_automatic_merges": len(fusions - attendues),
        "routing": dict(Counter(f.routing for f in fiches.values())),
        "seconds_per_announcement_mean": sum(durees) / len(durees), "seconds_per_announcement_max": max(durees),
    }, erreurs


def mesurer_recherche(cas: list[CasRequete], catalogue: list[Evenement], embedder: Embedder, jour: date) -> tuple[dict, list[dict]]:
    if not cas:
        return {}, []
    index = IndexSQLite(modele=embedder.nom)
    indexer(catalogue, index, embedder)
    listes, durees = [], []
    for c in cas:
        debut = time.perf_counter()
        r = rechercher(DemandeRecherche(query=c.question, top_k=10), index, embedder, jour)
        durees.append(time.perf_counter() - debut)
        listes.append([str(x.event_id) for x in r.results])
    attendus = [set(c.expected_event_ids) for c in cas]
    erreurs = [_erreur("recherche_incomplete", "jaures", c.id, f"« {c.question} » : {len(a - set(l))} fiche(s) attendue(s) absente(s)")
               for c, a, l in zip(cas, attendus, listes) if a - set(l[:10])]
    return {"queries": len(cas), "search_recall_at_10": m.rappel_a_k(attendus, listes, 10),
            "search_mrr": m.rang_reciproque_moyen(attendus, listes), "search_seconds_max": max(durees)}, erreurs


def lire_jugements_rag() -> dict[tuple[str, str], int]:
    if not JUGEMENTS_RAG.exists():
        return {}
    with JUGEMENTS_RAG.open(encoding="utf-8-sig", newline="") as f:
        return {(l["id"], l["reponse"]): int(l["fidele"]) for l in csv.DictReader(f, delimiter=";") if l["fidele"].strip() in ("0", "1")}


def mesurer_rag(cas: list[CasRequete], catalogue: list[Evenement], embedder: Embedder, jour: date, llm=None) -> tuple[dict, list[dict]]:
    """Citations et refus se mesurent seuls. La fidélité (chaque phrase soutenue par une fiche) vient de
    evaluation/jugements_rag.csv, rempli par un humain : on ne note pas l'assistant avec son propre contrôle interne."""
    if not cas:
        return {}, []
    index = IndexSQLite(modele=embedder.nom)
    indexer(catalogue, index, embedder)
    assistant, erreurs, durees = Assistant(index, embedder, llm), [], []
    justes, refus, contenus, signales, avis = [], [], [], [], []
    juges = lire_jugements_rag()
    par_id = {str(e.event_id): e for e in catalogue}
    for c in cas:
        r = assistant.repondre(DemandeQuestion(question=c.question), jour)
        durees.append(r.latency_ms)
        cites = {str(x.event_id) for x in r.citations}
        if c.must_refuse:
            refus.append(not r.found)
            if r.found:
                erreurs.append(_erreur("rag_refus_manque", "jaures", c.id, f"« {c.question} » -> {r.answer[:120]}"))
            continue
        avis.append(juges.get((c.id, r.answer)))     # une réponse qui a changé doit être rejugée
        justes += [x in c.expected_event_ids for x in cites] or [False]
        if not cites or cites - set(c.expected_event_ids):
            erreurs.append(_erreur("rag_citation", "jaures", c.id, f"« {c.question} » : cité {[par_id[x].title for x in cites]}"))
        if c.must_contain:
            contenus.append(all(x.lower() in r.answer.lower() for x in c.must_contain))
            if not contenus[-1]:
                erreurs.append(_erreur("rag_reponse_incomplete", "jaures", c.id, f"« {c.question} » sans {c.must_contain}"))
        for x in cites:
            if par_id[x].verification_status != "verified":
                signales.append("non vérifié" in r.answer)
    return {"questions": len(cas), "rag_faithfulness": m.rapport(sum(avis), len(avis)) if avis and None not in avis else None, "rag_citation_accuracy": m.rapport(sum(justes), len(justes)),
            "rag_correct_refusals": m.rapport(sum(refus), len(refus)), "rag_expected_content": m.rapport(sum(contenus), len(contenus)),
            "rag_unverified_flagged": m.rapport(sum(signales), len(signales)), "rag_latency_ms_max": max(durees)}, erreurs


def mesurer_recommandation(catalogue: list[Evenement], embedder: Embedder | None, jour: date) -> tuple[dict, list[dict]]:
    """Précision@5 d'après evaluation/jugements.csv, rempli par l'équipe. Un résultat non jugé n'est pas compté comme bon."""
    from outils.evaluer_recommandation import classer_profils, lire_jugements
    jugements, notes, a_juger, durees, violations, sans_raison = lire_jugements(), {}, [], [], 0, 0
    for nom, resultat, fautes, duree in classer_profils(catalogue, embedder, jour):
        violations += fautes
        durees.append(duree)
        for r in resultat.recommendations:
            sans_raison += not r.reasons
            avis = jugements.get((nom, r.title))
            notes.setdefault(nom, []).append(avis)
            if avis is None:
                a_juger.append(f"{nom} : {r.title}")
    complets = {n: sum(v) / len(v) for n, v in notes.items() if None not in v}
    return {"profiles": len(notes), "reco_constraint_violations": violations, "reco_without_reason": sans_raison,
            "reco_seconds_max": max(durees),
            "reco_precision_at_5": m.rapport(sum(complets.values()), len(complets)) if len(complets) == len(notes) else None,
            "reco_precision_by_profile": {n: complets.get(n) for n in notes},
            "reco_judged": f"{sum(x is not None for v in notes.values() for x in v)}/{sum(map(len, notes.values()))}"}, \
        [_erreur("recommandation_non_jugee", "équipe", "-", x) for x in a_juger]

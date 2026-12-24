"""Assemble les mesures en un rapport C7 (JSON + Markdown). Aucune valeur n'est embellie."""
from collections import Counter
from datetime import date
from typing import Any

from ahead.evaluation.metriques import SEUILS, verdict


def _affiche(x: float | None) -> str:
    if x is None:
        return "—"
    # Tronqué, jamais arrondi vers le haut : 0,8999 s'écrit 0,899.
    return str(x) if isinstance(x, int) else f"{int(x * 1000) / 1000:.3f}".replace(".", ",")


def construire(officielles: dict, indicatives: dict, erreurs: list[dict], golden: dict, versions: dict, jour: date,
               precedent: dict | None = None) -> dict[str, Any]:
    lignes = [{"metric": s.cle, "label": s.libelle, "threshold": s.minimum, "exact": s.exact,
               "official": officielles.get(s.cle), "official_verdict": verdict(s, officielles.get(s.cle)),
               "indicative": indicatives.get(s.cle), "indicative_verdict": verdict(s, indicatives.get(s.cle))} for s in SEUILS]
    ecarts = {}
    for l in lignes if precedent else []:
        avant = next((p for p in precedent["thresholds"] if p["metric"] == l["metric"]), {})
        for genre in ("official", "indicative"):
            if isinstance(l[genre], (int, float)) and isinstance(avant.get(genre), (int, float)):
                ecarts[f"{genre}.{l['metric']}"] = round(l[genre] - avant[genre], 4)
    rates = [l["metric"] for l in lignes if l["official_verdict"] == "non atteint"]
    absents = [l["metric"] for l in lignes if l["official_verdict"] == "non mesuré"]
    types = Counter((e["type"], e["owner"]) for e in erreurs)
    return {
        **versions, "date": jour.isoformat(), "golden_set": golden, "metrics": officielles, "indicative_metrics": indicatives,
        "thresholds": lignes, "vs_previous": ecarts,
        "top_errors": [{"type": t, "count": n, "owner": o,
                        "example": next(e["raw_id"] + " : " + e["detail"] for e in erreurs if e["type"] == t)[:220]}
                       for (t, o), n in types.most_common(12)],
        "go_no_go": "go" if not rates and not absents else
        "no_go: " + "; ".join(filter(None, [f"seuils non atteints ({', '.join(rates)})" if rates else "",
                                            f"non mesurés ({', '.join(absents)})" if absents else ""]))}


def en_markdown(r: dict[str, Any]) -> str:
    g = r["golden_set"]
    md = [f"# Rapport qualité AHEAD — {r['date']}", "",
          f"Chaîne `{r['pipeline_version']}` · embeddings `{r['embedding_model']}` · LLM `{r['llm']}`", "",
          f"**Décision : {r['go_no_go']}**", "", "## Seuils du MVP", "",
          f"Jeu de référence : {g['total']} annonces, dont **{g['validated']} relues par un humain** et {g['to_review']} pré-remplies.", "",
          "- **Officiel** : calculé uniquement sur les lignes relues par un humain.",
          "- **Indicatif** : calculé sur le pré-remplissage (annuaire Confs.tech et étiquettes proposées par une IA), lot `test`. "
          "Il aide à repérer les erreurs ; il ne prouve pas la qualité.", "",
          "| Métrique | Seuil | Officiel | Verdict officiel | Indicatif | Verdict indicatif |", "|---|---|---|---|---|---|"]
    for l in r["thresholds"]:
        signe = "= " if l["exact"] else "≥ "
        md.append(f"| {l['label']} | {signe}{_affiche(l['threshold'])} | {_affiche(l['official'])} | {l['official_verdict']} | "
                  f"{_affiche(l['indicative'])} | {l['indicative_verdict']} |")
    i = r["indicative_metrics"]
    if i.get("fields_by_name"):
        md += ["", "## Détail par champ (indicatif)", "", "| Champ | Exactitude | Annonces |", "|---|---|---|"]
        md += [f"| `{n}` | {_affiche(v['accuracy'])} | {v['n']} |" for n, v in i["fields_by_name"].items()]
    autres = [("Thèmes : F1 micro", "classification_themes_f1_micro"), ("Fusions automatiques à tort", "dedup_wrong_automatic_merges"),
              ("Recherche : rang réciproque moyen", "search_mrr"), ("RAG : contenu attendu présent", "rag_expected_content"),
              ("RAG : fiches non vérifiées signalées", "rag_unverified_flagged"), ("Qualification : secondes par annonce (max)", "seconds_per_announcement_max"),
              ("Recherche : secondes (max)", "search_seconds_max"), ("Recommandation : secondes (max)", "reco_seconds_max"),
              ("Assistant : millisecondes (max)", "rag_latency_ms_max")]
    md += ["", "## Autres mesures (indicatif)", "", "| Mesure | Valeur |", "|---|---|"]
    md += [f"| {l} | {_affiche(i.get(c))} |" for l, c in autres]
    md += ["", "## Erreurs les plus fréquentes", "", "| Type | Nombre | Responsable | Exemple |", "|---|---|---|---|"]
    md += [f"| `{e['type']}` | {e['count']} | {e['owner']} | {e['example'].replace('|', '/')} |" for e in r["top_errors"]]
    if r["vs_previous"]:
        md += ["", "## Écart avec le rapport précédent", ""] + [f"- `{k}` : {v:+.4f}" for k, v in r["vs_previous"].items() if v]
    if g["tags_manquants"]:
        md += ["", f"**Cas difficiles sans aucun exemple réel dans le jeu :** {', '.join(g['tags_manquants'])}."]
    return "\n".join(md) + "\n"

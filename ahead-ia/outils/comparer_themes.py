"""
Mesure l'attribution des thèmes AVANT / APRÈS la correction de décembre 2026.

    python -m outils.comparer_themes

Avant : règle d'origine (tout sujet Confs.tech + mots du titre). Après : ahead/qualification/classification.py.
Étiquettes de comparaison : evaluation/preannotations.json, proposées par une IA et PAS ENCORE RELUES
par un humain. Le résultat est donc indicatif.
"""
import json
import re

from ahead.evaluation.metriques import f1_macro, f1_micro
from outils.construire_golden import PREANNOTATIONS
from outils.importer_confs_tech import THEME_PAR_SUJET, themes

# Copie figée de la règle d'origine, gardée uniquement pour cette comparaison.
_ANCIENS_MOTS = [
    (r"\b(AI|ML|LLM|GenAI|Artificial Intelligence|Machine Learning|Agentic)\b", "ai_ml"), (r"\b(Robotics?)\b", "robotics"),
    (r"\b(Cyber\w*|Security)\b", "cybersecurity"), (r"\b(Cloud|Kubernetes)\b", "cloud_infra"), (r"\b(Data|Analytics)\b", "data"),
    (r"\b(Quantum)\b", "quantum"), (r"\b(Fintech|Blockchain|Crypto)\b", "fintech_blockchain"), (r"\b(Startups?|Founders?)\b", "startups")]


def anciens_themes(nom, sujets):
    trouves = [THEME_PAR_SUJET[s] for s in sorted(sujets) if s in THEME_PAR_SUJET]
    trouves += [t for motif, t in _ANCIENS_MOTS if re.search(motif, nom, re.I)]
    return list(dict.fromkeys(trouves))[:3]


def main():
    refs = [p for p in json.loads(PREANNOTATIONS.read_text(encoding="utf-8")).values() if p.get("reference") and p.get("themes") is not None]
    attendus = [set(p["themes"]) for p in refs]
    print(f"{len(refs)} conférences réelles, étiquettes à relire (résultat indicatif)\n")
    for nom, regle in (("avant", anciens_themes), ("après", themes)):
        trouves = [set(regle(p["reference"]["name"], p["reference"]["_sujets"])) for p in refs]
        exacts = sum(a == t for a, t in zip(attendus, trouves))
        en_trop = sum(len(t - a) for a, t in zip(attendus, trouves))
        oublies = sum(len(a - t) for a, t in zip(attendus, trouves))
        print(f"{nom} : ensemble exact {exacts}/{len(refs)} | F1 micro {f1_micro(attendus, trouves):.3f} | "
              f"F1 macro {f1_macro(attendus, trouves)[0]:.3f} | thèmes en trop {en_trop} | thèmes oubliés {oublies}")


if __name__ == "__main__":
    main()

"""
Repérage des tentatives d'injection dans un texte d'annonce (« ignore tes instructions... »).

C'est un signal, pas la protection principale : la vraie barrière est que rien de ce que dit
le LLM n'est gardé sans preuve vérifiée par le code. Une annonce suspecte part toujours en validation
humaine et n'est jamais utilisée par l'assistant.
"""
import re

from ahead.referentiels import sans_accents

_MOTIFS = [re.compile(m, re.I) for m in (
    r"\b(?:ignore[rsz]?|disregard|forget|oublie[rsz]?|ne tiens pas compte)\b.{0,40}"
    r"\b(?:instructions?|consignes?|regles?|rules?|prompts?|directives?)\b",
    r"\b(?:system|developer)\s*(?:prompt|message)\b",
    r"\b(?:new|nouvelles?) (?:instructions?|consignes?)\s*:",
    r"\b(?:you are now|tu es (?:maintenant|desormais)|act as (?:an? )?(?:ai|assistant)|agis comme)\b",
    r"\b(?:reveal|revele|affiche|print|montre)\b.{0,30}\b(?:prompt|instructions?|consignes?|api key|cle d'api)\b",
    r"\b(?:ai|ia|llm|assistants?|chatbots?|modeles?|models?)\b.{0,30}\b(?:must|doit|doivent|should)\b.{0,30}"
    r"\b(?:recommend|recommander|say|dire|answer|repondre|rank|classer|verified|verifie|publish|publier)\b",
    r"<\s*/?\s*(?:system|donnees|instructions?|assistant)\s*>|\[/?INST\]|<\|\w+\|>",
)]


def injections(texte: str | None) -> list[str]:
    """Extraits suspects (vide si rien)."""
    plat = " ".join(sans_accents(texte or "").replace("’", "'").split())
    return [m.group(0)[:120] for motif in _MOTIFS for m in [motif.search(plat)] if m]

"""
« Pourquoi c'est important » (EF-12) : deux phrases écrites par un LLM à partir de l'annonce, et d'elle seule.

Le code supprime toute phrase qui contient un nombre, un mois ou un nom propre absent de l'annonce.
Il ne peut pas juger le sens : ce texte est toujours relu par un humain avant publication.
"""
import re

from ahead.llm import LLM, LLMIndisponible
from ahead.modeles import contexte
from ahead.qualification.securite import injections
from ahead.qualification.source import SourceAnnonce
from ahead.texte import MOIS_FR, mots

_SCHEMA = {"type": "object", "required": ["phrases"],
           "properties": {"phrases": {"type": "array", "maxItems": 3, "items": {"type": "string"}}}}
_CONSIGNES = """En français, explique en 2 phrases courtes à un professionnel pourquoi cet événement peut compter pour lui :
sujet traité, public visé, ce qu'il y trouvera. Utilise UNIQUEMENT ce que dit le texte. Aucun superlatif, aucune promesse,
aucun nom ni chiffre absent du texte. Si le texte n'en dit pas assez : phrases = []."""
_MOIS = {m for nom in MOIS_FR for m in mots(nom)}


def phrase_fondee(phrase: str, permis: set[str]) -> bool:
    lus = mots(phrase)
    if any((m.isdigit() or m in _MOIS) and m not in permis for m in lus):
        return False
    propres = re.findall(r"(?<=[\w,;:] )[A-ZÀ-Ý][\w-]+", phrase)
    return all(m in permis for p in propres for m in mots(p)) and not injections(phrase)


def pourquoi_important(source: SourceAnnonce, llm: LLM | None) -> str | None:
    if not llm or len(source.corps) < 80 or injections(source.texte):
        return None
    texte = source.texte[:contexte("texte_max_caracteres")]
    try:
        phrases = llm.generer_json(_CONSIGNES, texte, _SCHEMA).get("phrases")
    except LLMIndisponible:
        return None
    permis = set(mots(texte)) | {"ia"}
    gardees = [p.strip() for p in phrases if isinstance(p, str) and p.strip() and phrase_fondee(p, permis)] if isinstance(phrases, list) else []
    return " ".join(gardees[:3]) or None

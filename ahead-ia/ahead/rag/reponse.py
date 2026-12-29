"""
Assistant : répondre UNIQUEMENT à partir des fiches, en citant l'événement et les champs utilisés.

  1. comprendre la question (filtres, titre d'événement, champ demandé) ;
  2. chercher ; aucun passage qui réponde -> « Je ne trouve pas cela dans AHEAD. » ;
  3. rédiger : phrases assemblées par le code (défaut), ou par un LLM dont chaque phrase est contrôlée ;
  4. contrôler : une phrase qui cite une fiche absente ou un fait absent de la fiche est supprimée.
"""
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Callable

from ahead.contrats import DemandeQuestion, Evenement, Filtres, RagDocument, ReponseQuestion
from ahead.embeddings import Embedder
from ahead.enums import EVENT_FORMATS, EVENT_TYPES, THEMES
from ahead.llm import LLM, LLMIndisponible
from ahead.modeles import contexte
from ahead.qualification.securite import injections
from ahead.rag.document import LIBELLES_STATUT, citation, sans_coordonnees
from ahead.rag.index import IndexVectoriel, filtres_par_defaut
from ahead.rag.question import QuestionComprise, comprendre
from ahead.rag.recherche import hybride, passage
from ahead.referentiels import NOM_PAYS_FR, sans_accents
from ahead.texte import date_en_lettres, mots, periode_en_lettres, titre_normalise

REFUS = "Je ne trouve pas cela dans AHEAD."


def _lieu(e: Evenement) -> str | None:
    return ", ".join(x for x in (e.venue_name, e.city, NOM_PAYS_FR.get(e.country_code or "")) if x) or None


def _montant(x: float) -> str:
    return f"{x:g}"


def _tarif(e: Evenement) -> str | None:
    if e.is_free:
        return "gratuit"
    if e.price_min is not None and e.currency:
        haut = f" à {_montant(e.price_max)}" if e.price_max else ""
        return f"{'de' if haut else 'à partir de'} {_montant(e.price_min)}{haut} {e.currency}"
    return "payant (montant à confirmer)" if e.is_free is False else None


@dataclass(frozen=True)
class Fait:
    """Un champ qu'on peut demander : comment le reconnaître dans la question, comment le lire dans la fiche."""
    nom: str
    motif: str
    champs: tuple[str, ...]
    lire: Callable[[Evenement], str | None]


FAITS = [
    Fait("Prix", r"prix|tarifs?|coute|cout|combien|payante?s?|gratuite?s?|price|cost|ticket|billets?",
         ("is_free", "price_min", "price_max", "currency"), _tarif),
    Fait("Date limite d'inscription", r"inscri\w+|registration|register",
         ("registration_deadline",), lambda e: e.registration_deadline and date_en_lettres(e.registration_deadline)),
    Fait("Appel à intervenants", r"cfp|appel a|proposer|intervenir|soumettre|candidater|call for|submit",
         ("cfp_deadline",), lambda e: e.cfp_deadline and f"jusqu'au {date_en_lettres(e.cfp_deadline)}"),
    Fait("Intervenants annoncés", r"intervenants?|orateurs?|speakers?|conferenciers?|qui (?:parle|sera|intervient)",
         ("speakers",), lambda e: ", ".join(s.name for s in e.speakers if s.source_url) or None),
    Fait("Organisateur", r"organis(?:e|ee|ateurs?|atrice)|organi[sz]er|organi[sz]ed",
         ("organizers",), lambda e: ", ".join(o.name for o in e.organizers) or None),
    Fait("Nombre de participants", r"combien de (?:participants|personnes|visiteurs)|affluence|attendance", (), lambda e: None),
    Fait("Programme", r"programme|agenda|sessions?|schedule", (), lambda e: None),
    Fait("Langues", r"langues?|languages?", ("languages",), lambda e: ", ".join(e.languages) or None),
    Fait("Lieu", r"ou (?:a|se|aura|est|sera)|quelle ville|quel pays|lieu|adresse|where|venue",
         ("venue_name", "city", "country_code"), lambda e: _lieu(e) or ("en ligne" if e.event_format == "online" else None)),
    Fait("Dates", r"quand|quelles? dates?|quel jour|when", ("start_date", "end_date"),
         lambda e: periode_en_lettres(e.start_date, e.end_date, e.date_precision)),
    Fait("Statut", r"annule\w*|reporte\w*|maintenu\w*|cancell?ed|postponed|statut",
         ("event_status",), lambda e: LIBELLES_STATUT[e.event_status]),
]


def faits_demandes(question: str) -> list[Fait]:
    plat = sans_accents(question).lower().replace("’", "'")
    trouves = [f for f in FAITS if re.search(rf"\b(?:{f.motif})\b", plat)]
    if any(f.nom == "Nombre de participants" for f in trouves):   # « combien de participants » ne parle pas du prix
        trouves = [f for f in trouves if f.nom != "Prix"]
    return trouves


def cibles(question: str, evenements: list[Evenement]) -> list[Evenement]:
    """Les événements nommés dans la question. Le titre doit y être en entier, et être assez distinctif."""
    q = f" {titre_normalise(question)} "
    nommes = [(titre_normalise(e.title), e) for e in evenements]
    # Un sigle court (« JAX ») doit être écrit tel quel : « jax » ou « go » en minuscules ne désignent rien de sûr.
    nommes = [(t, e) for t, e in nommes if f" {t} " in q
              and (len(t.split()) >= 2 or len(t) >= 4 or re.search(rf"(?<!\w){re.escape(e.title)}(?!\w)", question))
              and t not in ("artificial intelligence", "conference", "data", "cloud")]
    plus_longs = [(t, e) for t, e in nommes if not any(t != autre and f" {t} " in f" {autre} " for autre, _ in nommes)]
    annees = set(re.findall(r"\b20\d\d\b", question))
    exacts = [e for _, e in plus_longs if not annees or str(e.start_date.year) in annees]
    return exacts


def decrire(e: Evenement) -> tuple[str, list[str]]:
    """Une phrase de présentation, et les champs C3 qu'elle utilise."""
    champs = ["title", "event_type", "start_date", "event_format", "verification_status"]
    ou = ", en ligne"
    if e.event_format != "online" and _lieu(e):
        ou, champs = f" ; lieu : {_lieu(e)}", champs + ["city", "country_code"]
    elif e.event_format != "online":
        ou = ""
    statut = ""
    if e.event_status in ("cancelled", "postponed"):
        statut, champs = f" Attention : événement {LIBELLES_STATUT[e.event_status]}.", champs + ["event_status"]
    verif = "" if e.verification_status == "verified" else " (fiche non vérifiée)"
    return f"{e.title}{verif} : {EVENT_TYPES[e.event_type].split(' (')[0].lower()} {periode_en_lettres(e.start_date, e.end_date, e.date_precision)}{ou}.{statut}", champs


def fiche_en_faits(e: Evenement) -> str:
    """Ce que le LLM a le droit de savoir d'un événement : rien d'autre."""
    lignes = [f"Titre : {e.title}", f"Type : {EVENT_TYPES[e.event_type]}", f"Format : {EVENT_FORMATS[e.event_format]}",
              "Thèmes : " + ", ".join(THEMES[t] for t in e.themes)]
    lignes += [f"{f.nom} : {v}" for f in FAITS if (v := f.lire(e))]
    if e.short_description:
        lignes.append(f"Résumé : {sans_coordonnees(e.short_description)}")
    lignes.append("Vérification : " + ("vérifié" if e.verification_status == "verified" else "non vérifié"))
    return "\n".join(lignes)


_SCHEMA = {"type": "object", "required": ["found", "sentences"], "properties": {
    "found": {"type": "boolean"},
    "sentences": {"type": "array", "maxItems": 6, "items": {
        "type": "object", "required": ["text", "card"],
        "properties": {"text": {"type": "string"}, "card": {"type": "integer"}}}}}}
_CONSIGNES = """Tu es l'assistant d'AHEAD. Réponds en français à la question, UNIQUEMENT avec les fiches numérotées fournies.
Pour CHAQUE fiche qui répond, écris une phrase complète avec le nom, les dates et le lieu, plus l'information demandée.
text = la phrase, card = le numéro de la fiche. Modèle de phrase : « Le [titre] a lieu [dates] à [lieu]. »
N'ajoute aucune date, aucun nom, aucun chiffre absent de la fiche. Si les fiches ne répondent pas : found = false."""


def phrase_fidele(phrase: str, e: Evenement, question: str) -> bool:
    """Contrôle mécanique : chiffres, mois et noms propres de la phrase doivent exister dans la fiche."""
    permis = set(mots(fiche_en_faits(e)))
    if any(n not in permis for n in re.findall(r"\d+", phrase)):
        return False
    noms_de_mois = {"janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre"}
    if any(m in noms_de_mois and m not in permis for m in mots(phrase)):
        return False
    # Une majuscule en milieu de phrase = un nom propre.
    propres = re.findall(r"(?<=[\w,;:] )[A-ZÀ-Ý][\w-]+", phrase)
    connus = permis | {"ahead"}
    return all(m in connus for p in propres for m in mots(p)) and not injections(phrase)


class Assistant:
    def __init__(self, index: IndexVectoriel, embedder: Embedder, llm: LLM | None = None):
        self.index, self.embedder, self.llm = index, embedder, llm

    def repondre(self, demande: DemandeQuestion, aujourd_hui: date) -> ReponseQuestion:
        debut = time.perf_counter()
        question, alertes = demande.question, []

        def finir(texte, docs=(), champs=(), mode="refusal"):
            # citations et texte viennent des mêmes fiches : une citation ne peut pas désigner une fiche non utilisée.
            citations = [citation(d, c) for d, c in zip(docs, champs)]
            return ReponseQuestion(
                answer=texte, citations=citations, found=bool(citations), mode=mode, warnings=alertes,
                unverified_cited=[c.event_id for c in citations if c.verification_status != "verified"],
                model={"llm": self.llm.nom if self.llm and mode == "llm" else None, "embedding": self.embedder.nom},
                latency_ms=round((time.perf_counter() - debut) * 1000))

        if injections(question):
            alertes.append("prompt_injection_in_question")
            return finir(f"{REFUS} Je réponds seulement aux questions sur les événements du catalogue.")

        compris = comprendre(question, aujourd_hui)
        faits = faits_demandes(question)
        nommes = cibles(question, self.index.evenements())
        if nommes:
            docs = [self.index.lire(f"{e.event_id}:card:0") for e in sorted(nommes, key=lambda e: e.start_date)]
        elif not compris.cherche_un_evenement:
            return finir(f"{REFUS} Je réponds seulement aux questions sur les événements du catalogue.")
        else:
            docs = self._chercher(question, compris, demande, aujourd_hui, alertes)
            faits = [f for f in faits if f.nom == "Prix" and not compris.filtres.is_free]

        # Ceinture et bretelles : l'indexation refuse déjà ces textes.
        suspects = [d for d in docs if injections(passage(d[0]))]
        if suspects:
            alertes.append("prompt_injection_in_source")
            docs = [d for d in docs if d not in suspects]
        if not docs:
            return finir(REFUS)

        if nommes and faits:
            inconnus = [f.nom.lower() for f in faits if not any(f.lire(e) for _, e in docs)]
            faits = [f for f in faits if f.nom.lower() not in inconnus]
            if not faits:
                return finir(f"{REFUS} La fiche « {docs[0][1].title} » existe, mais ne précise pas : {', '.join(inconnus)}.")
            if inconnus:
                alertes.append("missing_in_source: " + ", ".join(inconnus))
        docs = docs[:contexte("fiches_max")]
        if self.llm:
            try:
                redige = self._rediger(question, docs, alertes)
                if redige is not None and redige[1]:
                    return finir(*redige, mode="llm")
                # Le LLM dit « rien trouvé ». On le croit s'il reste dans la question un mot que ni les filtres ni le titre
                # n'expliquent ; sinon les filtres exacts ont raison contre lui.
                inexpliques = set(compris.reste) - {m for _, e in docs for m in mots(e.title)}
                if redige is not None and inexpliques and not faits:
                    return finir(REFUS)
                if redige is not None:
                    alertes.append("llm_refusal_ignored")
            except LLMIndisponible:
                alertes.append("llm_unavailable")
        return finir(*self._assembler(docs, faits, alertes), mode="extractive")

    def _chercher(self, question, compris: QuestionComprise, demande, aujourd_hui, alertes):
        filtres = filtres_par_defaut(compris.filtres, aujourd_hui)
        profil = demande.user_context
        if profil and profil.themes and not filtres.themes:
            filtres = filtres.model_copy(update={"themes": profil.themes})
        docs = [self.index.lire(c) for c, _ in hybride(question, filtres, self.index, self.embedder, 8)]
        if compris.reste:
            # Mots que les filtres n'expliquent pas (« quantique », « Batman »...) : une fiche doit les contenir.
            soutenus = [d for d in docs if set(compris.reste) & set(mots(passage(d[0])))]
            if soutenus:
                docs = soutenus
            elif compris.filtres.themes:
                alertes.append("not_checked: " + ", ".join(compris.reste))
            else:
                return []
        return sorted(docs[:contexte("fiches_max")], key=lambda d: d[1].start_date)

    def _assembler(self, docs, faits, alertes):
        phrases, champs = [], []
        for _, e in docs:
            phrase, utilises = decrire(e)
            for f in faits:
                if v := f.lire(e):
                    phrase += f" {f.nom} : {v}."
                    utilises = utilises + [c for c in f.champs if c not in utilises]
            phrases.append(f"{phrase} [{e.event_id}]")
            champs.append(utilises)
        tete = "" if len(docs) == 1 else f"{len(docs)} événements correspondent :\n"
        non_verifie = next((a for a in alertes if a.startswith("not_checked")), None)
        pied = f"\nJe n'ai pas pu vérifier ce critère dans les fiches : {non_verifie.split(': ')[1]}." if non_verifie else ""
        return tete + "\n".join(("- " if len(docs) > 1 else "") + p for p in phrases) + pied, [d for d, _ in docs], champs

    def _rediger(self, question, docs: list[tuple[RagDocument, Evenement]], alertes):
        """None = réponse du LLM inutilisable, l'appelant passe aux phrases assemblées par le code."""
        fiches = "\n\n".join(f"Fiche {i}\n{fiche_en_faits(e)}" for i, (_, e) in enumerate(docs, 1))
        r = self.llm.generer_json(_CONSIGNES, f"Question : {question}\n\n{fiches}", _SCHEMA)
        if r.get("found") is False:
            return REFUS, [], []
        phrases, utilisees = [], []
        for s in r.get("sentences") or []:
            numero, texte = (s.get("card"), s.get("text")) if isinstance(s, dict) else (None, None)
            if not isinstance(numero, int) or not 1 <= numero <= len(docs) or not isinstance(texte, str) or not texte.strip():
                continue
            doc, e = docs[numero - 1]
            if not phrase_fidele(texte, e, question):
                continue
            if doc not in utilisees:
                utilisees.append(doc)
                if e.verification_status != "verified" and "non vérifié" not in texte:
                    texte = texte.rstrip(". ") + " (fiche non vérifiée)."
            phrases.append(f"{texte.strip()} [{doc.event_id}]")
        ecartees = len(r.get("sentences") or []) - len(phrases)
        if ecartees:
            alertes.append(f"llm_sentences_removed: {ecartees}")
        if not phrases:
            if not ecartees:
                alertes.append("llm_answer_empty")
            return None
        par_id = {d.event_id: e for d, e in docs}
        champs = [[f for fait in FAITS if fait.lire(par_id[d.event_id]) for f in fait.champs] + ["title"] for d in utilisees]
        return "\n".join(phrases), utilisees, champs

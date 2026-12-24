"""Étape 2b — Extraction par règles dans le texte libre (français et anglais), sans LLM."""
import re
from collections import Counter
from typing import Any

from ahead.contrats import Fields
from ahead.qualification.dates import DateTrouvee, trouver_dates
from ahead.qualification.source import SourceAnnonce, champ
from ahead.qualification.structure import est_tiers, sans_annee
from ahead.qualification.tri import NOM_EVENEMENT
from ahead.referentiels import DEVISES, VILLES, pays_dans, sans_accents, villes_dans
from ahead.texte import MOIS_FR, titre_normalise

_CFP = r"call for (?:papers|proposals|speakers|participation)|cfp|appel [àa] (?:communications?|intervenants?|contributions?)|" \
       r"(?:paper|abstract|talk|proposal)s? submissions?|submit (?:a|your) (?:talk|paper|proposal)|soumission"
_REDUIT = r"early[- ]?bird|tarif r[ée]duit|tarif early|blind bird|super early"
_INSCRIPTION = r"registrations?|register|inscriptions?|s'inscrire|inscrivez"
_LIMITE = r"until|before|by|closes?|closing|deadline|ends?|jusqu'au|avant le|cl[ôo]ture|date limite|limite"
# Une date précédée de ces mots n'est pas la date de l'événement.
_PAS_LA_DATE = re.compile(
    rf"(?:{_CFP}|{_REDUIT}|deadlines?|until|before|jusqu'au|avant le|date limite|cl[ôo]tur\w+|closes?|notifications?|"
    r"published|posted|publi[ée] le|updated|mis [àa] jour|copyright|©|last year|l'an dernier|previous edition|"
    r"[ée]dition pr[ée]c[ée]dente|founded|depuis|since)\W*(?:\w+\W+){0,4}$", re.I)

_PRESENTIEL = re.compile(r"\b(in[- ]person|on[- ]?site event|pr[ée]sentiel|en personne)\b", re.I)
_EN_LIGNE = re.compile(
    r"\b((?:online|virtual)[- ](?:only|event|conference|summit|forum|workshop|edition)|"
    r"(?:held|place|join us|live|100 ?%|fully|entirely) (?:fully |entirely )?(?:online|virtually)|"
    r"(?:[ée]v[ée]nement|conf[ée]rence|[ée]dition|enti[èe]rement|100 ?%|tiendra|lieu) (?:en ligne|virtuel(?:le)?)|"
    r"webinaire|webinar)\b", re.I)
_HYBRIDE = re.compile(
    r"\b(hybrid (?:event|conference|format|edition)|hybrid|hybride|(?:in[- ]person|on[- ]?site) (?:and|or|&) (?:online|virtual\w*)|"
    r"(?:online|virtual\w*) (?:and|or|&|\+) (?:in[- ]person|on[- ]?site)|\w+,? (?:and|or|&|\+|oder|und) online(?! (?:and|or|shop|store|form))|en pr[ée]sentiel et en ligne)\b", re.I)
_ANNULE = re.compile(r"\b((?:event|conference|summit|edition|[ée]v[ée]nement|conf[ée]rence|[ée]dition|sommet|salon)\b[^.\n]{0,60}?"
                     r"\b(?:is|has been|was|est|a [ée]t[ée])\s+(?:cancell?ed|annul[ée]e?)|cancell?ed event)\b", re.I)
_REPORTE = re.compile(r"\b((?:event|conference|summit|edition|[ée]v[ée]nement|conf[ée]rence|[ée]dition|sommet|salon)\b[^.\n]{0,60}?"
                      r"\b(?:is|has been|was|est|a [ée]t[ée])\s+(?:postponed|report[ée]e?))\b", re.I)
_GRATUIT = re.compile(r"\b(free (?:admission|entry|event|of charge|to attend|registration|tickets?)|entr[ée]e (?:libre|gratuite)|"
                      r"inscription gratuite|gratuit(?:e)? (?:pour tous|sur inscription|et ouvert)|[ée]v[ée]nement gratuit|gratuit TTC)\b", re.I)
_SYMBOLES = {"€": "EUR", "£": "GBP", "₹": "INR", "₦": "NGN"}
_MONTANT = r"\d{1,3}(?:[ ,.\u00a0\u202f]\d{3})+(?:\.\d\d)?|\d+(?:[.,]\d\d)?"
_PRIX = re.compile(rf"(?:(?P<s1>[€£₹₦]|\b(?:EUR|USD|GBP|CHF|CAD|AUD|SGD|AED|ZAR|MAD|XOF|XAF)\b)\s?(?P<v1>{_MONTANT}))|"
                   rf"(?:(?P<v2>{_MONTANT})\s?(?P<s2>[€£₹₦]|(?:EUR|USD|GBP|CHF|CAD|AUD|SGD|AED|ZAR|MAD|XOF|XAF|F ?CFA|euros?)\b))", re.I)
_CONTEXTE_PRIX = re.compile(r"\b(tickets?|billets?|pass(?:es)?|price|prix|tarifs?|fees?|cost|from|[àa] partir de|registration|inscription|early)\b", re.I)
_CFA_CENTRE = {"CM", "GA", "CG", "TD", "CF", "GQ"}
_CFA_OUEST = {"SN", "CI", "ML", "BJ", "TG", "NE", "BF", "GW"}


def date_du_titre(titre: str) -> DateTrouvee | None:
    """« GTC 2027 | March 15–18 » : jour et année sont tous deux écrits, mais séparés. Une seule année possible."""
    annees = set(re.findall(r"\b20\d\d\b", titre))
    if len(annees) != 1 or any(d.precision == "day" for d in trouver_dates(titre)):
        return None
    annee = annees.pop()
    sans = re.sub(r"\b20\d\d\b", " " * 4, titre)
    for m in re.finditer(r"[^|()·•]+", sans):
        for d in trouver_dates(m.group(0).rstrip(" ,.—–-") + " " + annee):
            if d.precision == "day":
                jours = d.extrait[: -len(annee)].strip()
                i, j = titre.find(jours), titre.find(annee)
                extrait = titre[min(i, j):max(i + len(jours), j + 4)]
                return DateTrouvee(d.debut, d.fin, "day", extrait, min(i, j)) if i >= 0 else None
    return None


def date_de_l_evenement(source: SourceAnnonce) -> tuple[DateTrouvee | None, list[DateTrouvee]]:
    """La meilleure date candidate, et toutes les dates du texte qui pourraient être celle de l'événement."""
    texte = source.texte
    candidates = [d for d in trouver_dates(texte) if not _PAS_LA_DATE.search(texte[max(0, d.position - 70):d.position])]
    if en_titre := date_du_titre(source.titre):
        return en_titre, [en_titre, *candidates]
    if not candidates:
        return None, []
    repetitions = Counter((d.debut, d.precision) for d in candidates)

    def note(d: DateTrouvee):
        n = {"day": 3, "month": 1, "quarter": 0}[d.precision]
        n += 3 if d.fin and d.fin != d.debut else 0              # « du 8 au 10 avril » : typique d'un événement
        n += 2 if d.position < len(source.titre) + 400 else 0    # annoncée en tête de page
        n += min(repetitions[d.debut, d.precision] - 1, 2)
        n += 1 if d.debut >= source.raw.collected_at.date() else 0
        return n, -d.position
    return max(candidates, key=note), candidates


_TITRES_VIDES = set("home homepage accueil page welcome bienvenue conference conferences event events summit the of and "
                    "official website site programme program agenda".split()) | {sans_accents(m) for m in MOIS_FR}


def _nomme_un_evenement(morceau: str) -> bool:
    """Faux pour « Home », « 2027 Conference », « Paris », « 7 - 9 December »."""
    normal = titre_normalise(morceau)
    return bool({m for m in normal.split() if not m.isdigit()} - _TITRES_VIDES) and normal not in VILLES


def _titre(source: SourceAnnonce):
    """Le morceau du <title> qui ressemble à un nom d'événement (« Home | Dutch AI Conference 2027 »)."""
    morceaux = [m.strip() for m in re.split(r"\s+[|–—·•:-]\s+|\s*[|•»]\s*|: ", source.titre) if m.strip()]
    if not morceaux:
        return None
    # « Home », « Conference », « 2027 » : rien d'officiel là-dedans.
    morceaux = [m for m in morceaux if _nomme_un_evenement(m)]
    if not morceaux:
        return None
    avec_nom = [m for m in morceaux if NOM_EVENEMENT.search(m) or re.search(r"\b20\d\d\b", m)]
    choisi = (avec_nom or morceaux)[0]
    if len(choisi) > 120:
        return None
    return champ(sans_annee(choisi), choisi, 0.8 if avec_nom and len(morceaux) <= 3 else 0.6, "rule")


def _montant(brut: str) -> float:
    brut = re.sub(r"[ \u00a0\u202f]", "", brut)
    if re.search(r"[.,]\d{3}(?:\D|$)", brut):
        brut = re.sub(r"[.,](?=\d{3})", "", brut)
    return float(brut.replace(",", "."))


def _prix(texte: str, pays: str | None) -> dict[str, Any]:
    trouves = []
    for m in _PRIX.finditer(texte):
        if not _CONTEXTE_PRIX.search(texte[max(0, m.start() - 60):m.end() + 30]):
            continue   # « 2 M€ levés » n'est pas un tarif
        if re.match(r"\s?(?:[kKmM]\b|millions?|milliards?|billion)", texte[m.end():]):
            continue
        symbole = (m["s1"] or m["s2"]).upper().replace(" ", "")
        if symbole == "FCFA":
            symbole = "XAF" if pays in _CFA_CENTRE else "XOF" if pays in _CFA_OUEST else ""
        devise = _SYMBOLES.get(symbole, "EUR" if symbole.startswith("EURO") else symbole)
        if devise in DEVISES:
            trouves.append((_montant(m["v1"] or m["v2"]), devise, m.group(0)))
    if not trouves or len({d for _, d, _ in trouves}) > 1:
        return {}      # plusieurs devises : un humain tranchera
    bas, haut = min(trouves), max(trouves)
    if haut[0] == 0:
        return {}
    f = {"is_free": champ(False, haut[2], 0.85, "rule"), "access_type": champ("paid", haut[2], 0.8, "rule"),
         "price_min": champ(bas[0], bas[2], 0.75, "rule"), "currency": champ(bas[1], bas[2], 0.85, "rule")}
    if haut[0] > bas[0]:
        f["price_max"] = champ(haut[0], haut[2], 0.7, "rule")
    return f


def _date_limite(texte: str, sujet: str, dates: list[DateTrouvee]):
    """Date précise qui suit « sujet ... jusqu'au / before / deadline », dans la même phrase."""
    for d in dates:
        avant = re.split(r"[.!?]\s", texte[max(0, d.position - 110):d.position])[-1]
        if d.precision == "day" and d.fin is None and re.search(rf"\b(?:{sujet})\b", avant, re.I) \
                and re.search(rf"\b(?:{_LIMITE})\b\W*(?:\w+\W+){{0,4}}$", avant, re.I):
            return champ(d.debut, d.extrait, 0.8, "rule")
    return None


def extraire_regles(source: SourceAnnonce) -> Fields:
    texte, f = source.texte, {}
    if texte:
        if t := _titre(source):
            f["title"] = t
        if m := re.search(r"\b(\d{1,3})(?:st|nd|rd|th|e|[èe]me) (?:annual |international )?(?:edition|[ée]dition|annual)\b", texte, re.I):
            f["edition_number"] = champ(int(m.group(1)), m.group(0), 0.85, "rule")

        toutes = trouver_dates(texte)
        meilleure, _ = date_de_l_evenement(source)
        if meilleure:
            sure = 0.88 if meilleure.fin or len(toutes) == 1 else 0.75
            f["start_date"] = champ(meilleure.debut, meilleure.extrait, sure, "rule")
            f["date_precision"] = champ(meilleure.precision, meilleure.extrait, 0.9, "rule")
            f["date_text_raw"] = champ(meilleure.extrait, meilleure.extrait, 0.9, "rule")
            f["edition_year"] = champ(meilleure.debut.year, meilleure.extrait, 0.9, "rule")
            if meilleure.fin:
                f["end_date"] = champ(meilleure.fin, meilleure.extrait, sure, "rule")
        for nom, sujet in (("cfp_deadline", _CFP), ("early_bird_deadline", _REDUIT), ("registration_deadline", _INSCRIPTION)):
            if limite := _date_limite(texte, sujet, toutes):
                f[nom] = limite

        f |= _lieu(source, meilleure.position if meilleure else 0)
        f |= _format(texte, "city" in f)
        for motif, statut in ((_ANNULE, "cancelled"), (_REPORTE, "postponed")):
            if m := motif.search(texte):
                f["event_status"] = champ(statut, m.group(0), 0.85, "rule")
        f |= _prix(texte, f["country_code"].value if "country_code" in f else None)
        if (m := _GRATUIT.search(texte)) and "is_free" not in f:
            f["is_free"] = champ(True, m.group(0), 0.8, "rule")
        if m := re.search(r"\b(?:organis[ée]e? par|organi[sz]ed by|hosted by)\s+((?:l'|la |le |les |the )?(?:association |company )?"
                          r"[A-ZÀ-Ý][\w&'’.-]*(?:\s+(?:de |du |of |and |& )?[A-ZÀ-Ý][\w&'’-]*){0,5})", texte):
            nom = re.sub(r"^(?:l'|la |le |les |the )", "", m.group(1)).rstrip(".")
            f["organizers"] = champ([{"name": nom}], m.group(0), 0.75, "rule")

    # La page collectée est-elle le site officiel ? On le suppose avec prudence, jamais pour un tiers.
    if not est_tiers(source.url) and source.raw.access_method != "json_file":
        f["official_url"] = champ(source.url, source.url, 0.85 if source.donnees else 0.75, "rule")
    return Fields(**f)


def _lieu(source: SourceAnnonce, pres_de: int) -> dict[str, Any]:
    texte, f = source.texte, {}
    villes = villes_dans(texte)
    if villes:
        # La ville citée le plus près de la date de l'événement ; confiance moindre s'il y en a plusieurs.
        cle, extrait, position = min(villes, key=lambda v: abs(v[2] - pres_de))
        _, pays, fuseau = VILLES[cle]
        nom = extrait.title() if extrait.isupper() else extrait     # tel qu'écrit dans la source
        seule = len({VILLES[v[0]][1:] for v in villes}) == 1
        f["city"] = champ(nom, extrait, 0.88 if seule else 0.7, "rule")
        cites = {c for c in pays_dans(texte)}
        explicite = next((e for n, e, _ in cites if _code(n) == pays), None)
        f["country_code"] = champ(pays, explicite or extrait, (0.95 if explicite else 0.85) if seule else 0.7, "rule")
        f["timezone"] = champ(fuseau, extrait, 0.85 if seule else 0.7, "rule")
    elif pays := pays_dans(texte):
        if len({_code(p[0]) for p in pays}) == 1:
            f["country_code"] = champ(_code(pays[0][0]), pays[0][1], 0.7, "rule")
    return f


def _code(nom_plat: str) -> str:
    from ahead.referentiels import PAYS_PAR_NOM
    return PAYS_PAR_NOM[nom_plat]


def _format(texte: str, a_une_ville: bool) -> dict[str, Any]:
    if m := _HYBRIDE.search(texte):
        return {"event_format": champ("hybrid", m.group(0), 0.85, "rule")}
    if (m := _EN_LIGNE.search(texte)) and not a_une_ville:
        return {"event_format": champ("online", m.group(0), 0.85, "rule")}
    if m := _PRESENTIEL.search(texte):
        return {"event_format": champ("in_person", m.group(0), 0.85, "rule")}
    return {}

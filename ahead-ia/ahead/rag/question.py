"""Comprendre une question : quels filtres exacts contient-elle, et quels mots restent inexpliqués ?"""
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta

from ahead.contrats import Filtres
from ahead.qualification.dates import trouver_dates
from ahead.referentiels import MOTIFS_THEMES, PAYS_PAR_NOM, VILLES, pays_dans, sans_accents, villes_dans
from ahead.texte import MOIS_FR, mots

_CONTINENTS = {
    "africa": r"afri(?:que|ca|cain\w*|can)", "europe": r"europ(?:e|een\w*|ean)", "asia": r"asi(?:e|a|atique\w*|an)",
    "north_america": r"amerique du nord|north america", "south_america": r"amerique (?:du sud|latine)|(?:south|latin) america",
    "oceania": r"oceani[ea]", "middle_east": r"moyen[- ]orient|middle east",
}
_TYPES = {"trade_show": r"salons?|trade ?shows?|expos?", "summit": r"sommets?|summits?", "forum": r"forums?",
          "scientific": r"scientifiques?|congres|colloques?|symposiums?"}
_FORMATS = {"online": r"en ligne|online|a distance|virtuel(?:le)?s?|webinaires?", "hybrid": r"hybrides?|hybrid",
            "in_person": r"presentiel(?:le)?s?|sur place|in person"}
_SAISONS = {"printemps|spring": (3, 5), "ete|summer": (6, 8), "automne|autumn": (9, 11), "hiver|winter": (12, 2)}
# Mots qui montrent qu'on cherche un événement (sinon la question est hors sujet).
INTENTION = re.compile(r"\b(evenements?|events?|conferences?|confs?|salons?|sommets?|summits?|forums?|congres|colloques?|"
                       r"symposiums?|expos?|rencontres?|meetings?|webinaires?|hackathons?|meetups?)\b")
_VIDES = set("""a ai ait au aucun aura aux avec avoir ce ces cet cette comment d dans de des dois du elle en es est et etre eu
eux il ils j je l la le les leur lieu m ma me mes moi mon n ne nous on ont ou par pas pendant peut plus pour pourrait prevu prevus prevue
prevues prochain prochaine prochains prochaines puis qu quand que quel quelle quelles quels qui quoi s sa sans se sera ses si son sont
sur t te tenir tient toi ton tous tout toute toutes tu un une va vers veux voir vont vous y cherche chercher trouve trouver donne donner
liste lister montre dis dire connais existe interessant interessants aller assister participer suivre porte portent parle parlent concernant
sujet sujets theme themes autour lies liee liees annee mois semaine jour date dates moment organise organises organisee organisees
the an and any are at be by can do does for find from give have how i in is it list me my of on or show tell that there this to
what when where which who will with about upcoming next tech technologique technologiques technologie technologies numerique ville pays
grand grands grande grandes debut fin entre avant apres jusqu avril gratuit gratuits gratuite gratuites free ahead catalogue fiche""".split())


@dataclass
class QuestionComprise:
    filtres: Filtres
    reste: list[str] = field(default_factory=list)   # mots porteurs de sens non traduits en filtre
    cherche_un_evenement: bool = False


def _periode(texte: str, plat: str, aujourd_hui: date) -> tuple[date | None, date | None, str]:
    """Renvoie (début, fin, texte restant). Sans année, « en mars » désigne le prochain mois de mars."""
    # « entre avril et juin 2027 » : l'année vaut pour les deux mois.
    noms = {sans_accents(m): i for i, m in enumerate(MOIS_FR, 1)}
    un_mois = "|".join(noms)
    if m := re.search(rf"\b(?:entre |de |d')?({un_mois}) (?:et|a|au|-) ({un_mois}) (20\d\d)\b", plat):
        m1, m2, a = noms[m.group(1)], noms[m.group(2)], int(m.group(3))
        return date(a - (m1 > m2), m1, 1), date(a, m2, monthrange(a, m2)[1]), plat.replace(m.group(0), " ")
    dates = trouver_dates(texte)
    if dates:
        d, f = dates[0], dates[-1]
        dernier = f.fin or f.debut
        if f.precision == "month":
            dernier = dernier.replace(day=monthrange(dernier.year, dernier.month)[1])
        elif f.precision == "quarter":
            dernier = date(dernier.year, dernier.month + 2, monthrange(dernier.year, dernier.month + 2)[1])
        for x in dates:
            plat = plat.replace(sans_accents(x.extrait).lower(), " ")
        debut = d.debut
        if len(dates) == 1 and re.search(r"\b(?:apres|a partir de|des|after|from|depuis)\s*(?:le )?\s*$", plat[:max(0, d.position)]):
            return debut, None, plat
        if len(dates) == 1 and re.search(r"\b(?:avant|jusqu'a|jusqu'au|before|until)\s*(?:le )?\s*$", plat[:max(0, d.position)]):
            return aujourd_hui, debut, plat
        return debut, dernier, plat

    annee = re.search(r"\b(20\d\d)\b", plat)
    for motif, (m1, m2) in _SAISONS.items():
        if s := re.search(rf"\b(?:au |en |l'|cet |this |in )?(?:{motif})\b(?: 20\d\d)?", plat):
            a = int(annee.group(1)) if annee else aujourd_hui.year
            fin = lambda a: date(a + (m2 < m1), m2, monthrange(a + (m2 < m1), m2)[1])
            if not annee and fin(a) < aujourd_hui:
                a += 1
            return date(a, m1, 1), fin(a), plat.replace(s.group(0), " ")
    cites = [(noms[m.group(1)], m.group(0)) for m in
             re.finditer(r"\b(?:en |de |entre |et |a |fin |debut |mi-)*(" + un_mois + r")\b", plat)]
    if cites:
        a1 = aujourd_hui.year + (cites[0][0] < aujourd_hui.month)
        a2 = a1 + (cites[-1][0] < cites[0][0])
        for _, extrait in cites:
            plat = plat.replace(extrait, " ")
        return date(a1, cites[0][0], 1), date(a2, cites[-1][0], monthrange(a2, cites[-1][0])[1]), plat
    relatifs = [(r"(?:l'annee prochaine|next year)", date(aujourd_hui.year + 1, 1, 1), date(aujourd_hui.year + 1, 12, 31)),
                (r"(?:cette annee|this year)", aujourd_hui, date(aujourd_hui.year, 12, 31)),
                (r"(?:bientot|soon|prochainement)", aujourd_hui, aujourd_hui + timedelta(days=60))]
    m = aujourd_hui.month % 12 + 1
    a = aujourd_hui.year + (m == 1)
    relatifs += [(r"(?:le mois prochain|next month)", date(a, m, 1), date(a, m, monthrange(a, m)[1])),
                 (r"(?:ce mois-ci|ce mois|this month)", aujourd_hui,
                  aujourd_hui.replace(day=monthrange(aujourd_hui.year, aujourd_hui.month)[1]))]
    for motif, d, f in relatifs:
        if x := re.search(rf"\b{motif}", plat):
            return d, f, plat.replace(x.group(0), " ")
    if annee:
        a = int(annee.group(1))
        return date(a, 1, 1), date(a, 12, 31), plat.replace(annee.group(1), " ")
    return None, None, plat


def comprendre(question: str, aujourd_hui: date) -> QuestionComprise:
    plat = sans_accents(question).lower().replace("’", "'")
    intention = bool(INTENTION.search(plat))
    debut, fin, plat = _periode(question, plat, aujourd_hui)
    f: dict = {"date_from": debut, "date_to": fin}

    # Dans une question, on accepte les noms propres sans majuscule (« conférences à berlin »).
    titre = question.title()
    villes = {VILLES[c][0]: c for c, _, _ in villes_dans(titre)}
    pays = {PAYS_PAR_NOM[c]: c for c, _, _ in pays_dans(titre)} if not villes else {}
    f["city"] = _toutes_les_ecritures(villes.values())
    f["country_code"] = list(pays)
    for cle in [*villes.values(), *(c for c, _, _ in pays_dans(titre))]:
        plat = re.sub(rf"\b{re.escape(cle)}\b", " ", plat)

    for nom, table in (("continent", _CONTINENTS), ("event_type", _TYPES), ("event_format", _FORMATS)):
        f[nom] = []
        for code, motif in table.items():
            if re.search(rf"\b(?:{motif})\b", plat):
                f[nom].append(code)
                plat = re.sub(rf"\b(?:{motif})\b", " ", plat)
    if re.search(r"\b(?:gratuit\w*|free)\b", plat):
        f["is_free"] = True
    f["themes"] = [t for t, m in MOTIFS_THEMES.items() if m.search(question)]
    for t in f["themes"]:
        for x in MOTIFS_THEMES[t].findall(question):
            plat = plat.replace(sans_accents(x).lower(), " ")
    plat = INTENTION.sub(" ", plat)
    reste = [m for m in dict.fromkeys(mots(plat)) if m not in _VIDES and len(m) > 1 and not m.isdigit()]
    return QuestionComprise(Filtres(**f), reste, intention)


def _toutes_les_ecritures(cles) -> list[str]:
    """« Londres » doit aussi trouver « London » : mêmes pays et fuseau ne suffisent pas, d'où cette petite table."""
    groupes = [{"londres", "london"}, {"bruxelles", "brussels"}, {"geneve", "geneva"}, {"barcelone", "barcelona"},
               {"lisbonne", "lisbon"}, {"copenhague", "copenhagen"}, {"varsovie", "warsaw"}, {"pekin", "beijing"},
               {"le caire", "cairo"}, {"le cap", "cape town"}, {"alger", "algiers"}, {"bangalore", "bengaluru"},
               {"singapour", "singapore"}, {"riyad", "riyadh"}, {"new york", "new york city"}, {"delhi", "new delhi"}]
    resultat = set()
    for c in cles:
        resultat |= next((g for g in groupes if c in g), {c})
    return sorted(resultat)

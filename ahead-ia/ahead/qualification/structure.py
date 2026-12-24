"""Étape 2a — Extraction depuis les données structurées (JSON-LD schema.org/Event ou item Confs.tech)."""
import re
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from ahead.contrats import Fields
from ahead.qualification.source import SourceAnnonce, champ, extrait_json
from ahead.referentiels import DEVISES, VILLES, code_pays, ville_simple

# Pages qui vendent ou annoncent l'événement des autres : jamais un « site officiel » sûr.
DOMAINES_TIERS = ("eventbrite.", "weezevent.", "meetup.com", "lu.ma", "luma.com", "linkedin.com", "facebook.com",
                  "github.com", "10times.com", "allevents.in", "twitter.com", "x.com")


def est_tiers(url: str) -> bool:
    hote = urlparse(url).netloc.lower()
    return any(d in hote for d in DOMAINES_TIERS)


def _est_event(o: Any) -> bool:
    types = o.get("@type") if isinstance(o, dict) else None
    types = types if isinstance(types, list) else [types]
    return any(isinstance(t, str) and t.split("/")[-1].endswith("Event") for t in types)


def objet_evenement(donnees: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Trouve l'objet « événement ». Renvoie (objet, format) avec format = jsonld, confs_tech ou ''."""
    file = [donnees]
    while file:
        o = file.pop(0)
        if isinstance(o, list):
            file.extend(o)
        elif isinstance(o, dict):
            if _est_event(o):
                return o, "jsonld"
            file.extend(v for k, v in o.items() if k in ("@graph", "mainEntity", "itemListElement", "item", "events"))
    if donnees.get("name") and donnees.get("startDate") and "url" in donnees:
        return donnees, "confs_tech"
    return None, ""


def _jour(texte: Any) -> date | None:
    """2027-03-16 ou 2027-03-16T09:00:00+01:00 -> date locale. Autre chose -> None."""
    try:
        return date.fromisoformat(str(texte)[:10])
    except ValueError:
        return None


def _en_heure_locale(texte: Any, fuseau: str | None) -> Any:
    """« 2027-03-09T23:00:00Z » à Zurich, c'est déjà le 10 mars. Seules les heures données en UTC sont converties."""
    if not fuseau or not re.search(r"T\d\d:\d\d.*(?:Z|\+00:?00)$", str(texte)):
        return texte
    try:
        return datetime.fromisoformat(str(texte)).astimezone(ZoneInfo(fuseau)).isoformat()
    except (ValueError, KeyError):
        return texte


def _fuseau(o: dict) -> str | None:
    lieu = _premier(o.get("location"))
    adresse = _premier(lieu.get("address")) if isinstance(lieu, dict) else None
    ville = adresse.get("addressLocality") if isinstance(adresse, dict) else None
    connue = VILLES.get(ville_simple(ville)) if isinstance(ville, str) else None
    return connue[2] if connue else None


def _heure(texte: Any) -> str | None:
    m = re.match(r"\d{4}-\d\d-\d\dT(\d\d:\d\d)", str(texte))
    return m.group(1) if m and m.group(1) != "00:00" else None


def _premier(x: Any) -> Any:
    return x[0] if isinstance(x, list) and x else x


def sans_annee(titre: str) -> str:
    """Le titre officiel s'écrit sans l'année quand elle est dans edition_year (Annexe A §3.2)."""
    court = re.sub(r"[\s,\-–(]*\b20\d{2}\b\)?\s*$", "", titre).strip()
    return court or titre.strip()


def extraire_structure(source: SourceAnnonce) -> Fields:
    o, genre = objet_evenement(source.donnees)
    if not o:
        return Fields()
    f: dict[str, Any] = {}

    def poser(nom, valeur, cle, brut=None, confiance=0.98, dans=None):
        if valeur not in (None, "", []):
            dans = o if dans is None else dans
            f[nom] = champ(valeur, extrait_json(cle, dans[cle] if brut is None else brut), confiance, "structured_data")

    if isinstance(o.get("name"), str):
        poser("title", sans_annee(o["name"]), "name")
    fuseau = _fuseau(o)
    debut_local, fin_local = (_en_heure_locale(o.get(k), fuseau) for k in ("startDate", "endDate"))
    debut, fin = _jour(debut_local), _jour(fin_local)
    if debut and fin and fin > debut and str(fin_local)[11:16] == "00:00" and "T" in str(o.get("endDate")):
        fin -= timedelta(days=1)     # « se termine à minuit » : la veille est le dernier jour
    if debut:
        poser("start_date", debut, "startDate")
        poser("date_precision", "day", "startDate")
        poser("edition_year", debut.year, "startDate")
        poser("start_time", _heure(debut_local), "startDate")
    if fin:
        poser("end_date", fin, "endDate")
        poser("end_time", _heure(fin_local), "endDate")
    url = o.get("url")
    if isinstance(url, str) and url.startswith("http"):
        poser("official_url", url, "url", confiance=0.5 if est_tiers(url) else 0.95)

    if genre == "confs_tech":
        _confs_tech(o, poser)
    else:
        _jsonld(o, poser, source)
    return Fields(**f)


def _confs_tech(o, poser):
    ville, en_ligne = o.get("city"), bool(o.get("online"))
    if ville:
        poser("city", re.sub(r",\s*[A-Z]{2}$", "", ville), "city")
    poser("country_code", code_pays(o.get("country")), "country")
    if en_ligne:
        poser("event_format", "hybrid" if ville else "online", "online")
    elif ville:
        poser("event_format", "in_person", "city", confiance=0.9)
    langues = [x.strip().lower() for x in str(o.get("locales") or "").split(",") if re.fullmatch(r"\s*[A-Za-z]{2}\s*", x)]
    if langues:
        poser("languages", langues, "locales")
    poser("cfp_deadline", _jour(o.get("cfpEndDate")), "cfpEndDate")


def _jsonld(o, poser, source):
    lieux = o.get("location") if isinstance(o.get("location"), list) else [o.get("location")]
    physique = next((l for l in lieux if isinstance(l, dict) and l.get("@type") != "VirtualLocation"), None)
    virtuel = next((l for l in lieux if isinstance(l, dict) and l.get("@type") == "VirtualLocation"), None)
    if physique:
        if isinstance(physique.get("name"), str):
            poser("venue_name", physique["name"].strip(), "name", dans=physique, confiance=0.95)
        adresse = _premier(physique.get("address"))
        if isinstance(adresse, dict):
            for nom, cle in (("city", "addressLocality"), ("region", "addressRegion"), ("address", "streetAddress")):
                if isinstance(adresse.get(cle), str):
                    valeur = adresse[cle].strip()
                    # « San Diego, California » : la ville seule ; la région a son propre champ.
                    poser(nom, valeur.split(",")[0].strip() if nom == "city" else valeur, cle, dans=adresse)
            pays = adresse.get("addressCountry")
            nom_pays = pays.get("name") if isinstance(pays, dict) else pays
            if isinstance(nom_pays, str):
                poser("country_code", code_pays(nom_pays), "addressCountry", dans=adresse)
    if virtuel and isinstance(virtuel.get("url"), str):
        poser("online_url", virtuel["url"], "url", dans=virtuel)

    mode = str(o.get("eventAttendanceMode") or "")
    for fin_mode, valeur in (("OfflineEventAttendanceMode", "in_person"), ("OnlineEventAttendanceMode", "online"),
                             ("MixedEventAttendanceMode", "hybrid")):
        if mode.endswith(fin_mode):
            poser("event_format", valeur, "eventAttendanceMode")
    statut = str(o.get("eventStatus") or "")
    for fin_statut, valeur in (("EventCancelled", "cancelled"), ("EventPostponed", "postponed"),
                               ("EventRescheduled", "postponed"), ("EventScheduled", "scheduled")):
        if statut.endswith(fin_statut):
            poser("event_status", valeur, "eventStatus")

    organisateurs = o.get("organizer") if isinstance(o.get("organizer"), list) else [o.get("organizer")]
    noms = [{"name": x["name"], "url": x.get("url") if isinstance(x.get("url"), str) else None}
            for x in organisateurs if isinstance(x, dict) and isinstance(x.get("name"), str) and x["name"].strip()]
    poser("organizers", noms, "organizer")
    artistes = o.get("performer") if isinstance(o.get("performer"), list) else [o.get("performer")]
    poser("speakers", [{"name": x["name"], "title": x.get("jobTitle") if isinstance(x.get("jobTitle"), str) else None,
                        "source_url": source.url}
                       for x in artistes if isinstance(x, dict) and x.get("@type") == "Person" and x.get("name")], "performer")
    langue = o.get("inLanguage")
    if isinstance(langue, str) and re.match(r"[a-z]{2}\b", langue):
        poser("languages", [langue[:2]], "inLanguage")
    if o.get("isAccessibleForFree") is True:
        poser("is_free", True, "isAccessibleForFree")
    _prix(o, poser)


def _nombre(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _prix(o, poser):
    offres = [x for x in (o.get("offers") if isinstance(o.get("offers"), list) else [o.get("offers")])
              if isinstance(x, dict)]
    prix = [(v, cle, x) for x in offres for cle in ("price", "lowPrice", "highPrice")
            if (v := _nombre(x.get(cle))) is not None]
    if not prix:
        return
    bas, haut = min(prix, key=lambda p: p[0]), max(prix, key=lambda p: p[0])
    if haut[0] == 0:
        poser("is_free", True, haut[1], dans=haut[2])
        return
    poser("is_free", False, haut[1], dans=haut[2])
    poser("access_type", "paid", haut[1], dans=haut[2])
    devise = next((x["priceCurrency"] for x in offres if x.get("priceCurrency") in DEVISES), None)
    if devise:  # un prix sans devise ne veut rien dire : on ne le garde pas
        payants = [p for p in prix if p[0] > 0]
        bas = min(payants, key=lambda p: p[0])
        poser("price_min", bas[0], bas[1], dans=bas[2])
        if haut[0] > bas[0]:
            poser("price_max", haut[0], haut[1], dans=haut[2])
        avec = next(x for x in offres if x.get("priceCurrency") == devise)
        poser("currency", devise, "priceCurrency", dans=avec)

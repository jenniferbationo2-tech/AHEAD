"""
Petit simulateur de la collecte d'Élie : transforme une liste d'adresses en annonces brutes C1.
Il sert UNIQUEMENT à constituer le jeu de référence ; ce n'est pas le collecteur du produit.

Usage (depuis ahead-ia) :
    python -m outils.collecter_exemples liste.jsonl sortie.jsonl      # liste : {"url": ..., "source_id": ...} par ligne

Règles (Annexe A §6) : robots.txt lu avant chaque page et respecté, une seule page par adresse, User-Agent générique,
aucun contournement (une page qui refuse est simplement absente), e-mails et téléphones masqués,
texte limité aux 3 000 premiers caractères. Le statut des CGU de chaque site reste à vérifier par un humain.
"""
import hashlib
import json
import re
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from ahead.config import utiliser_certificats_du_systeme
from ahead.contrats import RawAnnouncement
from ahead.qualification.structure import objet_evenement
from ahead.rag.document import _COORDONNEES

AGENT, VERSION, TAILLE = "AHEAD-Bot/0.1", "collecter_exemples@1.0.0", 3000
_IGNORES = {"script", "style", "nav", "footer", "noscript", "svg", "template", "form", "iframe"}
_BLOCS = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "section", "article", "tr", "td", "header"}


class _Lecteur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titre, self.texte, self.jsonld, self.langue = "", [], [], None
        self._pile, self._dans_titre, self._ld = 0, False, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html" and a.get("lang"):
            self.langue = a["lang"][:2].lower()
        if tag == "script" and "ld+json" in (a.get("type") or ""):
            self._ld = ""
        if tag in _IGNORES:
            self._pile += 1
        self._dans_titre = tag == "title" and not self.titre
        if tag in _BLOCS:
            self.texte.append("\n")

    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None:
            self.jsonld.append(self._ld)
            self._ld = None
        if tag in _IGNORES and self._pile:
            self._pile -= 1
        if tag == "title":
            self._dans_titre = False
        if tag in _BLOCS:
            self.texte.append("\n")

    def handle_data(self, data):
        if self._ld is not None:
            self._ld += data
        elif self._dans_titre:
            self.titre += data
        elif not self._pile:
            self.texte.append(data)


def lire_page(html: str) -> tuple[str, str, dict | None, str | None]:
    lecteur = _Lecteur()
    lecteur.feed(html)
    lignes = [" ".join(l.split()) for l in "".join(lecteur.texte).split("\n")]
    texte = "\n".join(l for l in lignes if l)
    donnees = None
    for bloc in lecteur.jsonld:
        try:
            brut = json.loads(bloc)
        except json.JSONDecodeError:
            continue
        objet, _ = objet_evenement(brut if isinstance(brut, dict) else {"@graph": brut})
        if objet:
            donnees = objet
            break
    return " ".join(lecteur.titre.split()), texte, donnees, lecteur.langue


def masquer(x):
    """Masque e-mails et téléphones dans un texte, ou dans tous les textes d'un objet JSON."""
    if isinstance(x, str):
        return _COORDONNEES.sub("[masqué]", x)
    if isinstance(x, dict):
        return {k: masquer(v) for k, v in x.items()}
    return [masquer(v) for v in x] if isinstance(x, list) else x


def collecter(entree: dict) -> tuple[dict, RawAnnouncement | str]:
    """Renvoie (entrée, annonce) ou (entrée, raison de l'échec)."""
    url = entree["url"]
    racine = "{0.scheme}://{0.netloc}".format(urlparse(url))
    try:
        with httpx.Client(headers={"User-Agent": AGENT}, follow_redirects=True, timeout=12) as client:
            robots = RobotFileParser()
            r = client.get(racine + "/robots.txt")
            robots.parse(r.text.splitlines() if r.status_code == 200 and "<html" not in r.text[:500].lower() else [])
            if r.status_code in (401, 403) or not robots.can_fetch(AGENT, url):
                return entree, "robots.txt interdit"
            page = client.get(url)
        if page.status_code != 200 or "html" not in page.headers.get("content-type", ""):
            return entree, f"HTTP {page.status_code}"
    except httpx.HTTPError as e:
        return entree, type(e).__name__
    titre, texte, donnees, langue = lire_page(page.text)
    texte = masquer(texte)[:TAILLE]
    if donnees:
        # On ne garde pas les longues descriptions recopiées (droit d'auteur) ni les images.
        donnees = masquer({k: v for k, v in donnees.items() if k not in ("description", "image")})
    if len(texte) < 80 and not donnees:
        return entree, "page vide (JavaScript ?)"
    contenu = texte + json.dumps(donnees, ensure_ascii=False, sort_keys=True)
    return entree, RawAnnouncement(
        raw_id=uuid.uuid5(uuid.NAMESPACE_URL, url), source_id=entree.get("source_id", "src_site_officiel"), source_url=url,
        access_method="jsonld" if donnees else "html", collected_at=datetime.now(timezone.utc).replace(microsecond=0),
        http_status=200, language=langue if langue and re.fullmatch("[a-z]{2}", langue) else None,
        raw_title=masquer(titre)[:300] or None, raw_text=texte or None, structured_data=donnees,
        content_hash="sha256:" + hashlib.sha256(contenu.encode()).hexdigest(), collector_version=VERSION, robots_allowed=True)


def main():
    utiliser_certificats_du_systeme()
    entrees = [json.loads(l) for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.strip()]
    vus, uniques = set(), []
    for e in entrees:   # une page par site : aucun serveur ne reçoit plus de deux requêtes
        hote = urlparse(e["url"]).netloc
        if hote not in vus or e.get("meme_site"):
            vus.add(hote)
            uniques.append(e)
    n = 0
    with ThreadPoolExecutor(12) as pool, open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
        for entree, r in pool.map(collecter, uniques):
            if isinstance(r, str):
                print(f"  absent : {entree['url']} ({r})")
            else:
                n += 1
                f.write(r.model_dump_json() + "\n")
    print(f"{n} annonces collectées sur {len(uniques)} sites")


if __name__ == "__main__":
    main()

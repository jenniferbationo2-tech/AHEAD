"""
Tout vérifier en une commande :

    python -m outils.verifier_tout            # avec le vrai modèle d'embeddings (téléchargé au premier lancement)
    python -m outils.verifier_tout --rapide   # avec le faux embedder : ni modèle ni Internet

Deux tableaux, à ne pas confondre :
  1. le CODE marche-t-il ? PASS / FAIL. Code de sortie 0 seulement si tout est PASS.
  2. la QUALITÉ atteint-elle les seuils du MVP ? Tant que des humains n'ont pas relu le jeu de référence,
     la réponse honnête est « non mesuré », et cela n'est jamais transformé en PASS.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from ahead.config import RACINE

SECRETS = re.compile(r"AIza[0-9A-Za-z_-]{30,}|sk-(?:ant-)?[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY")


def lancer(commande: list[str], env: dict) -> tuple[bool, str]:
    r = subprocess.run([sys.executable, *commande], cwd=RACINE, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0, r.stdout + (r.stderr if r.returncode else "")


def contrats_a_jour() -> tuple[bool, str]:
    from outils.exporter_contrats import contenu_attendu
    ecarts = [n for n, attendu in contenu_attendu().items()
              if not (RACINE / "contracts" / n).exists() or json.loads((RACINE / "contracts" / n).read_text(encoding="utf-8")) != attendu]
    return not ecarts, "à régénérer : " + ", ".join(ecarts) if ecarts else f"{len(contenu_attendu())} fichiers identiques au code"


def secret_dans(texte: str) -> bool:
    """Détecte une clé, sans confondre un slug d'URL (« Cyber-Risk-and-Insurance... ») avec `sk-...`."""
    for m in SECRETS.finditer(texte):
        debut = max(texte.rfind(c, 0, m.start()) for c in (' ', '"', "'", "\n")) + 1
        if texte[debut:m.start()].startswith(("http://", "https://")):
            continue
        return True
    return False


def aucun_secret() -> tuple[bool, str]:
    """Cherche des clés dans les fichiers suivis par Git (ou qui le seraient au prochain ajout)."""
    r = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=RACINE, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        return False, "git indisponible : contrôle impossible"
    fichiers = [RACINE / f for f in r.stdout.splitlines()]
    coupables = [f.name for f in fichiers if f.name == ".env" or
                 (f.is_file() and f.stat().st_size < 5_000_000 and secret_dans(f.read_text(encoding="utf-8", errors="ignore")))]
    return not coupables, "SECRET dans : " + ", ".join(coupables) if coupables else f"{len(fichiers)} fichiers, aucune clé"


def derniere(motif: str, sortie: str, defaut: str) -> str:
    trouves = re.findall(motif, sortie, re.M)
    return trouves[-1] if trouves else defaut


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rapide", action="store_true", help="faux embedder : ne juge pas la qualité, seulement le fonctionnement")
    rapide = p.parse_args().rapide
    sys.stdout.reconfigure(encoding="utf-8")
    # Pas de LLM ni de vérification de mise à jour du modèle : la vérification se rejoue sans Internet.
    env = os.environ | {"PYTHONIOENCODING": "utf-8", "AHEAD_LLM": "aucun"} | ({"AHEAD_EMBEDDER": "faux"} if rapide else {})
    etapes = {
        "Tests unitaires et couverture": lambda: lancer(["-m", "pytest", "-q", "-n", "4", "--cov=ahead", "--cov-fail-under=60", "--cov-report=term"], env),
        "Contrats générés à jour": contrats_a_jour,
        "Jeu de référence conforme": lambda: lancer(["-m", "outils.valider_golden", "--verifier"], env),
        "Aucun secret dans Git": aucun_secret,
        "Démonstration de bout en bout": lambda: lancer(["-m", "outils.demo_bout_en_bout"], env),
        # Le faux embedder suffit ici : on vérifie les échanges entre serveurs, pas la qualité des résultats.
        "Intégration avec un backend": lambda: lancer(["-m", "outils.essai_integration", "--rapide"], env),
        "Rapport qualité généré": lambda: lancer(["-m", "outils.evaluer"] + (["--sans-ecrire"] if rapide else []), env),
    }

    def executer(etape):
        debut = time.perf_counter()
        try:
            ok, sortie = etape()
        except Exception as e:
            ok, sortie = False, f"{type(e).__name__} : {e}"
        return ok, sortie, time.perf_counter() - debut
    with ThreadPoolExecutor(3) as pool:      # les étapes sont indépendantes
        resultats = dict(zip(etapes, pool.map(executer, etapes.values())))

    s = {nom: r[1] for nom, r in resultats.items()}
    details = {
        "Tests unitaires et couverture": derniere(r"^(\d+ passed.*?)(?: in .*)?$", s["Tests unitaires et couverture"], "échec")
        + ", couverture " + derniere(r"^TOTAL.*?(\d+%)", s["Tests unitaires et couverture"], "?"),
        "Contrats générés à jour": s["Contrats générés à jour"], "Aucun secret dans Git": s["Aucun secret dans Git"],
        "Jeu de référence conforme": derniere(r'"total": (\d+)', s["Jeu de référence conforme"], "?") + " annonces, "
        + derniere(r'"validated": (\d+)', s["Jeu de référence conforme"], "?") + " relues par un humain",
        "Démonstration de bout en bout": derniere(r"^Démonstration terminée : (.*)$", s["Démonstration de bout en bout"], "interrompue"),
        "Intégration avec un backend": f"{s['Intégration avec un backend'].count('  PASS  ')} échanges vérifiés entre deux serveurs",
        "Rapport qualité généré": derniere(r"^(\d+ ligne.*)$", s["Rapport qualité généré"], "échec")}
    print("1. LE CODE FONCTIONNE-T-IL ?\n")
    for nom, (ok, sortie, duree) in resultats.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {nom:32} {duree:5.1f} s   {details[nom]}")
        if not ok:
            print("\n".join("        | " + l for l in sortie.strip().splitlines()[-25:]))
    print("\n2. LA QUALITÉ ATTEINT-ELLE LES SEUILS DU MVP ?" + ("  (faux embedder : chiffres sans valeur)" if rapide else "") + "\n")
    print("\n".join("  " + l for l in s["Rapport qualité généré"].splitlines() if "seuil " in l or l.startswith("Décision")))
    tout = all(ok for ok, _, _ in resultats.values())
    print(f"\nRÉSULTAT : {'PASS' if tout else 'FAIL'} — {sum(ok for ok, _, _ in resultats.values())}/{len(resultats)} vérifications techniques. "
          "La qualité se lit dans le tableau 2.")
    sys.exit(0 if tout else 1)


if __name__ == "__main__":
    main()

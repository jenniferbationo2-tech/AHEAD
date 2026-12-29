"""
Voir, essayer et changer les modèles.

    python -m outils.modeles                                  # quel modèle pour quelle tâche, et est-il prêt ?
    python -m outils.modeles tester                           # appelle vraiment chaque modèle et le chronomètre
    python -m outils.modeles choisir extraction ollama:llama3.1
    python -m outils.modeles choisir redaction groq:llama-3.3-70b-versatile ollama:llama3.2:3b   # ordre d'essai
    python -m outils.modeles choisir tri aucun                # cette tâche se fera sans LLM
    python -m outils.modeles choisir embeddings local:BAAI/bge-m3
    python -m outils.modeles reinitialiser extraction         # revenir à modeles.toml

« choisir » écrit dans .env : le choix est propre à votre ordinateur. Pour changer le réglage de toute l'équipe,
modifiez modeles.toml. Un service déjà lancé doit être relancé.
"""
import argparse
import os
import sys
import time

import httpx
from dotenv import set_key, unset_key

from ahead.config import RACINE, charger_env, reglage
from ahead.embeddings import EmbedderIndisponible, creer_embedder
from ahead.llm import LLMIndisponible, creer_llm
from ahead.modeles import TACHES, Adresse, ReglageInvalide, fournisseurs, lire_adresse, modele_embeddings, modeles_llm

ENV = RACINE / ".env"


def variable(tache: str) -> str:
    return "AHEAD_EMBEDDER" if tache == "embeddings" else f"AHEAD_LLM_{tache.upper()}"


def etat(a: Adresse) -> str:
    """Contrôle léger : la clé est-elle là, le modèle local est-il installé ? N'appelle aucun service payant."""
    if a.fournisseur in ("local", "faux"):
        return "local"
    f = fournisseurs()[a.fournisseur]
    if not f.utilisable:
        return f"ignoré : {f.variable_cle} absente de .env"
    if f.type == "ollama":
        try:
            installes = {m["name"].removesuffix(":latest") for m in httpx.get(f.url + "/api/tags", timeout=3).json()["models"]}
        except (httpx.HTTPError, KeyError, ValueError):
            return "Ollama n'est pas lancé"
        return "installé" if a.modele.removesuffix(":latest") in installes else f"à installer : ollama pull {a.modele}"
    return "clé présente"


def afficher() -> None:
    charger_env()
    for tache, role in TACHES.items():
        origine = ".env" if reglage(variable(tache)) or reglage("AHEAD_LLM") else "modeles.toml"
        print(f"{tache:11} {role}  [{origine}]")
        modeles = modeles_llm(tache)
        for n, a in enumerate(modeles, 1):
            print(f"   {n}. {str(a):45} {etat(a)}")
        if not modeles:
            print("   aucun LLM")
    a = modele_embeddings()
    print(f"{'embeddings':11} recherche, doublons, recommandation  [{'.env' if reglage('AHEAD_EMBEDDER') else 'modeles.toml'}]\n   {str(a):48} {etat(a)}")
    print("\nFournisseurs disponibles :", ", ".join(["local (embeddings)", *fournisseurs()]))


def tester() -> bool:
    schema = {"type": "object", "required": ["ville"], "properties": {"ville": {"type": "string"}}}
    tout_va = True
    for a in dict.fromkeys(a for t in TACHES for a in modeles_llm(t)):
        debut = time.perf_counter()
        try:
            llm = creer_llm(a, 110)
            if llm is None:
                print(f"  IGNORÉ  {str(a):50} {etat(a)}")
                continue
            r = llm.generer_json("Donne la ville citée dans le texte.", "Le sommet aura lieu à Dakar en mars.", schema)
            ok = "dakar" in str(r.get("ville", "")).lower()
            print(f"  {'PASS' if ok else 'FAIL'}    {str(a):50} {time.perf_counter() - debut:5.1f} s   {r}")
            tout_va &= ok
        except LLMIndisponible as e:
            tout_va = False
            print(f"  FAIL    {str(a):50} {e}")
    a, debut = modele_embeddings(), time.perf_counter()
    try:
        e = creer_embedder(a)
        q = e.encoder(["conférence sur l'intelligence artificielle"], "query")[0]
        proche, loin = e.encoder(["AI conference in Paris", "recette de tarte aux pommes"], "passage") @ q
        ok = proche > loin
        print(f"  {'PASS' if ok else 'FAIL'}    {str(a):50} {time.perf_counter() - debut:5.1f} s   {e.dimension} dimensions, "
              f"proche {proche:.2f} > éloigné {loin:.2f}")
        tout_va &= bool(ok)
    except EmbedderIndisponible as err:
        tout_va = False
        print(f"  FAIL    {str(a):50} {err}")
    return tout_va


def choisir(tache: str, modeles: list[str]) -> None:
    if tache == "embeddings":
        if len(modeles) != 1:
            raise ReglageInvalide("un seul modèle d'embeddings à la fois : leurs vecteurs ne sont pas comparables")
        lire_adresse(modeles[0], permis={"local"})
    elif modeles != ["aucun"]:
        for m in modeles:
            lire_adresse(m)
    ENV.touch()
    set_key(ENV, variable(tache), ",".join(modeles), quote_mode="never")
    os.environ[variable(tache)] = ",".join(modeles)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Voir, essayer et changer les modèles")
    sous = p.add_subparsers(dest="action")
    sous.add_parser("tester")
    c = sous.add_parser("choisir")
    c.add_argument("tache", choices=[*TACHES, "embeddings"])
    c.add_argument("modeles", nargs="+", metavar="fournisseur:modele")
    r = sous.add_parser("reinitialiser")
    r.add_argument("tache", choices=[*TACHES, "embeddings"])
    a = p.parse_args()
    try:
        charger_env()
        if a.action == "tester":
            sys.exit(0 if tester() else 1)
        if a.action == "choisir":
            choisir(a.tache, a.modeles)
        elif a.action == "reinitialiser" and ENV.exists():
            unset_key(ENV, variable(a.tache))
            os.environ.pop(variable(a.tache), None)
        afficher()
    except ReglageInvalide as e:
        sys.exit(f"Réglage refusé : {e}")


if __name__ == "__main__":
    main()

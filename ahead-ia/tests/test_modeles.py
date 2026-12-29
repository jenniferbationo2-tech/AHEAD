"""Choisir ses modèles : réglages, fournisseurs, erreurs claires, index séparés. Sans réseau."""
import httpx
import numpy as np
import pytest
from conftest import PRESSE, annonce, evenement

from ahead import embeddings, llm, modeles
from ahead.embeddings import EmbedderIndisponible, FauxEmbedder, creer_embedder
from ahead.llm import FauxLLM, LLMIndisponible, creer_llm, llm_pour
from ahead.modeles import Adresse, ReglageInvalide, lire_adresse, modeles_llm
from ahead.rag.index import IndexSQLite
from ahead.rag.synchro import indexer


@pytest.fixture(autouse=True)
def reglages_propres(monkeypatch):
    """Les tests ne dépendent ni du .env ni des variables de l'ordinateur."""
    monkeypatch.setattr(modeles, "charger_env", lambda: None)
    for v in ["AHEAD_LLM", "AHEAD_EMBEDDER", "AHEAD_MODELES", *(f"AHEAD_LLM_{t.upper()}" for t in modeles.TACHES),
              *(f.variable_cle for f in modeles.fournisseurs().values() if f.variable_cle)]:
        monkeypatch.delenv(v, raising=False)


def repondre(monkeypatch, reponse):
    """Remplace le réseau. `reponse` : fonction (url, corps, entêtes) -> httpx.Response. Renvoie la liste des appels."""
    appels = []

    def post(url, json, timeout, headers):
        appels.append((url, json, headers))
        r = reponse(url, json, headers)
        r.request = httpx.Request("POST", url)
        return r
    monkeypatch.setattr(httpx, "post", post)
    return appels


# ── Réglages ────────────────────────────────────────────────────────

def test_modeles_toml_du_depot_est_valide():
    for tache in modeles.TACHES:
        modeles_llm(tache)
    assert modeles.modele_embeddings() == Adresse("local", "intfloat/multilingual-e5-small")


def test_une_tache_puis_toutes(monkeypatch):
    monkeypatch.setenv("AHEAD_LLM_EXTRACTION", "groq:llama-3.3-70b-versatile, ollama:llama3.1")
    assert modeles_llm("extraction") == [Adresse("groq", "llama-3.3-70b-versatile"), Adresse("ollama", "llama3.1")]
    assert modeles_llm("tri") != modeles_llm("extraction")
    monkeypatch.setenv("AHEAD_LLM", "aucun")
    assert modeles_llm("tri") == [] and not llm_pour("tri")
    assert modeles_llm("extraction")[0].fournisseur == "groq"      # le réglage précis l'emporte


@pytest.mark.parametrize("texte, message", [("llama3", "fournisseur:modele"), ("inconnu:x", "fournisseur inconnu"), ("ollama:", "fournisseur:modele")])
def test_adresse_invalide(texte, message):
    with pytest.raises(ReglageInvalide, match=message):
        lire_adresse(texte)


def test_fichier_de_l_equipe_ajoute_un_fournisseur_sans_code(monkeypatch, tmp_path):
    f = tmp_path / "m.toml"
    f.write_text('[llm]\ndefaut=["maison:gros-modele"]\n[contexte]\ntemperature=0\ndelai_s=5\n'
                 '[fournisseurs.maison]\ntype="openai"\nurl="http://maison/v1"\n', encoding="utf-8")
    monkeypatch.setenv("AHEAD_MODELES", str(f))
    appels = repondre(monkeypatch, lambda *_: httpx.Response(200, json={"choices": [{"message": {"content": '```json\n{"ok": 1}\n```'}}]}))
    assert llm_pour("extraction").generer_json("c", "t", {"type": "object"}) == {"ok": 1}
    assert appels[0][0] == "http://maison/v1/chat/completions" and appels[0][1]["model"] == "gros-modele"
    f2 = tmp_path / "casse.toml"
    f2.write_text("[llm\n", encoding="utf-8")
    monkeypatch.setenv("AHEAD_MODELES", str(f2))
    with pytest.raises(ReglageInvalide, match="mal écrit"):
        modeles_llm("tri")


# ── Fournisseurs LLM ────────────────────────────────────────────────

def test_sans_cle_le_fournisseur_est_ignore(monkeypatch):
    assert creer_llm(Adresse("groq", "x"), 5) is None
    monkeypatch.setenv("GROQ_API_KEY", "cle-secrete")
    appels = repondre(monkeypatch, lambda *_: httpx.Response(401))
    with pytest.raises(LLMIndisponible) as e:
        creer_llm(Adresse("groq", "x"), 5).generer_json("", "", {})
    assert "401" in str(e.value) and "cle-secrete" not in str(e.value)
    assert appels[0][2] == {"Authorization": "Bearer cle-secrete"}


def test_modele_qui_refuse_une_option(monkeypatch):
    """HTTP 400 : schéma strict, puis JSON simple, puis aucune option."""
    def reponse(url, corps, _):
        return httpx.Response(400) if "temperature" in corps else httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
    appels = repondre(monkeypatch, reponse)
    assert creer_llm(Adresse("lmstudio", "x"), 5).generer_json("", "", {}) == {} and len(appels) == 3
    assert appels[0][1]["response_format"]["type"] == "json_schema"


# ── Embeddings ──────────────────────────────────────────────────────

def test_embeddings_ollama_et_openai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k")

    def reponse(url, corps, _):
        vecteurs = [[3.0, 4.0]] * len(corps["input"])
        if url.endswith("/api/embed"):
            return httpx.Response(200, json={"embeddings": vecteurs})
        return httpx.Response(200, json={"data": [{"index": i, "embedding": v} for i, v in enumerate(vecteurs)]})
    appels = repondre(monkeypatch, reponse)
    for a in (Adresse("ollama", "m"), Adresse("openai", "m")):
        e = creer_embedder(a)
        assert e.dimension == 2 and e.nom == str(a)
        np.testing.assert_allclose(e.encoder(["passage: a"] * 70, "passage")[69], [0.6, 0.8], atol=1e-6)
    assert appels[-1][1]["input"] == ["a"] * 6      # lots de 64, préfixe e5 retiré


def test_embeddings_sans_cle_ou_en_panne(monkeypatch):
    with pytest.raises(EmbedderIndisponible, match="MISTRAL_API_KEY"):
        creer_embedder(Adresse("mistral", "mistral-embed"))
    repondre(monkeypatch, lambda *_: httpx.Response(404))
    with pytest.raises(EmbedderIndisponible, match="404"):
        creer_embedder(Adresse("ollama", "absent"))


def test_changer_de_modele_garde_les_fiches(tmp_path):
    """Nouveau modèle = nouvel index, rempli tout seul ; l'ancien reste intact."""
    from ahead.service import ouvrir_index

    class Autre(FauxEmbedder):
        nom = "autre-modele"
    a = ouvrir_index(FauxEmbedder(), tmp_path)
    indexer([evenement(), evenement("Quantum Days")], a, FauxEmbedder())
    a.fermer()
    b = ouvrir_index(Autre(), tmp_path)
    assert b.nombre() == 2 and len(list(tmp_path.glob("*.sqlite"))) == 2
    b.fermer()
    a = ouvrir_index(FauxEmbedder(), tmp_path)
    assert isinstance(a, IndexSQLite) and a.nombre() == 2
    a.fermer()


# ── Un modèle par tâche dans la chaîne ──────────────────────────────

def test_chaque_tache_a_son_modele(chaine):
    chaine.llm_tri = FauxLLM({"is_event": "no", "in_scope": False, "reason": "Article."})
    chaine.llm = FauxLLM(AssertionError("l'extraction ne doit pas servir au tri"))
    flou = annonce("Nous parlerons bientôt de cloud et de robots avec nos lecteurs, dès le 3 mars 2027.")
    assert chaine.qualifier(flou).triage.reason.endswith("Article.") and len(chaine.llm_tri.appels) == 1


@pytest.mark.parametrize("phrases, attendu", [
    (["Deux jours pour relier fonds européens et startups d'IA."], "Deux jours pour relier fonds européens et startups d'IA."),
    (["Le sommet attire 5000 personnes.", "On y rencontre Elon Musk.", "Il a lieu en avril."], None),
    ("pas une liste", None), ([], None),
])
def test_pourquoi_important_sans_invention(chaine, phrases, attendu):
    chaine.llm_resume = FauxLLM({"phrases": phrases})
    assert chaine.qualifier(annonce(PRESSE)).generated.why_important == attendu


# ── La commande ─────────────────────────────────────────────────────

def test_commande_choisir(monkeypatch, tmp_path, capsys):
    from outils import modeles as commande
    monkeypatch.setattr(commande, "ENV", tmp_path / ".env")
    monkeypatch.setenv("AHEAD_LLM_TRI", "")
    commande.choisir("tri", ["ollama:llama3.1", "ollama:llama3.2:3b"])
    assert "AHEAD_LLM_TRI=ollama:llama3.1,ollama:llama3.2:3b" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert [str(a) for a in modeles_llm("tri")] == ["ollama:llama3.1", "ollama:llama3.2:3b"]
    with pytest.raises(ReglageInvalide):
        commande.choisir("tri", ["n-importe-quoi"])
    with pytest.raises(ReglageInvalide, match="un seul"):
        commande.choisir("embeddings", ["ollama:a", "ollama:b"])


def test_modules_sans_modele_en_dur():
    """Aucun nom de modèle dans le code de la chaîne : tout vient de modeles.toml."""
    import re
    from ahead.config import RACINE
    for f in (RACINE / "ahead").rglob("*.py"):
        if f.name in ("modeles.py", "embeddings.py", "llm.py"):
            continue
        assert not re.search(r"gemini-|llama3|gpt-|mistral-|e5-small", f.read_text(encoding="utf-8")), f.name
    assert embeddings and llm

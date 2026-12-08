"""Anglais : deuxième matière (structure du Centre américain), séances sans IA, correction anglaise."""

import sqlite3

from agent import parcours
from agent.tools._commun import comparer_anglais, normaliser_anglais
from agent.tools.corriger import evaluer
from agent.tools.donnees_exemple import EXERCICES, NOTIONS
from apps.api import db
from tests.conftest import inscrire

SUIVANT = "فَهِمْتُ، التَّالِي ←"


def test_parcours_et_banque_beginning_1():
    paliers = parcours.paliers("anglais")
    assert paliers[0]["id"] == "adults-beginning-1" and paliers[0]["explications"] == "arabe"
    unites = paliers[0]["notions"]
    assert len(unites) == 6
    for u in unites:
        assert NOTIONS[u]["matiere"] == "anglais"
        exercices = NOTIONS[u]["exercices"]
        assert len(exercices) == 13
        # Toutes les rubriques dans chaque unit.
        texte = " ".join(e["enonce"] for e in exercices)
        for rubrique in ("Vocabulary", "Grammar", "Functions", "Pronunciation", "Listening", "Reading",
                         "Writing", "Speaking"):
            assert rubrique in texte, (u, rubrique)
    # L'agent IA complet ne voit que l'arabe.
    from agent.tools._commun import NOMS_NOTIONS

    assert not any(n in NOMS_NOTIONS for n in unites)


def test_correction_anglaise_souple():
    assert normaliser_anglais("I'm fine, Thank you!") == "i am fine thank you"
    assert comparer_anglais("i am 15 years old", "I'm fifteen years old.")
    assert comparer_anglais("She isn't French", "She is not French.")
    assert not comparer_anglais("He is from Egypt", "She is from Egypt")
    # Au micro : petites erreurs de reconnaissance admises.
    assert comparer_anglais("hello my name is sarah", "Hello! My name is Sara.", tolerance=0.75)
    assert not comparer_anglais("goodbye", "Hello! My name is Sara.", tolerance=0.75)
    # Réponse courte : la contraction est l'erreur.
    _, ex = EXERCICES["en-b1-u4-05"]
    assert evaluer(ex, "she is") == ("juste", None)
    assert evaluer(ex, "she's") == ("faux", "contraction dans la réponse courte")
    # Choix écrits en arabe (traductions) : comparés sans voyelles, pas confondus.
    _, ex = EXERCICES["en-b1-u1-01"]
    assert evaluer(ex, "صباح الخير")[0] == "juste"
    assert evaluer(ex, "مَسَاءَ الخَيْرِ")[0] == "faux"


def _enfant(client, appareil_eleve):
    inscrire(client)
    eleve = client.post("/eleves", json={"prenom": "Ismail", "profil": "P2"}).json()
    client.put(f"/eleves/{eleve['id']}/palier", json={"palier": 5})
    code = client.post(f"/eleves/{eleve['id']}/code").json()["code"]
    appareil_eleve.post("/eleve/connexion", json={"code": code})
    return eleve


def _exercice_courant(seance_id):
    (ex_id,) = db.ouvrir().execute("SELECT exercice_en_cours FROM seances WHERE id = ?", (seance_id,)).fetchone()
    return EXERCICES[ex_id]


def test_seance_anglais_sans_ia(client, appareil_eleve):
    _enfant(client, appareil_eleve)
    moi = appareil_eleve.get("/eleve/moi").json()
    assert moi["palier_anglais"] is None and moi["paliers_anglais"][0]["titre"].startswith("Beginning 1")
    r = appareil_eleve.post("/eleve/seances", json={"nombre": 14, "matiere": "anglais"}).json()
    assert r["matiere"] == "anglais" and r["reponse"].startswith("Hello, Ismail!")
    assert "📘 New lesson: Beginning 1 · Unit 1: Hello!" in r["reponse"] and r["choix"] == [SUIVANT]
    moi = appareil_eleve.get("/eleve/moi").json()
    assert moi["palier_anglais"] == 1 and moi["palier"] == 5  # le palier d'arabe ne bouge pas
    sid = r["seance_id"]
    while r["choix"] == [SUIVANT]:  # cours en étapes
        r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": SUIVANT}).json()
    assert "Let's practice!" in r["reponse"]
    # Les 13 exercices de l'unit 1, dans l'ordre des rubriques, avant l'unit 2.
    vus = []
    for _ in range(13):
        notion, ex = _exercice_courant(sid)
        vus.append(ex["id"])
        r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": ex["reponses"][0]}).json()
    assert vus == [e["id"] for e in NOTIONS["Beginning 1 · Unit 1: Hello!"]["exercices"]]
    assert "📘 New lesson: Beginning 1 · Unit 2" in r["reponse"]
    # Une erreur : indice en arabe, puis explication et bonne réponse.
    while r["choix"] == [SUIVANT]:
        r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": SUIVANT}).json()
    _, ex = _exercice_courant(sid)
    r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": "zzz"}).json()
    assert r["reponse"].split("\n")[0] in ("Not quite. Try again.", "Almost! Try again.", "Think again, you can do it.")
    assert ex["indice"] in r["reponse"]
    r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": "zzz"}).json()
    assert f"The answer is: «{ex['reponses'][0]}»." in r["reponse"] and r["terminee"]
    assert "Well done, Ismail! Today you practiced: Beginning 1 · Unit 1: Hello! ; Beginning 1 · Unit 2" in r["reponse"]
    (matiere,) = db.ouvrir().execute(
        "SELECT n.matiere FROM tentatives t JOIN notions n ON n.id = t.notion_id LIMIT 1").fetchone()
    assert matiere == "anglais"


def test_palier_anglais_choisi_par_l_eleve(client, appareil_eleve):
    _enfant(client, appareil_eleve)
    assert appareil_eleve.put("/eleve/palier", json={"palier": 1, "matiere": "anglais"}).json()["matiere"] == "anglais"
    assert appareil_eleve.put("/eleve/palier", json={"palier": 99, "matiere": "anglais"}).status_code == 422
    assert appareil_eleve.get("/eleve/moi").json()["palier_anglais"] == 1


def test_base_d_avant_l_anglais_migree(tmp_path, monkeypatch):
    """Base créée avant l'anglais : la contrainte « matiere = 'arabe' » est levée, les notions sont gardées."""
    chemin = tmp_path / "ancienne.db"
    ancien = sqlite3.connect(chemin)
    ancien.executescript("""
        CREATE TABLE notions (id INTEGER PRIMARY KEY,
            matiere TEXT NOT NULL DEFAULT 'arabe' CHECK (matiere = 'arabe'),
            niveau TEXT NOT NULL CHECK (niveau IN ('P1', 'P2')), intitule TEXT NOT NULL,
            reference_programme TEXT, UNIQUE (niveau, intitule));
        INSERT INTO notions (id, niveau, intitule) VALUES (7, 'P1', 'حرف الميم');
    """)
    ancien.commit()
    ancien.close()
    monkeypatch.setenv("TUTEUR_DB", str(chemin))
    db.initialiser()
    conn = db.ouvrir()
    assert [tuple(r) for r in conn.execute("SELECT id, matiere FROM notions")] == [(7, "arabe")]
    conn.execute("INSERT INTO notions (matiere, niveau, intitule) VALUES ('anglais', 'P2', 'x')")
    assert "palier_anglais" in {c[1] for c in conn.execute("PRAGMA table_info(eleves)")}


def test_test_de_passage_d_anglais_et_suivi_parent(client, appareil_eleve):
    eleve = _enfant(client, appareil_eleve)
    appareil_eleve.put("/eleve/palier", json={"palier": 1, "matiere": "anglais"})
    # Un seul palier d'anglais pour l'instant : pas encore de passage possible.
    assert appareil_eleve.post("/eleve/tests", json={"type": "passage", "matiere": "anglais"}).status_code == 409
    r = appareil_eleve.post("/eleve/tests", json={"type": "positionnement", "matiere": "anglais"}).json()
    assert r["question"]["matiere"] == "anglais" and r["question"]["titre_palier"].startswith("Beginning 1")
    suivi = client.get(f"/eleves/{eleve['id']}/parcours?matiere=anglais").json()
    assert suivi["palier"] == 1 and suivi["paliers"][0]["lecons"] == 6 and suivi["matiere"] == "anglais"
    assert client.get(f"/eleves/{eleve['id']}/parcours").json()["palier"] == 5  # l'arabe à part
    assert client.get("/parents/tableau").json()[0]["palier_anglais"] == 1

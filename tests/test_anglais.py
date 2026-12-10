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
    assert len(unites) == 10  # Beginning 1 complet (environ 30 heures au Centre américain)
    for u in unites:
        assert NOTIONS[u]["matiere"] == "anglais"
        exercices = NOTIONS[u]["exercices"]
        assert len(exercices) == 24
        # Exercices exigeants : au moins un tiers de réponses à écrire ou à dire (sans choix proposés).
        from agent.tools._commun import choix_de_l_enonce

        assert sum(not choix_de_l_enonce(e["enonce"]) for e in exercices) >= 8, u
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
    _, ex = EXERCICES["en-b1-u4-07"]
    assert evaluer(ex, "she is") == ("juste", None)
    assert evaluer(ex, "she's") == ("faux", "contraction dans la réponse courte")
    # Choix écrits en arabe (traductions) : comparés sans voyelles, pas confondus.
    _, ex = EXERCICES["en-b1-u1-01"]
    assert evaluer(ex, "مساء الخير")[0] == "juste"
    assert evaluer(ex, "صَبَاحَ الخَيْرِ")[0] == "faux"
    # Numéros de téléphone : avec ou sans espaces ; majuscules exigées quand elles sont la question.
    _, ex = EXERCICES["en-b1-u3-15"]
    assert evaluer(ex, "06 71 44 90 23")[0] == "juste" and evaluer(ex, "0671449032")[0] == "faux"
    _, ex = EXERCICES["en-b1-u1-08"]
    assert evaluer(ex, "I am Lina") == ("juste", None) and evaluer(ex, "i am lina") == ("faux", "majuscules")
    # Dictée : une petite faute admise, pas deux.
    _, ex = EXERCICES["en-b1-u8-16"]
    assert evaluer(ex, "There are two chairs between the table and the windo")[0] == "juste"
    assert evaluer(ex, "There is two chair between the table and the windo")[0] == "faux"
    # Les bonnes réponses ne sont pas toujours le premier choix.
    from agent.tools._commun import choix_de_l_enonce

    premiers = [choix_de_l_enonce(e["enonce"])[0] == e["reponses"][0] for _, e in EXERCICES.values()
                if e.get("langue") == "en" and choix_de_l_enonce(e["enonce"])]
    assert sum(premiers) < len(premiers) / 2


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
    r = appareil_eleve.post("/eleve/seances", json={"nombre": 25, "matiere": "anglais"}).json()
    assert r["matiere"] == "anglais" and r["reponse"].startswith("Hello, Ismail!")
    assert "📘 New lesson: Beginning 1 · Unit 1: Hello! Nice to meet you" in r["reponse"] and r["choix"] == [SUIVANT]
    moi = appareil_eleve.get("/eleve/moi").json()
    assert moi["palier_anglais"] == 1 and moi["palier"] == 5  # le palier d'arabe ne bouge pas
    sid = r["seance_id"]
    while r["choix"] == [SUIVANT]:  # cours en étapes
        r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": SUIVANT}).json()
    assert "Let's practice!" in r["reponse"]
    # Les 24 exercices de l'unit 1, dans l'ordre des rubriques, avant l'unit 2.
    vus = []
    for _ in range(24):
        notion, ex = _exercice_courant(sid)
        vus.append(ex["id"])
        r = appareil_eleve.post(f"/eleve/seances/{sid}/messages", json={"texte": ex["reponses"][0]}).json()
    assert vus == [e["id"] for e in NOTIONS["Beginning 1 · Unit 1: Hello! Nice to meet you"]["exercices"]]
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
    assert "Well done, Ismail! Today you practiced: Beginning 1 · Unit 1: Hello! Nice to meet you ; Beginning 1 · Unit 2" in r["reponse"]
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
    suivi = client.get(f"/eleves/{eleve['id']}/parcours?matiere=anglais").json()
    assert suivi["palier"] == 1 and suivi["paliers"][0]["lecons"] == 10 and suivi["matiere"] == "anglais"
    assert client.get(f"/eleves/{eleve['id']}/parcours").json()["palier"] == 5  # l'arabe à part
    assert client.get("/parents/tableau").json()[0]["palier_anglais"] == 1


def _placement(appareil_eleve, justes_par_partie):
    """Fait le test de placement : dans chaque partie, les premières réponses justes, les autres fausses."""
    from agent.evaluation import QUESTIONS_PLACEMENT

    r = appareil_eleve.post("/eleve/tests", json={"type": "positionnement", "matiere": "anglais"}).json()
    test_id, q = r["test_id"], r["question"]
    assert q["placement"] and q["titre_palier"] == "Placement test · part 1/9" and q["choix"]
    while True:
        partie, numero = q["palier"], (q["numero"] - 1) % 6
        bonne = next(x for x in QUESTIONS_PLACEMENT.values() if x["enonce"] == q["enonce"])["reponses"][0]
        reponse = bonne if numero < justes_par_partie[partie - 1] else "zzz"
        r = appareil_eleve.post(f"/eleve/tests/{test_id}/reponses", json={"reponse": reponse}).json()
        if r["resultat"]:
            return test_id, r["resultat"]
        q = r["question"]


def test_placement_d_anglais(client, appareil_eleve):
    eleve = _enfant(client, appareil_eleve)
    # Tout juste jusqu'à la partie 3 (Beginning 5-6), manquée : niveau estimé Beginning 5.
    _, res = _placement(appareil_eleve, [6, 5, 2])
    assert res["statut"] == "a_confirmer" and res["niveau_estime"] == "Beginning 5"
    assert res["palier_propose"] == 1  # seul Beginning 1 est écrit : on y reste en attendant les niveaux suivants
    # 4 sur 6 dans une partie : le second niveau de la partie.
    _, res = _placement(appareil_eleve, [6, 4])
    assert res["niveau_estime"] == "Beginning 4"
    # Débutant complet.
    _, res = _placement(appareil_eleve, [1])
    assert res["niveau_estime"] == "Beginning 1"
    # Excellent élève : les 9 parties.
    test_id, res = _placement(appareil_eleve, [6] * 9)
    assert res["niveau_estime"] == "Advanced 6"
    # Le parent voit le niveau estimé et confirme.
    suivi = client.get(f"/eleves/{eleve['id']}/parcours?matiere=anglais").json()
    t = next(t for t in suivi["tests"] if t["id"] == test_id)
    assert t["niveau_estime"] == "Advanced 6" and t["statut"] == "a_confirmer"
    assert client.post(f"/eleves/{eleve['id']}/tests/{test_id}/decision", json={"accepte": True}).status_code == 200
    assert appareil_eleve.get("/eleve/moi").json()["palier_anglais"] == 1


def test_palier_pour_niveau_quand_les_niveaux_suivants_existeront(monkeypatch):
    from agent import evaluation

    faux = [{"numero": 1, "id": "adults-beginning-1"}, {"numero": 2, "id": "adults-beginning-2"},
            {"numero": 3, "id": "adults-beginning-3"}]
    monkeypatch.setattr(parcours, "paliers", lambda matiere="arabe": faux)
    assert evaluation.palier_pour_niveau("adults-beginning-2") == 2
    assert evaluation.palier_pour_niveau("adults-intermediate-4") == 3

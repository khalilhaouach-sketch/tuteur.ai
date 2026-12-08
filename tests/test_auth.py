import sqlite3

from apps.api import db
from apps.api.auth import securite
from tests.conftest import inscrire


# --- Inscription et connexion du parent ---------------------------------------

def test_inscription_connecte_le_parent(client):
    inscrire(client)
    assert client.get("/parents/moi").json() == {"email": "parent@exemple.ma"}


def test_cookie_protege(client):
    r = inscrire(client)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie


def test_consentement_obligatoire(client):
    r = client.post(
        "/parents/inscription",
        json={"email": "a@exemple.ma", "mot_de_passe": "motdepasse123", "consentement": False},
    )
    assert r.status_code == 400
    assert client.post(
        "/parents/connexion", json={"email": "a@exemple.ma", "mot_de_passe": "motdepasse123"}
    ).status_code == 401


def test_consentement_date_enregistree(client):
    inscrire(client)
    conn = db.ouvrir()
    ligne = conn.execute("SELECT consentement_le, mot_de_passe_hash FROM parents").fetchone()
    assert ligne["consentement_le"]
    assert ligne["mot_de_passe_hash"].startswith("scrypt$")  # jamais en clair
    assert "motdepasse123" not in ligne["mot_de_passe_hash"]


def test_email_en_double_refuse(client):
    inscrire(client)
    r = client.post(
        "/parents/inscription",
        json={"email": "PARENT@exemple.ma", "mot_de_passe": "autremotdepasse", "consentement": True},
    )
    assert r.status_code == 409


def test_mot_de_passe_trop_court(client):
    r = client.post(
        "/parents/inscription",
        json={"email": "a@exemple.ma", "mot_de_passe": "court", "consentement": True},
    )
    assert r.status_code == 422


def test_email_invalide(client):
    r = client.post(
        "/parents/inscription",
        json={"email": "pas-un-email", "mot_de_passe": "motdepasse123", "consentement": True},
    )
    assert r.status_code == 422


def test_connexion_et_deconnexion(client):
    inscrire(client)
    client.post("/parents/deconnexion")
    assert client.get("/parents/moi").status_code == 401
    r = client.post(
        "/parents/connexion", json={"email": "Parent@Exemple.ma", "mot_de_passe": "motdepasse123"}
    )
    assert r.status_code == 200
    assert client.get("/parents/moi").status_code == 200


def test_mauvais_mot_de_passe(client):
    inscrire(client)
    client.post("/parents/deconnexion")
    r = client.post(
        "/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "mauvais!!"}
    )
    assert r.status_code == 401
    assert client.get("/parents/moi").status_code == 401


def test_meme_message_si_email_inconnu(client):
    inscrire(client)
    a = client.post("/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "x"})
    b = client.post("/parents/connexion", json={"email": "inconnu@exemple.ma", "mot_de_passe": "x"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_trop_d_essais_parent(client):
    inscrire(client)
    for _ in range(securite.MAX_ESSAIS_PARENT):
        client.post("/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "x"})
    r = client.post(
        "/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "motdepasse123"}
    )
    assert r.status_code == 429


# --- Gestion des élèves --------------------------------------------------------

def test_ajouter_et_lister_eleves(client):
    inscrire(client)
    r = client.post("/eleves", json={"prenom": "  Yasmine ", "profil": "P2"})
    assert r.status_code == 201
    client.post("/eleves", json={"prenom": "يوسف", "profil": "P1"})
    eleves = client.get("/eleves").json()
    assert [(e["prenom"], e["profil"]) for e in eleves] == [("Yasmine", "P2"), ("يوسف", "P1")]


def test_eleve_sans_donnees_superflues(client):
    inscrire(client)
    client.post("/eleves", json={"prenom": "Yasmine", "profil": "P2"})
    colonnes = {c[1] for c in db.ouvrir().execute("PRAGMA table_info(eleves)")}
    # Un réglage (nombre d'exercices proposé) et le mot secret haché : pas de donnée personnelle superflue.
    assert colonnes == {"id", "parent_id", "prenom", "profil", "palier", "exercices_par_seance", "secret_hash", "prenom_arabe", "palier_anglais", "cree_le"}


def test_profil_invalide(client):
    inscrire(client)
    assert client.post("/eleves", json={"prenom": "Yasmine", "profil": "P4"}).status_code == 422


def test_prenom_invalide(client):
    inscrire(client)
    for prenom in ["", "Yasmine 06 12 34 56 78", "a@b.ma", "x" * 31]:
        assert client.post("/eleves", json={"prenom": prenom, "profil": "P2"}).status_code == 422


def test_eleves_reserves_aux_parents_connectes(appareil_eleve):
    assert appareil_eleve.get("/eleves").status_code == 401
    assert appareil_eleve.post("/eleves", json={"prenom": "Yasmine", "profil": "P2"}).status_code == 401


def test_limite_d_eleves(client):
    inscrire(client)
    for i in range(10):
        assert client.post("/eleves", json={"prenom": f"Enfant {'abcdefghij'[i]}", "profil": "P2"}).status_code == 201
    assert client.post("/eleves", json={"prenom": "Onzieme", "profil": "P2"}).status_code == 400


def test_un_parent_ne_voit_pas_les_eleves_d_un_autre(client, appareil_eleve):
    inscrire(client, "a@exemple.ma")
    eleve_a = client.post("/eleves", json={"prenom": "Yasmine", "profil": "P2"}).json()

    autre = appareil_eleve  # second navigateur, pour un second parent
    inscrire(autre, "b@exemple.ma")
    assert autre.get("/eleves").json() == []
    assert autre.post(f"/eleves/{eleve_a['id']}/code").status_code == 404
    assert autre.delete(f"/eleves/{eleve_a['id']}").status_code == 404
    assert len(client.get("/eleves").json()) == 1


# --- Connexion de l'élève par code ---------------------------------------------

def _eleve_avec_code(client):
    inscrire(client)
    eleve = client.post("/eleves", json={"prenom": "Yasmine", "profil": "P2"}).json()
    code = client.post(f"/eleves/{eleve['id']}/code").json()["code"]
    return eleve, code


def test_parcours_complet(client, appareil_eleve):
    """Critère de la phase 1 : compte parent, sous-compte élève, connexion de l'élève."""
    eleve, code = _eleve_avec_code(client)
    assert len(code) == 6 and code.isdigit()

    r = appareil_eleve.post("/eleve/connexion", json={"code": code})
    assert r.status_code == 200
    assert r.json() == {"id": eleve["id"], "prenom": "Yasmine", "profil": "P2", "palier": None, "titre_palier": None, "dernier_palier": None, "exercices_par_seance": 10, "secret_defini": None, "prenom_arabe": None, "paliers": None, "palier_anglais": None, "paliers_anglais": None}
    # L'appareil se souvient de l'élève.
    assert appareil_eleve.get("/eleve/moi").json()["prenom"] == "Yasmine"
    # L'élève n'a pas accès à l'espace parent.
    assert appareil_eleve.get("/eleves").status_code == 401


def test_code_a_usage_unique(client, appareil_eleve):
    _, code = _eleve_avec_code(client)
    assert appareil_eleve.post("/eleve/connexion", json={"code": code}).status_code == 200
    assert appareil_eleve.post("/eleve/connexion", json={"code": code}).status_code == 401


def test_nouveau_code_annule_l_ancien(client, appareil_eleve):
    eleve, ancien = _eleve_avec_code(client)
    nouveau = client.post(f"/eleves/{eleve['id']}/code").json()["code"]
    if ancien != nouveau:
        assert appareil_eleve.post("/eleve/connexion", json={"code": ancien}).status_code == 401
    assert appareil_eleve.post("/eleve/connexion", json={"code": nouveau}).status_code == 200


def test_code_expire(client, appareil_eleve):
    _, code = _eleve_avec_code(client)
    conn = db.ouvrir()
    conn.execute("UPDATE codes_acces SET expire_le = '2000-01-01T00:00:00+00:00'")
    conn.commit()
    assert appareil_eleve.post("/eleve/connexion", json={"code": code}).status_code == 401


def test_code_au_mauvais_format(appareil_eleve):
    for code in ["12345", "1234567", "abcdef"]:
        assert appareil_eleve.post("/eleve/connexion", json={"code": code}).status_code == 422


def test_trop_d_essais_de_code(client, appareil_eleve):
    _, code = _eleve_avec_code(client)
    faux = "000000" if code != "000000" else "111111"
    for _ in range(securite.MAX_ESSAIS_CODE):
        assert appareil_eleve.post("/eleve/connexion", json={"code": faux}).status_code == 401
    # Même le bon code est refusé tant que la limite est atteinte.
    assert appareil_eleve.post("/eleve/connexion", json={"code": code}).status_code == 429


def test_supprimer_eleve_deconnecte_son_appareil(client, appareil_eleve):
    eleve, code = _eleve_avec_code(client)
    appareil_eleve.post("/eleve/connexion", json={"code": code})
    assert client.delete(f"/eleves/{eleve['id']}").status_code == 204
    assert appareil_eleve.get("/eleve/moi").status_code == 401
    assert client.get("/eleves").json() == []


def test_seule_l_empreinte_du_code_et_du_jeton_est_stockee(client, appareil_eleve):
    _, code = _eleve_avec_code(client)
    conn = db.ouvrir()
    assert conn.execute("SELECT code_hash FROM codes_acces").fetchone()[0] != code
    appareil_eleve.post("/eleve/connexion", json={"code": code})
    jeton = appareil_eleve.cookies.get("session_eleve")
    stockes = [r[0] for r in conn.execute("SELECT jeton_hash FROM connexions")]
    assert jeton and jeton not in stockes


def test_schema_contient_les_tables_de_la_spec(client):
    tables = {r[0] for r in db.ouvrir().execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"parents", "eleves", "notions", "tentatives", "maitrise", "seances", "rapports"} <= tables


def test_schema_refuse_une_autre_matiere_que_l_arabe(client):
    conn = db.ouvrir()
    try:
        conn.execute("INSERT INTO notions (matiere, niveau, intitule) VALUES ('francais', 'P2', 'x')")
        assert False, "une matière autre que l'arabe a été acceptée"
    except sqlite3.IntegrityError:
        pass


def test_seuls_les_profils_cp_et_1ac_existent(client):
    inscrire(client)
    assert client.post("/eleves", json={"prenom": "Yasmine", "profil": "P3"}).status_code == 422


def test_inscriptions_fermees(client, monkeypatch):
    """Sur un serveur public, on ferme les inscriptions une fois le compte de la famille créé."""
    inscrire(client)                                  # le compte de la famille existe
    monkeypatch.setenv("TUTEUR_INSCRIPTIONS", "0")
    r = client.post("/parents/inscription",
                    json={"email": "inconnu@exemple.ma", "mot_de_passe": "motdepasse123", "consentement": True})
    assert r.status_code == 403
    client.post("/parents/deconnexion")               # le parent, lui, peut toujours se connecter
    assert client.post("/parents/connexion",
                       json={"email": "parent@exemple.ma", "mot_de_passe": "motdepasse123"}).status_code == 200


def test_changer_d_enfant_et_deconnexion_par_le_parent(client, appareil_eleve, eleve_connecte):
    # L'enfant se déconnecte lui-même (appareil partagé).
    assert appareil_eleve.get("/eleve/moi").status_code == 200
    assert appareil_eleve.post("/eleve/deconnexion").status_code == 204
    assert appareil_eleve.get("/eleve/moi").status_code == 401
    # Reconnecté avec un nouveau code, puis déconnecté de tous ses appareils par le parent.
    code = client.post(f"/eleves/{eleve_connecte['id']}/code").json()["code"]
    appareil_eleve.post("/eleve/connexion", json={"code": code})
    assert appareil_eleve.get("/eleve/moi").status_code == 200
    assert client.post(f"/eleves/{eleve_connecte['id']}/deconnexion").json() == {"appareils_deconnectes": 1}
    assert appareil_eleve.get("/eleve/moi").status_code == 401
    # Un autre parent ne peut pas déconnecter cet enfant.
    client.post("/parents/deconnexion")
    inscrire(client, "autre@exemple.ma")
    assert client.post(f"/eleves/{eleve_connecte['id']}/deconnexion").status_code == 404


def test_appareil_de_la_famille_sans_code(client, app):
    """Le parent autorise l'appareil de la maison ; ensuite chaque enfant entre en touchant son prénom."""
    from fastapi.testclient import TestClient

    inscrire(client)
    adam = client.post("/eleves", json={"prenom": "Adam", "profil": "P1"}).json()
    sara = client.post("/eleves", json={"prenom": "Sara", "profil": "P2"}).json()
    maison = TestClient(app, base_url="https://testserver")
    # Avant autorisation : pas d'accès sans code.
    assert maison.get("/famille/eleves").status_code == 401
    # Le parent se connecte sur l'appareil de la maison et l'autorise, puis se déconnecte.
    inscrire_ou_connecter = maison.post("/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "motdepasse123"})
    assert inscrire_ou_connecter.status_code == 200
    assert maison.post("/parents/appareil-famille").json() == {"autorise": True}
    maison.post("/parents/deconnexion")
    # L'appareil ne donne aucun droit parent...
    assert maison.get("/parents/moi").status_code == 401
    # ... mais affiche les prénoms, et l'enfant entre sans code.
    assert [e["prenom"] for e in maison.get("/famille/eleves").json()] == ["Adam", "Sara"]
    assert maison.post(f"/famille/eleves/{sara['id']}/entrer").status_code == 200
    assert maison.get("/eleve/moi").json()["prenom"] == "Sara"
    # Changer d'enfant : on revient au choix des prénoms.
    maison.post("/eleve/deconnexion")
    maison.post(f"/famille/eleves/{adam['id']}/entrer")
    assert maison.get("/eleve/moi").json()["prenom"] == "Adam"
    # Un enfant d'une autre famille ne peut pas être ouvert depuis cet appareil.
    client.post("/parents/deconnexion")
    inscrire(client, "autre@exemple.ma")
    autre = client.post("/eleves", json={"prenom": "Omar", "profil": "P1"}).json()
    assert maison.post(f"/famille/eleves/{autre['id']}/entrer").status_code == 404
    # Le parent retire l'accès : l'appareil redemande un code.
    client.post("/parents/deconnexion")
    client.post("/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "motdepasse123"})
    assert client.post("/parents/appareils-famille/retirer").json() == {"appareils_retires": 1}
    assert maison.get("/famille/eleves").status_code == 401


def test_session_parent_prolongee_a_chaque_visite(client):
    inscrire(client)
    from apps.api import db as base

    conn = base.ouvrir()
    conn.execute("UPDATE connexions SET expire_le = '2000-01-02T00:00:00+00:00' WHERE parent_id IS NOT NULL")
    conn.commit()
    assert client.get("/parents/moi").status_code == 401  # expirée : il faut se reconnecter
    client.post("/parents/connexion", json={"email": "parent@exemple.ma", "mot_de_passe": "motdepasse123"})
    conn.execute("DELETE FROM connexions WHERE expire_le < '2001'")
    conn.commit()
    avant = conn.execute("SELECT expire_le FROM connexions WHERE parent_id IS NOT NULL").fetchone()[0]
    conn.execute("UPDATE connexions SET expire_le = ? WHERE parent_id IS NOT NULL", ("2099-01-01T00:00:00+00:00",))
    conn.commit()
    assert client.get("/parents/moi").status_code == 200
    apres = conn.execute("SELECT expire_le FROM connexions WHERE parent_id IS NOT NULL").fetchone()[0]
    assert apres != "2099-01-01T00:00:00+00:00" and apres[:7] == avant[:7]



def test_enfant_entre_seul_avec_prenom_et_mot_secret(client, app):
    """Sans le parent : prénom + mot secret, sur n'importe quel appareil ; essais limités."""
    from fastapi.testclient import TestClient

    inscrire(client)
    adam = client.post("/eleves", json={"prenom": "Adam", "profil": "P1"}).json()
    assert client.put(f"/eleves/{adam['id']}/secret", json={"secret": "abc"}).status_code == 422  # trop court
    assert client.put(f"/eleves/{adam['id']}/secret", json={"secret": "soleil7"}).json() == {"secret_defini": True}
    assert client.get("/parents/tableau").json()[0]["secret_defini"] == 1
    ailleurs = TestClient(app, base_url="https://testserver")
    assert ailleurs.post("/eleve/entrer", json={"prenom": "Adam", "secret": "mauvais"}).status_code == 401
    r = ailleurs.post("/eleve/entrer", json={"prenom": "  adam ", "secret": "soleil7"})
    assert r.status_code == 200 and r.json()["prenom"] == "Adam"
    assert ailleurs.get("/eleve/moi").json()["prenom"] == "Adam"
    # Le mot secret est haché en base.
    from apps.api import db as base
    assert "soleil7" not in base.ouvrir().execute("SELECT secret_hash FROM eleves").fetchone()[0]
    # Trop d'essais ratés sur ce prénom : bloqué 15 minutes, même avec le bon mot.
    autre = TestClient(app, base_url="https://testserver")
    for _ in range(10):
        autre.post("/eleve/entrer", json={"prenom": "Adam", "secret": "faux"})
    assert autre.post("/eleve/entrer", json={"prenom": "Adam", "secret": "soleil7"}).status_code == 429


def test_prenom_en_arabe(client, app):
    """Le parent écrit le prénom en arabe : accueil « مَرْحَبًا يَا ... » lu à voix haute, et l'enfant peut l'utiliser pour entrer."""
    from fastapi.testclient import TestClient

    inscrire(client)
    alae = client.post("/eleves", json={"prenom": "Alae", "profil": "P2"}).json()
    url = f"/eleves/{alae['id']}/prenom-arabe"
    assert client.put(url, json={"prenom_arabe": "Alae"}).status_code == 422       # lettres latines refusées
    assert client.put(url, json={"prenom_arabe": "آلَاء"}).status_code == 200
    assert client.get("/parents/tableau").json()[0]["prenom_arabe"] == "آلَاء"
    client.put(f"/eleves/{alae['id']}/secret", json={"secret": "soleil7"})
    ailleurs = TestClient(app, base_url="https://testserver")
    assert ailleurs.post("/eleve/entrer", json={"prenom": "آلاء", "secret": "soleil7"}).status_code == 200
    assert ailleurs.get("/eleve/moi").json()["prenom_arabe"] == "آلَاء"
    # Un autre parent ne peut pas modifier cet enfant.
    autre = TestClient(app, base_url="https://testserver")
    inscrire(autre, email="autre@exemple.fr")
    assert autre.put(url, json={"prenom_arabe": "سَلْمَى"}).status_code in (403, 404)

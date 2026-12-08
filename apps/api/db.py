"""Accès à la base SQLite."""

import os
import sqlite3
from datetime import timedelta
from pathlib import Path

from agent.db_utils import iso, maintenant  # noqa: F401 (réexportés)

SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schema.sql"


def chemin_base() -> str:
    return os.environ.get("TUTEUR_DB", "data/tuteur.db")


def ouvrir() -> sqlite3.Connection:
    chemin = chemin_base()
    if chemin != ":memory:":
        Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    # Une connexion par requête : FastAPI peut l'ouvrir et la fermer dans des fils d'exécution
    # différents, mais jamais l'utiliser dans deux requêtes à la fois.
    conn = sqlite3.connect(chemin, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialiser() -> None:
    """Crée les tables manquantes (sans effet sur les tables existantes)."""
    conn = ouvrir()
    try:
        _notions_toutes_matieres(conn)
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        _ajouter_colonnes_manquantes(conn)
        _paliers_en_identifiants(conn)
        conn.commit()
    finally:
        conn.close()


# Colonnes ajoutées après la création des premières bases (en attendant de vraies migrations).
_COLONNES_AJOUTEES = {
    "seances": {"fin_raison": "TEXT CHECK (fin_raison IN ('eleve', 'temps', 'nouvelle'))",
                "cout_dollars": "REAL NOT NULL DEFAULT 0",
                "mode": "TEXT NOT NULL DEFAULT 'ia' CHECK (mode IN ('ia', 'local'))",
                "objectif": "INTEGER",
                "exercice_en_cours": "TEXT",
                "aide_donnee": "INTEGER NOT NULL DEFAULT 0",
                "exercices_faits": "INTEGER NOT NULL DEFAULT 0",
                "etape_cours": "INTEGER",
                "matiere": "TEXT NOT NULL DEFAULT 'arabe' CHECK (matiere IN ('arabe', 'anglais'))"},
    "eleves": {"palier": "TEXT", "exercices_par_seance": "INTEGER NOT NULL DEFAULT 10", "secret_hash": "TEXT",
               "prenom_arabe": "TEXT", "palier_anglais": "TEXT"},
}


def _ajouter_colonnes_manquantes(conn: sqlite3.Connection) -> None:
    for table, colonnes in _COLONNES_AJOUTEES.items():
        existantes = {c[1] for c in conn.execute(f"PRAGMA table_info({table})")}
        for nom, definition in colonnes.items():
            if nom not in existantes:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {nom} {definition}")


def get_db():
    """Dépendance FastAPI : une connexion par requête, validée si tout s'est bien passé."""
    conn = ouvrir()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def dans(**delai) -> str:
    return iso(maintenant() + timedelta(**delai))


def _paliers_en_identifiants(conn: sqlite3.Connection) -> None:
    """Bases de la première version : le palier était un numéro ; on le remplace par son identifiant fixe."""
    from agent.parcours import ANCIENS_IDS

    for table, colonne in (("eleves", "palier"), ("tests_palier", "palier_propose")):
        for numero, palier_id in enumerate(ANCIENS_IDS, 1):
            conn.execute(
                # Numéro stocké comme nombre (ancienne colonne INTEGER) ou comme texte (colonne TEXT).
                f"UPDATE {table} SET {colonne} = ? WHERE CAST({colonne} AS TEXT) = ?",
                (palier_id, str(numero)),
            )


def _notions_toutes_matieres(conn: sqlite3.Connection) -> None:
    """Bases d'avant l'anglais : la table notions n'acceptait que matiere = 'arabe'. SQLite ne sait pas changer
    une contrainte : on reconstruit la table (méthode recommandée par SQLite), identifiants conservés."""
    ligne = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'notions'").fetchone()
    if ligne is None or "matiere = 'arabe'" not in ligne[0]:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript("""
            BEGIN;
            CREATE TABLE notions_nouvelle (
                id                  INTEGER PRIMARY KEY,
                matiere             TEXT NOT NULL DEFAULT 'arabe' CHECK (matiere IN ('arabe', 'anglais')),
                niveau              TEXT NOT NULL CHECK (niveau IN ('P1', 'P2')),
                intitule            TEXT NOT NULL,
                reference_programme TEXT,
                UNIQUE (niveau, intitule)
            );
            INSERT INTO notions_nouvelle (id, matiere, niveau, intitule, reference_programme)
                SELECT id, matiere, niveau, intitule, reference_programme FROM notions;
            DROP TABLE notions;
            ALTER TABLE notions_nouvelle RENAME TO notions;
            COMMIT;
        """)
    finally:
        conn.execute("PRAGMA foreign_keys = ON")

"""Tests de positionnement et de passage de palier.

Correction automatique avec les banques d'exercices, sans l'agent (rapide, gratuit, reproductible).
- Passage : un exercice par leçon du palier de l'élève ; réussi à partir de SEUIL_PASSAGE (80 %).
- Positionnement : quelques questions par palier, en partant du premier ; on monte tant que
  l'élève réussit (au moins 2 sur 3), et on le place au premier palier qu'il ne réussit pas.
- Placement en anglais : test du Centre américain (agent/tools/placement_anglais.yaml), 9 parties de
  6 questions de Beginning 1 à Advanced 6 ; on monte tant que l'élève réussit une partie (5 sur 6) et son
  niveau est estimé dans la première partie manquée (le second niveau de la partie avec 4 sur 6).
Dans les deux cas, le résultat est proposé au parent, qui le confirme.
"""

import json
import random
import sqlite3
from pathlib import Path

import yaml

from agent import parcours
from agent.db_utils import maintenant_iso
from agent.tools.corriger import evaluer
from agent.tools.donnees_exemple import EXERCICES, NOTIONS

QUESTIONS_POSITIONNEMENT = 3
REUSSITE_POSITIONNEMENT = 2


# Test de placement d'anglais.
PLACEMENT = yaml.safe_load((Path(__file__).parent / "tools" / "placement_anglais.yaml").read_text(encoding="utf-8"))[
    "parties"]
QUESTIONS_PLACEMENT = {q["id"]: {**q, "langue": "en"} for p in PLACEMENT for q in p["questions"]}
NIVEAUX_ANGLAIS = [n for p in PLACEMENT for n in p["niveaux"]]  # Beginning 1 à Advanced 6, dans l'ordre
REUSSITE_PLACEMENT = 5  # sur 6 pour passer à la partie suivante


class TestImpossible(Exception):
    pass


def _exercice(exercice_id: str) -> dict:
    return QUESTIONS_PLACEMENT[exercice_id] if exercice_id in QUESTIONS_PLACEMENT else EXERCICES[exercice_id][1]


def titre_niveau(niveau_id: str) -> str:
    """« adults-intermediate-2 » → « Intermediate 2 »."""
    return " ".join(niveau_id.split("-")[1:]).capitalize()


def palier_pour_niveau(niveau_id: str) -> int:
    """Palier proposé pour un niveau estimé : ce niveau s'il existe dans le parcours, sinon le plus haut palier
    déjà écrit qui le précède (les niveaux suivants s'ajoutent peu à peu)."""
    rang = NIVEAUX_ANGLAIS.index(niveau_id)
    existants = [p["numero"] for p in parcours.paliers("anglais")
                 if p["id"] in NIVEAUX_ANGLAIS and NIVEAUX_ANGLAIS.index(p["id"]) <= rang]
    return max(existants, default=1)


def _exercice_pour(notion: str, hasard: random.Random) -> str:
    """Un exercice de difficulté moyenne de préférence (ni le plus facile ni le plus difficile)."""
    exercices = NOTIONS[notion]["exercices"]
    moyens = [e for e in exercices if e["difficulte"] == 2] or exercices
    return hasard.choice(moyens)["id"]


def _questions_passage(numero: int, hasard: random.Random, matiere: str = "arabe") -> list[str]:
    return [_exercice_pour(n, hasard) for n in parcours.palier(numero, matiere)["notions"]]


def _questions_positionnement(numero: int, hasard: random.Random, matiere: str = "arabe") -> list[str]:
    notions = parcours.palier(numero, matiere)["notions"]
    choisies = hasard.sample(notions, min(QUESTIONS_POSITIONNEMENT, len(notions)))
    return [_exercice_pour(n, hasard) for n in choisies]


def question_publique(exercice_id: str) -> dict:
    """Ce que l'élève voit : l'énoncé et les choix, jamais le corrigé."""
    from agent.tools._commun import choix_de_l_enonce

    ex = _exercice(exercice_id)
    return {"enonce": ex["enonce"], "choix": choix_de_l_enonce(ex["enonce"])}


def commencer(db: sqlite3.Connection, eleve_id: int, type_test: str, graine: int | None = None,
              matiere: str = "arabe") -> int:
    hasard = random.Random(graine)
    palier_actuel = parcours.palier_eleve(db, eleve_id, matiere)
    if type_test == "passage":
        if palier_actuel is None:
            raise TestImpossible("Fais d'abord le test pour savoir où tu en es.")
        if palier_actuel >= parcours.dernier(matiere):
            raise TestImpossible("Tu es déjà au dernier palier du parcours.")
        etat = {"palier": palier_actuel, "questions": _questions_passage(palier_actuel, hasard, matiere),
                "reponses": []}
    elif type_test == "positionnement" and matiere == "anglais":
        etat = {"placement": True, "partie": 0, "palier": palier_actuel or 1, "reponses": [], "debut_bloc": 0,
                "questions": [q["id"] for q in PLACEMENT[0]["questions"]]}
    elif type_test == "positionnement":
        etat = {"palier": 1, "questions": _questions_positionnement(1, hasard, matiere), "reponses": [],
                "reussis": [], "debut_bloc": 0}  # indice de la première question du palier en cours
    else:
        raise TestImpossible("Type de test inconnu.")
    # Un seul test en cours à la fois.
    db.execute(
        "UPDATE tests_palier SET statut = 'abandonne', fini_le = ? WHERE eleve_id = ? AND statut = 'en_cours'",
        (maintenant_iso(), eleve_id),
    )
    etat["graine"] = hasard.randrange(10**9)
    etat["matiere"] = matiere
    return db.execute(
        "INSERT INTO tests_palier (eleve_id, type, etat, statut, cree_le) VALUES (?, ?, ?, 'en_cours', ?)",
        (eleve_id, type_test, json.dumps(etat, ensure_ascii=False), maintenant_iso()),
    ).lastrowid


def charger(db: sqlite3.Connection, test_id: int, eleve_id: int) -> sqlite3.Row | None:
    return db.execute(
        "SELECT id, type, etat, statut, palier_propose, score FROM tests_palier WHERE id = ? AND eleve_id = ?",
        (test_id, eleve_id),
    ).fetchone()


def question_courante(test: sqlite3.Row) -> dict | None:
    etat = json.loads(test["etat"])
    i = len(etat["reponses"])
    if test["statut"] != "en_cours" or i >= len(etat["questions"]):
        return None
    matiere = etat.get("matiere", "arabe")
    if etat.get("placement"):
        partie = etat["partie"]
        return {**question_publique(etat["questions"][i]), "numero": i + 1, "palier": partie + 1,
                "titre_palier": f"Placement test · part {partie + 1}/{len(PLACEMENT)}", "placement": True,
                "matiere": matiere}
    return {**question_publique(etat["questions"][i]), "numero": i + 1, "palier": etat["palier"],
            "titre_palier": parcours.palier(etat["palier"], matiere)["titre"], "matiere": matiere}


def repondre(db: sqlite3.Connection, test: sqlite3.Row, reponse: str) -> dict:
    """Corrige une réponse et fait avancer le test. Renvoie le verdict et la suite (question ou résultat)."""
    etat = json.loads(test["etat"])
    matiere = etat.get("matiere", "arabe")
    i = len(etat["reponses"])
    if test["statut"] != "en_cours" or i >= len(etat["questions"]):
        raise TestImpossible("Ce test est terminé.")
    ex = _exercice(etat["questions"][i])
    verdict, _ = evaluer(ex, reponse.strip()[:500])
    if verdict == "a_vocaliser":
        return {"verdict": "a_vocaliser", "question": question_courante(test)}  # on redemande, sans compter
    etat["reponses"].append({"exercice": ex["id"], "reponse": reponse, "juste": verdict == "juste"})

    statut, propose, score = "en_cours", None, None
    if len(etat["reponses"]) == len(etat["questions"]):
        if etat.get("placement"):
            justes = sum(r["juste"] for r in etat["reponses"][etat["debut_bloc"]:])
            niveaux = PLACEMENT[etat["partie"]]["niveaux"]
            if justes >= REUSSITE_PLACEMENT and etat["partie"] + 1 < len(PLACEMENT):
                etat["partie"] += 1
                etat["debut_bloc"] = len(etat["reponses"])
                etat["questions"] += [q["id"] for q in PLACEMENT[etat["partie"]]["questions"]]
            else:
                etat["niveau_estime"] = niveaux[1] if justes >= REUSSITE_PLACEMENT - 1 else niveaux[0]
                statut, propose = "a_confirmer", palier_pour_niveau(etat["niveau_estime"])
                score = sum(r["juste"] for r in etat["reponses"]) / len(etat["reponses"])
        elif test["type"] == "passage":
            score = sum(r["juste"] for r in etat["reponses"]) / len(etat["reponses"])
            if score >= parcours.SEUIL_PASSAGE:
                statut, propose = "a_confirmer", etat["palier"] + 1
            else:
                statut = "echoue"
        else:
            bloc = etat["reponses"][etat["debut_bloc"]:]  # seulement les réponses du palier en cours
            reussi = sum(r["juste"] for r in bloc) >= min(REUSSITE_POSITIONNEMENT, len(bloc))
            if reussi and etat["palier"] < parcours.dernier(matiere):
                etat["reussis"].append(etat["palier"])
                etat["palier"] += 1
                etat["debut_bloc"] = len(etat["reponses"])
                hasard = random.Random(etat["graine"] + etat["palier"])
                etat["questions"] += _questions_positionnement(etat["palier"], hasard, matiere)
            else:
                if reussi:
                    etat["reussis"].append(etat["palier"])
                statut, propose = "a_confirmer", etat["palier"]
                score = sum(r["juste"] for r in etat["reponses"]) / len(etat["reponses"])

    db.execute(
        "UPDATE tests_palier SET etat = ?, statut = ?, palier_propose = ?, score = ?, fini_le = ? WHERE id = ?",
        (json.dumps(etat, ensure_ascii=False), statut, parcours.id_de(propose, matiere), score,
         None if statut == "en_cours" else maintenant_iso(), test["id"]),
    )
    test = db.execute("SELECT id, type, etat, statut, palier_propose, score FROM tests_palier WHERE id = ?",
                      (test["id"],)).fetchone()
    resultat = None
    if statut != "en_cours":
        resultat = {"statut": statut, "palier_propose": propose, "score": score,
                    "titre_palier": parcours.palier(propose, matiere)["titre"] if propose else None,
                    "matiere": matiere}
        if etat.get("niveau_estime"):
            resultat["niveau_estime"] = titre_niveau(etat["niveau_estime"])
    return {"verdict": verdict, "question": question_courante(test), "resultat": resultat}


def confirmer(db: sqlite3.Connection, test_id: int, eleve_id: int, accepte: bool) -> int | None:
    """Le parent confirme (ou refuse) le résultat. Renvoie le nouveau palier si confirmé."""
    test = db.execute(
        "SELECT palier_propose, statut, etat FROM tests_palier WHERE id = ? AND eleve_id = ?", (test_id, eleve_id)
    ).fetchone()
    if test is None or test["statut"] != "a_confirmer":
        raise TestImpossible("Aucun résultat à confirmer pour ce test.")
    db.execute(
        "UPDATE tests_palier SET statut = ? WHERE id = ?", ("confirme" if accepte else "refuse", test_id)
    )
    if accepte:
        matiere = matiere_du_test(test)
        numero = parcours.numero_de(test["palier_propose"], matiere)
        parcours.fixer_palier(db, eleve_id, numero, matiere)
        return numero
    return None


def matiere_du_test(test) -> str:
    return json.loads(test["etat"]).get("matiere", "arabe")

"""Fonctions partagées par les outils."""

import re
import sqlite3

from agent.tools.donnees_exemple import EXERCICES, NOTIONS

# L'agent IA complet (agent/core.py) ne travaille que l'arabe : ses outils ne voient pas les notions d'anglais.
NOMS_NOTIONS = sorted(n for n, d in NOTIONS.items() if d["matiere"] == "arabe")


class ErreurOutil(Exception):
    """Erreur renvoyée au modèle (is_error) au lieu de faire échouer la séance."""


# Voyelles brèves, tanwin, chadda, soukoun et alif suscrit (« ـٰ »).
_DIACRITIQUES = set("\u064B\u064C\u064D\u064E\u064F\u0650\u0651\u0652\u0670")
SOUKOUN = "\u0652"
CHADDA = "\u0651"
KASRA = "\u0650"
_TASHKEEL = re.compile(r"[\u064B-\u0652\u0670\u0640]")
_PONCTUATION = re.compile(r"[.,;:!?،؛؟«»\"'()\[\]\-]")
_ALIF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا"})


def normaliser(texte: str, tolerer_hamza: bool = True) -> str:
    """Squelette du texte : sans voyelles, ponctuation ni espaces superflus.
    Sert à reconnaître les lettres (et à repérer le corrigé dans les evals), pas à corriger."""
    texte = _TASHKEEL.sub("", texte)
    texte = _PONCTUATION.sub(" ", texte)
    if tolerer_hamza:
        texte = texte.translate(_ALIF)
    return " ".join(texte.split())


def decomposer(texte: str, tolerer_hamza: bool = True) -> list[tuple[str, frozenset]]:
    """Liste de (lettre, voyelles portées par la lettre). Les espaces comptent comme une lettre sans voyelle."""
    texte = _PONCTUATION.sub(" ", texte.replace("\u0640", ""))
    if tolerer_hamza:
        texte = texte.translate(_ALIF)
    texte = " ".join(texte.split())
    sortie: list[tuple[str, set]] = []
    for c in texte:
        if c in _DIACRITIQUES:
            if sortie:
                sortie[-1][1].add(c)
        else:
            sortie.append((c, set()))
    return [(l, frozenset(v)) for l, v in sortie]


def _facultatives(lettres: list[tuple[str, frozenset]], i: int) -> frozenset:
    """Voyelles qu'on peut omettre : le soukoun, et la voyelle de l'alif de liaison en début de mot."""
    l, v = lettres[i]
    debut_de_mot = i == 0 or lettres[i - 1][0] == " "
    if l == "ا" and debut_de_mot:
        return v
    return v & {SOUKOUN}


def comparer(reponse: str, attendue: str, voyelles_obligatoires: bool, tolerer_hamza: bool = True) -> str:
    """Compare deux réponses lettre par lettre, voyelles comprises.

    Renvoie « juste », « lettres » (lettres différentes), « voyelles » (une voyelle écrite est fausse)
    ou « a_vocaliser » (voyelles manquantes alors qu'elles sont exigées).
    Une voyelle écrite par l'élève est toujours vérifiée ; les voyelles absentes ne sont acceptées
    que si l'exercice ne les exige pas (le soukoun et la voyelle de l'alif de liaison restent facultatifs).
    """
    r, a = decomposer(reponse, tolerer_hamza), decomposer(attendue, tolerer_hamza)
    if [l for l, _ in r] != [l for l, _ in a]:
        return "lettres"
    manquantes = False
    for i, ((_, vr), (_, va)) in enumerate(zip(r, a)):
        if not vr <= va:
            return "voyelles"  # une voyelle écrite par l'élève n'est pas la bonne
        oubliees = (va - _facultatives(a, i)) - vr
        if vr and CHADDA in oubliees:
            return "voyelles"  # lettre vocalisée mais chadda oubliée : c'est une erreur, pas un oubli de شكل
        if oubliees:
            manquantes = True
    if manquantes and voyelles_obligatoires:
        return "a_vocaliser"
    return "juste"


_CHOIX = re.compile(r"\(([^()]*/[^()]*)\)\s*$")


def choix_de_l_enonce(enonce: str) -> list[str]:
    """Les choix proposés à la fin d'un énoncé, entre parenthèses : « ... (أَ / بَ / تَ) »."""
    m = _CHOIX.search(enonce.strip())
    return [c.strip() for c in m.group(1).split("/") if c.strip()] if m else []


def a_des_voyelles(texte: str) -> bool:
    return any(c in _DIACRITIQUES for c in texte)


def notion_id(db: sqlite3.Connection, intitule: str) -> int:
    niveau = NOTIONS[intitule]["niveau"]
    db.execute(
        "INSERT OR IGNORE INTO notions (matiere, niveau, intitule, reference_programme)"
        " VALUES (?, ?, ?, ?)",
        (NOTIONS[intitule]["matiere"], niveau, intitule, "exemple"),
    )
    (nid,) = db.execute(
        "SELECT id FROM notions WHERE niveau = ? AND intitule = ?", (niveau, intitule)
    ).fetchone()
    return nid


def exercice(exercice_id: str):
    if exercice_id not in EXERCICES:
        raise ErreurOutil(f"exercice inconnu : {exercice_id}")
    return EXERCICES[exercice_id]


def notion_valide(intitule: str) -> str:
    if intitule not in NOTIONS:
        raise ErreurOutil(f"notion inconnue : {intitule}. Notions disponibles : {', '.join(NOMS_NOTIONS)}")
    return intitule


def schema(proprietes: dict, requis: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": proprietes,
        "required": requis if requis is not None else list(proprietes),
        "additionalProperties": False,
    }


# --- Anglais ----------------------------------------------------------------------------

_CONTRACTIONS = {
    "i'm": "i am", "you're": "you are", "we're": "we are", "they're": "they are", "he's": "he is",
    "she's": "she is", "it's": "it is", "that's": "that is", "what's": "what is", "where's": "where is",
    "who's": "who is", "there's": "there is", "here's": "here is", "how's": "how is",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "can't": "cannot", "couldn't": "could not",
    "won't": "will not", "wouldn't": "would not", "shouldn't": "should not", "haven't": "have not",
    "hasn't": "has not", "hadn't": "had not", "mustn't": "must not",
    "i've": "i have", "you've": "you have", "we've": "we have", "they've": "they have",
    "i'll": "i will", "you'll": "you will", "he'll": "he will", "she'll": "she will", "we'll": "we will",
    "they'll": "they will", "it'll": "it will", "i'd": "i would", "you'd": "you would", "he'd": "he would",
    "she'd": "she would", "we'd": "we would", "they'd": "they would", "let's": "let us",
}
_UNITES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
           "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_DIZAINES = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _en_lettres(nombre: int) -> str:
    """Nombre en toutes lettres (0 à 999) : la reconnaissance vocale écrit « 13 », l'exercice « thirteen »."""
    if nombre < 20:
        return _UNITES[nombre]
    if nombre < 100:
        return _DIZAINES[nombre // 10] + (" " + _UNITES[nombre % 10] if nombre % 10 else "")
    reste = nombre % 100
    return _UNITES[nombre // 100] + " hundred" + (" " + _en_lettres(reste) if reste else "")


def normaliser_anglais(texte: str, contractions: bool = True) -> str:
    """Forme comparable d'une réponse en anglais : minuscules, sans ponctuation, contractions développées,
    nombres en lettres (« I'm 13. » = « I am thirteen »)."""
    texte = texte.lower().replace("’", "'").replace("‘", "'").replace("can not", "cannot")
    # Numéros de téléphone (« 0612 55 80 14 ») : chiffre par chiffre, avec ou sans espaces.
    texte = re.sub(r"\d[\d ]{3,}\d", lambda m: " " + " ".join(_UNITES[int(c)] for c in m.group() if c.isdigit()) + " ", texte)
    texte = re.sub(r"\d{1,3}", lambda m: " " + _en_lettres(int(m.group())) + " ", texte)
    texte = _TASHKEEL.sub("", texte)  # choix écrits en arabe (traductions) : comparés sans voyelles
    mots = re.findall(r"[a-z]+(?:'[a-z]+)?|[\u0621-\u064A]+", texte.replace("-", " "))
    return " ".join(_CONTRACTIONS.get(m, m) if contractions else m for m in mots)


def comparer_anglais(reponse: str, attendue: str, tolerance: float = 1.0, contractions: bool = True) -> bool:
    """Juste si les deux réponses sont identiques une fois normalisées. Avec une tolérance (< 1), pour les
    réponses dites au micro : assez proches mot à mot (la reconnaissance vocale fait de petites erreurs).
    contractions=False : « she's » et « she is » sont différents (réponses courtes : « Yes, she is »)."""
    r, a = normaliser_anglais(reponse, contractions), normaliser_anglais(attendue, contractions)
    if r == a:
        return True
    if tolerance >= 1 or not r:
        return False
    from difflib import SequenceMatcher

    return SequenceMatcher(None, r.split(), a.split()).ratio() >= tolerance
